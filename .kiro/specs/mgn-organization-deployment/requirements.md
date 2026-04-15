# Requirements Document

## Introduction

This document defines the requirements for a reusable CloudFormation-based deployment solution that integrates AWS Application Migration Service (MGN) with an existing AWS Organization. The solution enables centralized migration management by designating an operations account as the MGN Delegated Administrator, deploying cross-account IAM roles to member accounts via CloudFormation StackSets, and activating MGN Global View for multi-account visibility. The deployment follows the AWS Well-Architected Framework, emphasizing security through least-privilege IAM policies, the delegated administrator pattern, and proper resource tagging.

## Glossary

- **Management_Account**: The root AWS account of the AWS Organization that has authority to enable trusted access and register delegated administrators.
- **Operations_Account**: A member account in the AWS Organization designated as the MGN Delegated Administrator, responsible for centrally managing migrations across all member accounts.
- **Member_Account**: Any AWS account within the Organization (excluding the Management Account) that hosts source servers to be migrated.
- **Trusted_Access**: An AWS Organizations feature that grants an AWS service permission to create service-linked roles and perform actions across Organization member accounts.
- **Delegated_Administrator**: A member account registered to perform administrative actions for a specific AWS service on behalf of the Organization, avoiding direct use of the Management Account.
- **Global_View**: An MGN feature that provides centralized visibility and management of source servers, applications, and waves across multiple AWS accounts in an Organization.
- **StackSet**: A CloudFormation resource that enables creating, updating, or deleting stacks across multiple AWS accounts and Regions with a single operation.
- **Stack_Instance**: A reference to a stack in a target account within a specific Region, created by a StackSet.
- **Connector_Sharing_Role**: The IAM role (`AWSApplicationMigrationConnectorSharingRole_{management-account-id}`) deployed to member accounts that allows the MGN connector in the Operations Account to manage migrations cross-account.
- **Connector_Installer_Role**: The IAM role (`MGNConnectorInstallerRole`) that allows a trusted entity to create and tag MGN connectors.
- **Connector_Management_Role**: The IAM role (`AWSApplicationMigrationConnectorManagementRole`) assumed by AWS Systems Manager to manage MGN connector operations including logging, S3 access, and secrets retrieval.
- **Service_Principal**: The identifier (`mgn.amazonaws.com`) used by MGN to interact with AWS Organizations APIs.
- **Organizational_Unit**: A logical grouping of AWS accounts within an Organization, used to scope StackSet deployments.
- **Template**: A reusable CloudFormation template file (JSON or YAML) that declaratively defines AWS resources and their configurations.

## Requirements

### Requirement 1: Enable Trusted Access for MGN

**User Story:** As a cloud platform engineer, I want to enable trusted access between MGN and AWS Organizations from the Management Account, so that MGN can operate across Organization member accounts.

#### Acceptance Criteria

1. WHEN the Template is deployed in the Management_Account, THE Template SHALL invoke the `AWS::CloudFormation::CustomResource` backed by a Lambda function to call the `EnableAWSServiceAccess` API with the Service_Principal `mgn.amazonaws.com`.
2. WHEN trusted access is already enabled for the Service_Principal, THE Template SHALL complete without error and without modifying the existing trusted access configuration.
3. IF the calling principal lacks the `organizations:EnableAWSServiceAccess` permission, THEN THE Template SHALL fail with a descriptive error message indicating insufficient permissions.
4. WHEN the stack is deleted, THE Template SHALL NOT disable trusted access, preserving the Organization-wide MGN configuration.

### Requirement 2: Register Delegated Administrator

**User Story:** As a cloud platform engineer, I want to register the Operations Account as the MGN Delegated Administrator from the Management Account, so that the Operations Account can centrally manage migrations without using the Management Account directly.

#### Acceptance Criteria

1. WHEN the Template is deployed in the Management_Account, THE Template SHALL call the `RegisterDelegatedAdministrator` API with the Operations_Account ID and the Service_Principal `mgn.amazonaws.com`.
2. WHEN the Operations_Account is already registered as a Delegated_Administrator for the Service_Principal, THE Template SHALL complete without error and without re-registering the account.
3. THE Template SHALL accept the Operations_Account ID as a parameter and validate that the value is a 12-digit AWS account ID.
4. IF the Operations_Account ID does not belong to the Organization, THEN THE Template SHALL fail with a descriptive error message indicating the account is not a member of the Organization.
5. WHEN the stack is deleted, THE Template SHALL deregister the Operations_Account as the Delegated_Administrator for the Service_Principal by calling the `DeregisterDelegatedAdministrator` API.

### Requirement 3: Deploy Cross-Account IAM Roles via StackSet

**User Story:** As a cloud platform engineer, I want to deploy IAM roles to all member accounts using a CloudFormation StackSet, so that the Operations Account can manage MGN resources across the Organization without manual per-account configuration.

#### Acceptance Criteria

1. THE Template SHALL create a StackSet with service-managed permissions that deploys the Connector_Sharing_Role to target accounts.
2. THE Template SHALL accept a list of Organizational_Unit IDs as a parameter to scope the StackSet deployment to specific Organizational_Units.
3. WHEN a new Member_Account is added to a targeted Organizational_Unit, THE StackSet SHALL automatically deploy the Connector_Sharing_Role to the new Member_Account.
4. THE StackSet SHALL configure automatic deployment with the `RetainStacksOnAccountRemoval` option set to `false`, removing IAM roles when an account leaves the targeted Organizational_Unit.
5. THE Template SHALL set the StackSet failure tolerance to the maximum number of concurrent accounts to allow partial failures without rolling back the entire operation.
6. THE Connector_Sharing_Role trust policy SHALL allow only the Operations_Account to assume the role via `sts:AssumeRole`.
7. THE Connector_Sharing_Role SHALL grant permissions limited to MGN connector sharing operations as defined by the AWS MGN documentation.

### Requirement 4: Deploy Connector Installer Role in Operations Account

**User Story:** As a cloud platform engineer, I want to deploy the MGN Connector Installer Role in the Operations Account, so that authorized principals can create and tag MGN connectors for migration operations.

#### Acceptance Criteria

1. WHEN the Template is deployed in the Operations_Account, THE Template SHALL create the Connector_Installer_Role with a trust policy that allows a specified IAM principal to assume the role.
2. THE Template SHALL accept the trusted IAM principal ARN as a parameter.
3. THE Connector_Installer_Role SHALL grant the `mgn:CreateConnector` permission on all MGN connector resources.
4. THE Connector_Installer_Role SHALL grant the `mgn:TagResource` permission on MGN connector resources only when the condition `mgn:CreateAction` equals `CreateConnector`.
5. THE Connector_Installer_Role SHALL NOT grant permissions beyond `mgn:CreateConnector` and the conditional `mgn:TagResource`.

### Requirement 5: Deploy Connector Management Role in Operations Account

**User Story:** As a cloud platform engineer, I want to deploy the MGN Connector Management Role in the Operations Account, so that AWS Systems Manager can manage MGN connector operations including logging, artifact retrieval, and cross-account sharing.

#### Acceptance Criteria

1. WHEN the Template is deployed in the Operations_Account, THE Template SHALL create the Connector_Management_Role with a trust policy that allows the `ssm.amazonaws.com` service principal to assume the role.
2. THE Connector_Management_Role SHALL include the `AmazonSSMManagedInstanceCore` managed policy.
3. THE Connector_Management_Role SHALL grant CloudWatch Logs permissions limited to `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:DescribeLogGroups`, `logs:DescribeLogStreams`, and `logs:PutLogEvents`.
4. THE Connector_Management_Role SHALL grant `s3:GetObject` permission scoped to the MGN service S3 bucket for the specified AWS Region.
5. WHERE an S3 logs bucket is configured, THE Connector_Management_Role SHALL grant `s3:PutObject` permission scoped to the specified logs bucket.
6. THE Connector_Management_Role SHALL grant `sts:AssumeRole` permission scoped to the Connector_Sharing_Role pattern `arn:aws:iam::*:role/AWSApplicationMigrationConnectorSharingRole_{operations-account-id}`.
7. THE Connector_Management_Role SHALL grant `secretsmanager:GetSecretValue` permission only for secrets tagged with `AWSApplicationMigrationServiceManaged`.
8. THE Template SHALL accept the AWS Region and optional S3 logs bucket name as parameters.

### Requirement 6: Resource Tagging and Naming Conventions

**User Story:** As a cloud platform engineer, I want all deployed resources to follow consistent tagging and naming conventions, so that resources are identifiable, auditable, and aligned with the AWS Well-Architected Framework.

#### Acceptance Criteria

1. THE Template SHALL apply a `Project` tag with the value `MGN-Organization-Deployment` to all taggable resources.
2. THE Template SHALL apply an `Environment` tag accepted as a parameter to all taggable resources.
3. THE Template SHALL apply a `ManagedBy` tag with the value `CloudFormation` to all taggable resources.
4. THE Template SHALL use descriptive resource names that include the purpose and scope of the resource (e.g., `MGNConnectorInstallerRole`, `MGN-CrossAccount-StackSet`).
5. THE Template SHALL include a `Description` property on all CloudFormation stacks and StackSets summarizing the resource purpose.

### Requirement 7: Template Parameterization and Validation

**User Story:** As a cloud platform engineer, I want the CloudFormation templates to be parameterized and validated, so that the templates are reusable across different Organizations and environments without modification.

#### Acceptance Criteria

1. THE Template SHALL define all environment-specific values as CloudFormation parameters with descriptive names, types, and constraint descriptions.
2. THE Template SHALL validate the Operations_Account ID parameter using an `AllowedPattern` of `^\d{12}$`.
3. THE Template SHALL validate Organizational_Unit ID parameters using an `AllowedPattern` that matches the AWS OU ID format (`ou-[a-z0-9]{4,32}-[a-z0-9]{8,32}`).
4. THE Template SHALL provide default values for optional parameters including the Environment tag and S3 logs bucket name.
5. THE Template SHALL export key resource ARNs (Connector_Installer_Role ARN, Connector_Management_Role ARN, StackSet ID) as CloudFormation Outputs for cross-stack referencing.
6. THE Template SHALL include `Metadata` with `AWS::CloudFormation::Interface` to group and label parameters for console usability.

### Requirement 8: Template Modularity

**User Story:** As a cloud platform engineer, I want the solution to be composed of separate, independently deployable CloudFormation templates, so that each template can be deployed in the appropriate account context and reused independently.

#### Acceptance Criteria

1. THE solution SHALL consist of at least three separate Templates: one for Management_Account resources (trusted access and delegated administrator), one for Operations_Account resources (connector roles), and one for the StackSet-deployed Member_Account resources (sharing role).
2. WHEN the Management_Account Template is deployed, THE Template SHALL NOT require any resources from the Operations_Account Template to already exist.
3. WHEN the Operations_Account Template is deployed, THE Template SHALL only require the Operations_Account ID and Region as inputs, with no dependency on the Management_Account Template outputs.
4. THE Member_Account Template SHALL be deployable both as a standalone stack in individual accounts and as the StackSet template deployed from the Management_Account.

### Requirement 9: Security and Least Privilege

**User Story:** As a security engineer, I want all IAM roles and policies to follow the principle of least privilege, so that the deployment minimizes the attack surface and aligns with the AWS Well-Architected Framework Security Pillar.

#### Acceptance Criteria

1. THE Template SHALL NOT use wildcard (`*`) in IAM policy `Resource` fields except where the AWS API requires it (e.g., `mgn:CreateConnector` which does not support resource-level permissions).
2. THE Template SHALL scope all `sts:AssumeRole` permissions to specific role ARN patterns rather than wildcard account references.
3. THE Template SHALL use IAM policy conditions to restrict permissions where supported (e.g., `mgn:CreateAction` condition on `mgn:TagResource`, `aws:ResourceTag` condition on `secretsmanager:GetSecretValue`).
4. THE Template SHALL NOT attach AWS managed policies with broad permissions (e.g., `AdministratorAccess`, `PowerUserAccess`) to any role.
5. THE Connector_Sharing_Role trust policy SHALL restrict the `Principal` to the specific Operations_Account ID rather than using Organization-wide trust.
6. IF a Lambda function is used for custom resources, THEN THE Template SHALL create a dedicated IAM execution role with permissions scoped to the specific APIs the function invokes.
