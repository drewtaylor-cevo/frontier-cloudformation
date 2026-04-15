# Tasks

## Task 1: Create Member Account Template

Create the member account CloudFormation template that defines the ConnectorSharingRole.

- [x] 1.1 Create `mgn-member-account.yaml` with AWSTemplateFormatVersion, Description, and Metadata (AWS::CloudFormation::Interface)
- [x] 1.2 Define parameters: `OperationsAccountId` (with AllowedPattern `^\d{12}$`) and `Environment` (with default and AllowedValues)
- [x] 1.3 Create `AWSApplicationMigrationConnectorSharingRole` IAM role with trust policy restricted to the OperationsAccountId and inline policy for MGN connector sharing permissions
- [x] 1.4 Apply required tags (Project, Environment, ManagedBy) to the role
- [x] 1.5 Add Outputs section exporting the ConnectorSharingRoleArn

## Task 2: Create Operations Account Template

Create the operations account CloudFormation template with the connector installer and management roles.

- [x] 2.1 Create `mgn-operations-account.yaml` with AWSTemplateFormatVersion, Description, and Metadata (AWS::CloudFormation::Interface)
- [x] 2.2 Define parameters: `TrustedPrincipalArn` (with AllowedPattern for IAM ARN), `S3LogsBucketName` (optional, default empty), `Environment` (with default and AllowedValues)
- [x] 2.3 Add Conditions section with `HasS3LogsBucket` condition checking if S3LogsBucketName is not empty
- [x] 2.4 Create `MGNConnectorInstallerRole` IAM role with trust policy for TrustedPrincipalArn, inline policy granting `mgn:CreateConnector` and conditional `mgn:TagResource` (condition: `mgn:CreateAction` equals `CreateConnector`)
- [x] 2.5 Create `AWSApplicationMigrationConnectorManagementRole` IAM role with trust policy for `ssm.amazonaws.com`, attach `AmazonSSMManagedInstanceCore` managed policy, and inline policy with CloudWatch Logs, S3 GetObject (scoped to MGN bucket), conditional S3 PutObject (logs bucket), STS AssumeRole (scoped to sharing role pattern), and SecretsManager GetSecretValue (with ResourceTag condition)
- [x] 2.6 Apply required tags (Project, Environment, ManagedBy) to all roles
- [x] 2.7 Add Outputs section exporting ConnectorInstallerRoleArn and ConnectorManagementRoleArn

## Task 3: Create Custom Resource Lambda Function

Create the Lambda function code for the Management Account Custom Resources.

- [x] 3.1 Create `lambda/mgn_organization_setup.py` with handler function that dispatches on `ResourceType` property (EnableTrustedAccess vs RegisterDelegatedAdmin)
- [x] 3.2 Implement `handle_trusted_access`: on Create/Update call `EnableAWSServiceAccess`, handle already-enabled case idempotently; on Delete return SUCCESS without disabling
- [x] 3.3 Implement `handle_delegated_admin`: on Create/Update call `RegisterDelegatedAdministrator`, handle already-registered case idempotently; on Delete call `DeregisterDelegatedAdministrator` and handle already-deregistered case
- [x] 3.4 Add error handling with descriptive messages for AccessDeniedException, AccountNotFoundException, and general exceptions; always call cfnresponse.send

## Task 4: Create Management Account Template

Create the management account CloudFormation template with Custom Resources and StackSet.

- [x] 4.1 Create `mgn-management-account.yaml` with AWSTemplateFormatVersion, Description, and Metadata (AWS::CloudFormation::Interface)
- [x] 4.2 Define parameters: `OperationsAccountId` (with AllowedPattern `^\d{12}$`), `TargetOUs` (CommaDelimitedList), and `Environment` (with default and AllowedValues)
- [x] 4.3 Create `MGNOrganizationSetupRole` IAM role for Lambda with permissions scoped to Organizations APIs (EnableAWSServiceAccess, DisableAWSServiceAccess, RegisterDelegatedAdministrator, DeregisterDelegatedAdministrator, ListDelegatedAdministrators) and CloudWatch Logs
- [x] 4.4 Create `MGNOrganizationSetupFunction` Lambda function (Python 3.12, inline code or ZipFile) referencing the execution role, with 60-second timeout
- [x] 4.5 Create `EnableTrustedAccess` Custom Resource referencing the Lambda function with ResourceType property
- [x] 4.6 Create `RegisterDelegatedAdmin` Custom Resource referencing the Lambda function with ResourceType and OperationsAccountId properties, with DependsOn on EnableTrustedAccess
- [x] 4.7 Create `MGNCrossAccountStackSet` (AWS::CloudFormation::StackSet) with PermissionModel SERVICE_MANAGED, AutoDeployment enabled with RetainStacksOnAccountRemoval false, CAPABILITY_NAMED_IAM, OperationPreferences with FailureToleranceCount equal to MaxConcurrentCount, and inline TemplateBody containing the member account template content
- [x] 4.8 Configure StackInstancesGroup targeting the TargetOUs parameter with the current region
- [x] 4.9 Apply required tags (Project, Environment, ManagedBy) to all resources including the StackSet
- [x] 4.10 Add Outputs section exporting the StackSetId

## Task 5: Template Validation and Linting

Validate all templates for correctness and security best practices.

- [x] 5.1 Run `cfn-lint` against all three templates and fix any reported issues
- [x] 5.2 Verify all parameters have ConstraintDescription properties
- [x] 5.3 Verify no IAM policies use wildcard Resource except where AWS API requires it (document exceptions)
- [x] 5.4 Verify all taggable resources have Project, Environment, and ManagedBy tags

## Task 6: Lambda Unit Tests

Write unit tests for the Custom Resource Lambda function.

- [x] 6.1 Set up test file `tests/test_mgn_organization_setup.py` with pytest and mocked boto3 Organizations client
- [x] 6.2 Write tests for EnableTrustedAccess: Create succeeds, Create handles already-enabled, Delete is no-op
- [x] 6.3 Write tests for RegisterDelegatedAdmin: Create succeeds, Create handles already-registered, Delete calls DeregisterDelegatedAdministrator, Delete handles already-deregistered
- [x] 6.4 Write tests for error cases: AccountNotFoundException returns FAILED with descriptive message, AccessDeniedException returns FAILED with descriptive message

## Task 7: Documentation

Create deployment documentation.

- [x] 7.1 Create a README.md with solution overview, prerequisites, deployment order, parameter descriptions for each template, and cleanup instructions
