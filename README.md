# MGN Organization Deployment

CloudFormation-based solution for integrating AWS Application Migration Service (MGN) with an existing AWS Organization. Enables centralized migration management by designating an operations account as the MGN Delegated Administrator and deploying cross-account IAM roles to member accounts via StackSets.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  Management Account                                             │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────┐  │
│  │ Custom Resource   │  │ Custom Resource   │  │ StackSet     │  │
│  │ EnableTrusted     │─▶│ RegisterDelegated │─▶│ (SERVICE_    │  │
│  │ Access            │  │ Admin             │  │  MANAGED)    │  │
│  └──────────────────┘  └──────────────────┘  └──────┬───────┘  │
└─────────────────────────────────────────────────────┼──────────┘
                                                      │ auto-deploys
┌─────────────────────────┐          ┌────────────────▼──────────┐
│  Operations Account     │          │  Member Account(s)        │
│  ┌───────────────────┐  │          │  ┌─────────────────────┐  │
│  │ MGNConnector      │  │  assume  │  │ ConnectorSharing    │  │
│  │ InstallerRole     │  │◀─────────│  │ Role                │  │
│  ├───────────────────┤  │          │  └─────────────────────┘  │
│  │ ConnectorMgmt     │  │          └───────────────────────────┘
│  │ Role              │  │
│  └───────────────────┘  │
└─────────────────────────┘
```

## Prerequisites

- An AWS Organization with at least one Organizational Unit (OU)
- A designated Operations Account that is a member of the Organization
- AWS CLI configured with credentials for each target account
- Permissions to deploy CloudFormation stacks in the Management Account, Operations Account, and member accounts
- `CAPABILITY_NAMED_IAM` acknowledgement for stack creation

## Deployment Order

Deploy the templates in this order:

### Step 1: Management Account

Deploy from the **Management Account**. This enables MGN trusted access, registers the delegated administrator, and creates the StackSet that auto-deploys sharing roles to member accounts.

```bash
aws cloudformation deploy \
  --template-file mgn-management-account.yaml \
  --stack-name mgn-organization-setup \
  --parameter-overrides \
    OperationsAccountId=123456789012 \
    TargetOUs=ou-xxxx-xxxxxxxx,ou-yyyy-yyyyyyyy \
    Environment=Production \
  --capabilities CAPABILITY_NAMED_IAM
```

### Step 2: Operations Account

Deploy from the **Operations Account**. This creates the connector installer and management roles.

```bash
aws cloudformation deploy \
  --template-file mgn-operations-account.yaml \
  --stack-name mgn-operations-roles \
  --parameter-overrides \
    TrustedPrincipalArn=arn:aws:iam::123456789012:role/YourAdminRole \
    S3LogsBucketName=my-mgn-logs-bucket \
    Environment=Production \
  --capabilities CAPABILITY_NAMED_IAM
```

### Step 3: Member Accounts (automatic)

The StackSet created in Step 1 automatically deploys the `mgn-member-account.yaml` template to all accounts in the targeted OUs. New accounts added to those OUs receive the stack automatically.

For accounts outside the StackSet scope, deploy standalone:

```bash
aws cloudformation deploy \
  --template-file mgn-member-account.yaml \
  --stack-name mgn-member-sharing-role \
  --parameter-overrides \
    OperationsAccountId=123456789012 \
    Environment=Production \
  --capabilities CAPABILITY_NAMED_IAM
```

## Template Parameters

### mgn-management-account.yaml

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `OperationsAccountId` | String | Yes | — | 12-digit AWS account ID of the Operations Account to register as MGN Delegated Administrator |
| `TargetOUs` | CommaDelimitedList | Yes | — | Comma-separated list of OU IDs for StackSet deployment |
| `Environment` | String | No | `Production` | Environment tag value. Allowed: `Production`, `Staging`, `Development` |

### mgn-operations-account.yaml

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `TrustedPrincipalArn` | String | Yes | — | IAM principal ARN allowed to assume the Connector Installer Role |
| `S3LogsBucketName` | String | No | *(empty)* | S3 bucket name for connector logs. Leave empty to disable log delivery |
| `Environment` | String | No | `Production` | Environment tag value. Allowed: `Production`, `Staging`, `Development` |

### mgn-member-account.yaml

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `OperationsAccountId` | String | Yes | — | 12-digit AWS account ID of the Operations Account |
| `Environment` | String | No | `Production` | Environment tag value. Allowed: `Production`, `Staging`, `Development` |

## Stack Outputs

| Template | Output | Description |
|---|---|---|
| Management Account | `StackSetId` | ID of the MGN cross-account StackSet |
| Operations Account | `ConnectorInstallerRoleArn` | ARN of the MGN Connector Installer Role |
| Operations Account | `ConnectorManagementRoleArn` | ARN of the MGN Connector Management Role |
| Member Account | `ConnectorSharingRoleArn` | ARN of the Connector Sharing Role |

## Cleanup

Delete resources in reverse deployment order to avoid dependency errors.

### Step 1: Delete the Operations Account stack

```bash
aws cloudformation delete-stack --stack-name mgn-operations-roles
aws cloudformation wait stack-delete-complete --stack-name mgn-operations-roles
```

### Step 2: Delete any standalone Member Account stacks

For each member account where the template was deployed standalone:

```bash
aws cloudformation delete-stack --stack-name mgn-member-sharing-role
aws cloudformation wait stack-delete-complete --stack-name mgn-member-sharing-role
```

### Step 3: Delete the Management Account stack

This removes the StackSet (which deletes all stack instances from member accounts) and deregisters the delegated administrator. Trusted access is intentionally preserved.

```bash
aws cloudformation delete-stack --stack-name mgn-organization-setup
aws cloudformation wait stack-delete-complete --stack-name mgn-organization-setup
```

> **Note:** Deleting the Management Account stack deregisters the Operations Account as MGN Delegated Administrator but does **not** disable MGN trusted access. This is by design to avoid disrupting other MGN configurations in the Organization. To disable trusted access manually:
> ```bash
> aws organizations disable-aws-service-access --service-principal mgn.amazonaws.com
> ```

## Resource Tags

All resources are tagged with:

| Tag | Value |
|---|---|
| `Project` | `MGN-Organization-Deployment` |
| `Environment` | Value of the `Environment` parameter |
| `ManagedBy` | `CloudFormation` |

## Project Structure

```
├── mgn-management-account.yaml    # Management Account template
├── mgn-operations-account.yaml    # Operations Account template
├── mgn-member-account.yaml        # Member Account template
├── lambda/
│   └── mgn_organization_setup.py  # Custom Resource Lambda source
└── tests/
    └── test_mgn_organization_setup.py  # Lambda unit tests
```
