# Design Document

## Overview

This design describes a modular CloudFormation-based solution for deploying AWS Application Migration Service (MGN) into an existing AWS Organization. The solution uses three independently deployable templates — Management Account, Operations Account, and Member Account — to establish centralized migration management through the delegated administrator pattern.

The Management Account template enables trusted access for MGN and registers an Operations Account as the delegated administrator using Lambda-backed Custom Resources. It also creates a StackSet with service-managed permissions to deploy cross-account IAM roles to member accounts. The Operations Account template provisions the MGNConnectorInstallerRole and AWSApplicationMigrationConnectorManagementRole needed for connector operations. The Member Account template defines the AWSApplicationMigrationConnectorSharingRole that allows the Operations Account to manage migrations cross-account.

Key design decisions:
- **Custom Resources for Organizations APIs**: CloudFormation has no native resource types for `EnableAWSServiceAccess` or `RegisterDelegatedAdministrator`, so Lambda-backed Custom Resources are used.
- **Service-managed StackSet permissions**: Avoids manual IAM role setup in each target account; Organizations handles the execution roles automatically.
- **Inline TemplateBody for StackSet**: The member account template is embedded in the Management Account template's StackSet resource to keep deployment self-contained (no S3 bucket dependency).
- **Idempotent Lambda handlers**: Both Custom Resource Lambda functions handle the "already enabled/registered" case gracefully, making the templates safe to re-deploy.

## Architecture

```mermaid
graph TB
    subgraph "Management Account"
        MgmtStack["CloudFormation Stack"]
        Lambda["Custom Resource Lambda"]
        StackSet["CloudFormation StackSet<br/>(SERVICE_MANAGED)"]
        MgmtStack --> Lambda
        MgmtStack --> StackSet
    end

    subgraph "AWS Organizations"
        OrgAPI["Organizations API"]
        Lambda -->|EnableAWSServiceAccess| OrgAPI
        Lambda -->|RegisterDelegatedAdministrator| OrgAPI
    end

    subgraph "Operations Account"
        OpsStack["CloudFormation Stack"]
        InstallerRole["MGNConnectorInstallerRole"]
        MgmtRole["AWSApplicationMigration<br/>ConnectorManagementRole"]
        OpsStack --> InstallerRole
        OpsStack --> MgmtRole
    end

    subgraph "Member Account(s)"
        StackInstance["Stack Instance<br/>(from StackSet)"]
        SharingRole["AWSApplicationMigration<br/>ConnectorSharingRole_{mgmt-id}"]
        StackInstance --> SharingRole
    end

    StackSet -->|Auto-deploys to OUs| StackInstance
    OrgAPI -->|Trusted Access| OpsStack
    MgmtRole -->|sts:AssumeRole| SharingRole
```

### Deployment Flow

1. Deploy the **Management Account template** — enables trusted access, registers the delegated administrator, and creates the StackSet that auto-deploys sharing roles to targeted OUs.
2. Deploy the **Operations Account template** — creates the connector installer and management roles in the operations account.
3. The **Member Account template** is deployed automatically by the StackSet to all accounts in the targeted OUs. It can also be deployed standalone for accounts outside the StackSet scope.

Templates are independent: the Operations Account template does not depend on Management Account template outputs, and vice versa. The only shared values are the Operations Account ID and Management Account ID, passed as parameters.

## Components and Interfaces

### 1. Management Account Template (`mgn-management-account.yaml`)

**Parameters:**
| Parameter | Type | Description | Validation |
|---|---|---|---|
| `OperationsAccountId` | String | 12-digit AWS account ID of the operations account | `AllowedPattern: ^\d{12}$` |
| `TargetOUs` | CommaDelimitedList | List of OU IDs for StackSet deployment | Each matching `ou-[a-z0-9]{4,32}-[a-z0-9]{8,32}` |
| `Environment` | String | Environment tag value | Default: `Production` |

**Resources:**

- **`MGNOrganizationSetupFunction`** (`AWS::Lambda::Function`): Python 3.12 Lambda that handles Custom Resource lifecycle events (Create/Update/Delete) for both `EnableAWSServiceAccess` and `RegisterDelegatedAdministrator`. Uses `cfnresponse` to signal CloudFormation.
- **`MGNOrganizationSetupRole`** (`AWS::IAM::Role`): Lambda execution role with permissions scoped to `organizations:EnableAWSServiceAccess`, `organizations:DisableAWSServiceAccess`, `organizations:RegisterDelegatedAdministrator`, `organizations:DeregisterDelegatedAdministrator`, and `organizations:ListDelegatedAdministrators`. Also includes `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` for CloudWatch Logs.
- **`EnableTrustedAccess`** (`AWS::CloudFormation::CustomResource`): Triggers the Lambda to call `EnableAWSServiceAccess`. On delete, does NOT disable trusted access (preserves org-wide config).
- **`RegisterDelegatedAdmin`** (`AWS::CloudFormation::CustomResource`): Triggers the Lambda to call `RegisterDelegatedAdministrator`. On delete, calls `DeregisterDelegatedAdministrator`.
- **`MGNCrossAccountStackSet`** (`AWS::CloudFormation::StackSet`): Service-managed StackSet deploying the member account template to targeted OUs. Configured with `AutoDeployment: Enabled: true, RetainStacksOnAccountRemoval: false`. Uses `CAPABILITY_NAMED_IAM`. The `TemplateBody` contains the inline member account template.

**Outputs:**
- `StackSetId`: The StackSet resource ID for cross-stack reference.

### 2. Operations Account Template (`mgn-operations-account.yaml`)

**Parameters:**
| Parameter | Type | Description | Validation |
|---|---|---|---|
| `TrustedPrincipalArn` | String | IAM principal ARN allowed to assume the installer role | Must be a valid IAM ARN |
| `AWSRegion` | String | AWS Region for MGN S3 bucket scoping | Default: current region |
| `S3LogsBucketName` | String | Optional S3 bucket for connector logs | Default: empty string |
| `Environment` | String | Environment tag value | Default: `Production` |

**Resources:**
- **`MGNConnectorInstallerRole`** (`AWS::IAM::Role`): Trust policy allows the specified `TrustedPrincipalArn` to assume the role. Inline policy grants `mgn:CreateConnector` on `arn:aws:mgn:*:*:connector/*` and `mgn:TagResource` on the same resource with condition `mgn:CreateAction` equals `CreateConnector`.
- **`AWSApplicationMigrationConnectorManagementRole`** (`AWS::IAM::Role`): Trust policy allows `ssm.amazonaws.com`. Attaches `AmazonSSMManagedInstanceCore` managed policy. Inline policy grants:
  - CloudWatch Logs: `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:DescribeLogGroups`, `logs:DescribeLogStreams`, `logs:PutLogEvents` on `arn:aws:logs:*:*:log-group:*`
  - S3 GetObject: scoped to `arn:aws:s3:::aws-application-migration-service-{region}/*`
  - S3 PutObject: conditionally scoped to the logs bucket (only if `S3LogsBucketName` is provided, using `Fn::If`)
  - STS AssumeRole: scoped to `arn:aws:iam::*:role/AWSApplicationMigrationConnectorSharingRole_{ops-account-id}`
  - Secrets Manager: `secretsmanager:GetSecretValue` with condition `aws:ResourceTag/AWSApplicationMigrationServiceManaged: true`

**Outputs:**
- `ConnectorInstallerRoleArn`: ARN of the MGNConnectorInstallerRole.
- `ConnectorManagementRoleArn`: ARN of the AWSApplicationMigrationConnectorManagementRole.

### 3. Member Account Template (`mgn-member-account.yaml`)

**Parameters:**
| Parameter | Type | Description | Validation |
|---|---|---|---|
| `OperationsAccountId` | String | 12-digit AWS account ID of the operations account | `AllowedPattern: ^\d{12}$` |
| `Environment` | String | Environment tag value | Default: `Production` |

**Resources:**
- **`AWSApplicationMigrationConnectorSharingRole`** (`AWS::IAM::Role`): Named `AWSApplicationMigrationConnectorSharingRole_{management-account-id}`. Trust policy allows only the `OperationsAccountId` to assume the role via `sts:AssumeRole`. Inline policy grants MGN connector sharing permissions as defined by AWS documentation.

**Outputs:**
- `ConnectorSharingRoleArn`: ARN of the sharing role.

### Component Interaction

```mermaid
sequenceDiagram
    participant Admin as Platform Engineer
    participant MgmtCFN as Management Account CFN
    participant Lambda as Custom Resource Lambda
    participant OrgAPI as Organizations API
    participant StackSet as StackSet Engine
    participant MemberCFN as Member Account CFN
    participant OpsCFN as Operations Account CFN

    Admin->>MgmtCFN: Deploy management-account.yaml
    MgmtCFN->>Lambda: Create EnableTrustedAccess
    Lambda->>OrgAPI: EnableAWSServiceAccess(mgn.amazonaws.com)
    OrgAPI-->>Lambda: Success (or already enabled)
    Lambda-->>MgmtCFN: cfnresponse SUCCESS

    MgmtCFN->>Lambda: Create RegisterDelegatedAdmin
    Lambda->>OrgAPI: RegisterDelegatedAdministrator(opsAccountId, mgn)
    OrgAPI-->>Lambda: Success (or already registered)
    Lambda-->>MgmtCFN: cfnresponse SUCCESS

    MgmtCFN->>StackSet: Create MGNCrossAccountStackSet
    StackSet->>MemberCFN: Deploy stack instances to target OUs
    MemberCFN-->>StackSet: ConnectorSharingRole created

    Admin->>OpsCFN: Deploy operations-account.yaml
    OpsCFN-->>Admin: InstallerRole + ManagementRole created
```

## Data Models

This solution is purely infrastructure — there are no application-level data models. The key data structures are CloudFormation parameters and IAM policy documents.

### CloudFormation Parameter Schema

**Management Account Template:**
```yaml
Parameters:
  OperationsAccountId:
    Type: String
    AllowedPattern: '^\d{12}$'
    ConstraintDescription: Must be a 12-digit AWS account ID
  TargetOUs:
    Type: CommaDelimitedList
    Description: Comma-separated list of OU IDs
  Environment:
    Type: String
    Default: Production
    AllowedValues: [Production, Staging, Development]
```

**Operations Account Template:**
```yaml
Parameters:
  TrustedPrincipalArn:
    Type: String
    AllowedPattern: '^arn:aws:iam::\d{12}:(root|user\/[\w+=,.@-]+|role\/[\w+=,.@-]+)$'
    ConstraintDescription: Must be a valid IAM principal ARN
  AWSRegion:
    Type: String
    Default: !Ref 'AWS::Region'
  S3LogsBucketName:
    Type: String
    Default: ''
  Environment:
    Type: String
    Default: Production
```

### IAM Trust Policy Structures

**ConnectorSharingRole Trust Policy:**
```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "AWS": "arn:aws:iam::{OperationsAccountId}:root" },
    "Action": "sts:AssumeRole"
  }]
}
```

**ConnectorManagementRole Trust Policy:**
```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Service": "ssm.amazonaws.com" },
    "Action": "sts:AssumeRole"
  }]
}
```

### Tag Schema

All taggable resources receive:
```yaml
Tags:
  - Key: Project
    Value: MGN-Organization-Deployment
  - Key: Environment
    Value: !Ref Environment
  - Key: ManagedBy
    Value: CloudFormation
```

## Error Handling

### Custom Resource Lambda Error Handling

| Error Scenario | Handling Strategy |
|---|---|
| `EnableAWSServiceAccess` already enabled | Catch `AWSOrganizationsAlreadyEnabledException` or check idempotently; return SUCCESS |
| `RegisterDelegatedAdministrator` already registered | Catch `AccountAlreadyRegisteredException`; return SUCCESS |
| Account not in Organization | Let `AccountNotFoundException` propagate; return FAILED with descriptive message |
| Insufficient permissions | Let `AccessDeniedException` propagate; return FAILED with descriptive message |
| Lambda timeout | Set timeout to 60 seconds (API calls are fast); cfnresponse handles timeout gracefully |
| Delete stack — trusted access | No-op on delete (preserve org-wide config); return SUCCESS |
| Delete stack — delegated admin | Call `DeregisterDelegatedAdministrator`; catch errors if already deregistered; return SUCCESS |

### CloudFormation Error Handling

- **Parameter validation failures**: CloudFormation rejects invalid parameters at deploy time via `AllowedPattern` and `AllowedValues` constraints.
- **StackSet deployment failures**: `FailureToleranceCount` is set equal to `MaxConcurrentCount` to allow partial failures without rolling back the entire StackSet operation. Individual stack instance failures are visible in the StackSet operation results.
- **IAM capability not acknowledged**: The StackSet requires `CAPABILITY_NAMED_IAM`; CloudFormation will fail with a clear error if not provided.

### Lambda Function Design

The Custom Resource Lambda uses a single function with a `ResourceType` property to distinguish between the two operations:

```python
def handler(event, context):
    try:
        request_type = event['RequestType']  # Create, Update, Delete
        resource_type = event['ResourceProperties']['ResourceType']
        
        if resource_type == 'EnableTrustedAccess':
            handle_trusted_access(request_type, event)
        elif resource_type == 'RegisterDelegatedAdmin':
            handle_delegated_admin(request_type, event)
        
        cfnresponse.send(event, context, cfnresponse.SUCCESS, {})
    except Exception as e:
        cfnresponse.send(event, context, cfnresponse.FAILED, {'Error': str(e)})
```

## Testing Strategy

### Why Property-Based Testing Does Not Apply

This feature consists entirely of Infrastructure as Code (CloudFormation templates). There are no pure functions, parsers, serializers, or business logic with varying inputs. The templates are declarative configurations that define AWS resources. Property-based testing is not appropriate here.

### Recommended Testing Approach

**1. Template Validation (Linting)**
- Use `cfn-lint` to validate all three templates against the CloudFormation specification.
- Validate YAML syntax, resource type correctness, parameter references, and intrinsic function usage.
- Run as a pre-commit hook or CI step.

**2. Static Policy Analysis**
- Use `cfn-nag` or Checkov to scan IAM policies for overly permissive configurations.
- Verify no wildcard resources are used where resource-level permissions are supported.
- Check that all roles have bounded trust policies.

**3. Unit Tests for Lambda Custom Resource**
- Test the Lambda handler with mocked `boto3` Organizations client.
- Example-based tests covering:
  - Create event → calls `EnableAWSServiceAccess` successfully
  - Create event → handles "already enabled" gracefully
  - Delete event for trusted access → no-op
  - Delete event for delegated admin → calls `DeregisterDelegatedAdministrator`
  - Error cases: account not in org, insufficient permissions
- Use `pytest` with `moto` or `unittest.mock` for AWS API mocking.

**4. Integration Tests (Optional, against real AWS environment)**
- Deploy templates to a test Organization with a sandbox operations account.
- Verify trusted access is enabled via `ListAWSServiceAccessForOrganization`.
- Verify delegated admin is registered via `ListDelegatedAdministrators`.
- Verify StackSet creates stack instances in target OUs.
- Verify IAM roles exist with correct policies in member and operations accounts.
- Clean up by deleting stacks and verifying deregistration.

**5. Template Structure Tests**
- Use a test framework (e.g., `pytest` with `pyyaml`/`json`) to parse templates and assert:
  - All taggable resources have the required tags (Project, Environment, ManagedBy).
  - All parameters have `ConstraintDescription` and appropriate validation.
  - Outputs export the expected resource ARNs.
  - `AWS::CloudFormation::Interface` metadata is present.
  - No `AdministratorAccess` or `PowerUserAccess` managed policies are referenced.
