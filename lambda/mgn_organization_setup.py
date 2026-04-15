"""
CloudFormation Custom Resource Lambda handler for MGN Organization setup.

Dispatches on the ResourceType property to handle:
- EnableTrustedAccess: Enables AWS Organizations trusted access for MGN
- RegisterDelegatedAdmin: Registers an account as MGN delegated administrator
"""

import boto3
import cfnresponse
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

organizations_client = boto3.client("organizations")


def handle_trusted_access(request_type, event):
    """Handle EnableTrustedAccess custom resource lifecycle events.

    On Create/Update: Enables AWS Organizations trusted access for MGN.
    On Delete: No-op — preserves org-wide MGN configuration.
    """
    if request_type in ("Create", "Update"):
        logger.info("Enabling trusted access for mgn.amazonaws.com")
        # EnableAWSServiceAccess is idempotent — calling it when already
        # enabled succeeds without error. Any real errors (permissions,
        # org not in use) will propagate as exceptions to the parent handler.
        organizations_client.enable_aws_service_access(
            ServicePrincipal="mgn.amazonaws.com"
        )
        logger.info("Trusted access enabled for mgn.amazonaws.com")
    elif request_type == "Delete":
        logger.info(
            "Delete requested for EnableTrustedAccess — "
            "skipping disable to preserve org-wide MGN configuration"
        )


def handle_delegated_admin(request_type, event):
    """Handle RegisterDelegatedAdmin custom resource lifecycle events.

    On Create/Update: Registers the Operations Account as MGN delegated
    administrator. Handles the already-registered case idempotently.
    On Delete: Deregisters the delegated administrator. Handles the
    already-deregistered case gracefully.
    """
    account_id = event["ResourceProperties"]["OperationsAccountId"]
    service_principal = "mgn.amazonaws.com"

    if request_type in ("Create", "Update"):
        logger.info(
            "Registering account %s as delegated administrator for %s",
            account_id,
            service_principal,
        )
        try:
            organizations_client.register_delegated_administrator(
                AccountId=account_id, ServicePrincipal=service_principal
            )
            logger.info(
                "Account %s registered as delegated administrator", account_id
            )
        except organizations_client.exceptions.AccountAlreadyRegisteredException:
            logger.info(
                "Account %s is already registered as delegated administrator — "
                "no action needed",
                account_id,
            )
    elif request_type == "Delete":
        logger.info(
            "Deregistering account %s as delegated administrator for %s",
            account_id,
            service_principal,
        )
        try:
            organizations_client.deregister_delegated_administrator(
                AccountId=account_id, ServicePrincipal=service_principal
            )
            logger.info(
                "Account %s deregistered as delegated administrator", account_id
            )
        except organizations_client.exceptions.AccountNotRegisteredException:
            logger.info(
                "Account %s is not registered as delegated administrator — "
                "no action needed",
                account_id,
            )



def handler(event, context):
    """CloudFormation Custom Resource handler.

    Extracts RequestType and ResourceType from the event, then dispatches
    to the appropriate handler function. Provides descriptive error messages
    for AccessDeniedException, AccountNotFoundException, and general exceptions.
    Always calls cfnresponse.send to prevent CloudFormation from hanging.
    """
    resource_type = event.get("ResourceProperties", {}).get("ResourceType", "unknown")
    try:
        redacted_event = {k: v for k, v in event.items() if k != "ResponseURL"}
        logger.info("Received event: %s", redacted_event)
        request_type = event["RequestType"]  # Create, Update, Delete
        resource_type = event["ResourceProperties"]["ResourceType"]

        if resource_type == "EnableTrustedAccess":
            handle_trusted_access(request_type, event)
        elif resource_type == "RegisterDelegatedAdmin":
            handle_delegated_admin(request_type, event)
        else:
            raise ValueError(f"Unknown ResourceType: {resource_type}")

        cfnresponse.send(event, context, cfnresponse.SUCCESS, {})
    except organizations_client.exceptions.AccessDeniedException as e:
        message = (
            f"Insufficient permissions to perform {resource_type} operation. "
            f"Ensure the Lambda execution role has the required Organizations "
            f"API permissions. Details: {e}"
        )
        logger.error(message)
        cfnresponse.send(event, context, cfnresponse.FAILED, {"Error": message})
    except organizations_client.exceptions.AccountNotFoundException as e:
        account_id = event.get("ResourceProperties", {}).get(
            "OperationsAccountId", "unknown"
        )
        message = (
            f"Account {account_id} was not found in the Organization. "
            f"Verify the OperationsAccountId parameter is correct and the "
            f"account is a member of this Organization. Details: {e}"
        )
        logger.error(message)
        cfnresponse.send(event, context, cfnresponse.FAILED, {"Error": message})
    except Exception as e:
        message = (
            f"Unexpected error during {resource_type} operation: {e}"
        )
        logger.error(message)
        cfnresponse.send(event, context, cfnresponse.FAILED, {"Error": message})
