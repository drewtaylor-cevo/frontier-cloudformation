"""Unit tests for the MGN Organization Setup Custom Resource Lambda handler."""

import sys
import types
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Stub out cfnresponse before importing the Lambda module.
# cfnresponse is injected by CloudFormation at deploy time and is not
# available as a regular pip package.
# ---------------------------------------------------------------------------
cfnresponse_stub = types.ModuleType("cfnresponse")
cfnresponse_stub.SUCCESS = "SUCCESS"
cfnresponse_stub.FAILED = "FAILED"
cfnresponse_stub.send = MagicMock()
sys.modules["cfnresponse"] = cfnresponse_stub


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _reset_cfnresponse():
    """Reset the cfnresponse.send mock before every test."""
    cfnresponse_stub.send.reset_mock()


@pytest.fixture()
def mock_orgs_client():
    """Return a mocked boto3 Organizations client and patch it into the Lambda module.

    The fixture also wires up realistic botocore-style exception classes so
    that ``client.exceptions.<Name>`` works the same way as a real client.
    """
    client = MagicMock()

    # -- Build exception classes that behave like real botocore ClientError --
    class _BotoException(Exception):
        def __init__(self, message=""):
            self.response = {"Error": {"Message": message}}
            super().__init__(message)

    class AccessDeniedException(_BotoException):
        pass

    class AccountNotFoundException(_BotoException):
        pass

    class AccountAlreadyRegisteredException(_BotoException):
        pass

    class AccountNotRegisteredException(_BotoException):
        pass

    exceptions = MagicMock()
    exceptions.AccessDeniedException = AccessDeniedException
    exceptions.AccountNotFoundException = AccountNotFoundException
    exceptions.AccountAlreadyRegisteredException = AccountAlreadyRegisteredException
    exceptions.AccountNotRegisteredException = AccountNotRegisteredException
    client.exceptions = exceptions

    with patch("lambda.mgn_organization_setup.organizations_client", client):
        yield client


@pytest.fixture()
def lambda_context():
    """Minimal Lambda context object expected by cfnresponse.send."""
    ctx = MagicMock()
    ctx.log_stream_name = "test-log-stream"
    return ctx


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_event(request_type, resource_type, extra_props=None):
    """Build a CloudFormation Custom Resource event dict."""
    props = {"ResourceType": resource_type}
    if extra_props:
        props.update(extra_props)
    return {
        "RequestType": request_type,
        "ResourceProperties": props,
        "StackId": "arn:aws:cloudformation:us-east-1:123456789012:stack/test/guid",
        "RequestId": "test-request-id",
        "LogicalResourceId": "TestResource",
        "ResponseURL": "https://cloudformation-custom-resource-response.example.com",
    }


# ---------------------------------------------------------------------------
# Tests – EnableTrustedAccess
# ---------------------------------------------------------------------------

import importlib
_lambda_mod = importlib.import_module("lambda.mgn_organization_setup")
handler = _lambda_mod.handler


class TestEnableTrustedAccessCreate:
    """Validates: Requirements 1.1, 1.2"""

    def test_enable_trusted_access_create_succeeds(
        self, mock_orgs_client, lambda_context
    ):
        """Create event calls enable_aws_service_access and sends SUCCESS."""
        event = _make_event("Create", "EnableTrustedAccess")

        handler(event, lambda_context)

        mock_orgs_client.enable_aws_service_access.assert_called_once_with(
            ServicePrincipal="mgn.amazonaws.com"
        )
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )

    def test_enable_trusted_access_create_already_enabled(
        self, mock_orgs_client, lambda_context
    ):
        """Create when already enabled still succeeds (API is idempotent)."""
        # The real AWS API simply returns success when already enabled,
        # so the mock's default (no side_effect) already models that.
        event = _make_event("Create", "EnableTrustedAccess")

        handler(event, lambda_context)

        mock_orgs_client.enable_aws_service_access.assert_called_once_with(
            ServicePrincipal="mgn.amazonaws.com"
        )
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )


class TestEnableTrustedAccessDelete:
    """Validates: Requirement 1.4"""

    def test_enable_trusted_access_delete_is_noop(
        self, mock_orgs_client, lambda_context
    ):
        """Delete event does NOT call enable/disable and sends SUCCESS."""
        event = _make_event("Delete", "EnableTrustedAccess")

        handler(event, lambda_context)

        mock_orgs_client.enable_aws_service_access.assert_not_called()
        mock_orgs_client.disable_aws_service_access.assert_not_called()
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )


# ---------------------------------------------------------------------------
# Tests – RegisterDelegatedAdmin
# ---------------------------------------------------------------------------

OPS_ACCOUNT_ID = "111222333444"


class TestRegisterDelegatedAdminCreate:
    """Validates: Requirements 2.1, 2.2"""

    def test_register_delegated_admin_create_succeeds(
        self, mock_orgs_client, lambda_context
    ):
        """Create event calls register_delegated_administrator and sends SUCCESS."""
        event = _make_event(
            "Create",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        mock_orgs_client.register_delegated_administrator.assert_called_once_with(
            AccountId=OPS_ACCOUNT_ID, ServicePrincipal="mgn.amazonaws.com"
        )
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )

    def test_register_delegated_admin_create_already_registered(
        self, mock_orgs_client, lambda_context
    ):
        """Create when already registered still sends SUCCESS."""
        mock_orgs_client.register_delegated_administrator.side_effect = (
            mock_orgs_client.exceptions.AccountAlreadyRegisteredException(
                "Account is already a delegated administrator"
            )
        )
        event = _make_event(
            "Create",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        mock_orgs_client.register_delegated_administrator.assert_called_once()
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )


class TestRegisterDelegatedAdminDelete:
    """Validates: Requirement 2.5"""

    def test_register_delegated_admin_delete_calls_deregister(
        self, mock_orgs_client, lambda_context
    ):
        """Delete event calls deregister_delegated_administrator and sends SUCCESS."""
        event = _make_event(
            "Delete",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        mock_orgs_client.deregister_delegated_administrator.assert_called_once_with(
            AccountId=OPS_ACCOUNT_ID, ServicePrincipal="mgn.amazonaws.com"
        )
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )

    def test_register_delegated_admin_delete_already_deregistered(
        self, mock_orgs_client, lambda_context
    ):
        """Delete when already deregistered still sends SUCCESS."""
        mock_orgs_client.deregister_delegated_administrator.side_effect = (
            mock_orgs_client.exceptions.AccountNotRegisteredException(
                "Account is not a delegated administrator"
            )
        )
        event = _make_event(
            "Delete",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        mock_orgs_client.deregister_delegated_administrator.assert_called_once()
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )


# ---------------------------------------------------------------------------
# Tests – Error Cases
# ---------------------------------------------------------------------------


class TestErrorCases:
    """Validates: Requirements 1.3, 2.4"""

    def test_account_not_found_returns_failed_with_descriptive_message(
        self, mock_orgs_client, lambda_context
    ):
        """AccountNotFoundException sends FAILED with message containing account ID."""
        mock_orgs_client.register_delegated_administrator.side_effect = (
            mock_orgs_client.exceptions.AccountNotFoundException(
                "Account not found"
            )
        )
        event = _make_event(
            "Create",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        cfnresponse_stub.send.assert_called_once()
        call_args = cfnresponse_stub.send.call_args
        assert call_args[0][2] == cfnresponse_stub.FAILED
        response_data = call_args[0][3]
        assert "Error" in response_data
        assert OPS_ACCOUNT_ID in response_data["Error"]
        assert "was not found in the Organization" in response_data["Error"]
        assert "Verify the OperationsAccountId parameter is correct" in response_data["Error"]

    def test_access_denied_returns_failed_with_descriptive_message(
        self, mock_orgs_client, lambda_context
    ):
        """AccessDeniedException sends FAILED with permission guidance."""
        mock_orgs_client.enable_aws_service_access.side_effect = (
            mock_orgs_client.exceptions.AccessDeniedException(
                "User is not authorized"
            )
        )
        event = _make_event("Create", "EnableTrustedAccess")

        handler(event, lambda_context)

        cfnresponse_stub.send.assert_called_once()
        call_args = cfnresponse_stub.send.call_args
        assert call_args[0][2] == cfnresponse_stub.FAILED
        response_data = call_args[0][3]
        assert "Error" in response_data
        assert "Insufficient permissions to perform" in response_data["Error"]
        assert "Ensure the Lambda execution role has the required Organizations API permissions" in response_data["Error"]


# ---------------------------------------------------------------------------
# Tests – Update Request Type
# ---------------------------------------------------------------------------


class TestEnableTrustedAccessUpdate:
    """Validates: Update is treated the same as Create for EnableTrustedAccess."""

    def test_enable_trusted_access_update_calls_enable(
        self, mock_orgs_client, lambda_context
    ):
        """Update event calls enable_aws_service_access and sends SUCCESS."""
        event = _make_event("Update", "EnableTrustedAccess")

        handler(event, lambda_context)

        mock_orgs_client.enable_aws_service_access.assert_called_once_with(
            ServicePrincipal="mgn.amazonaws.com"
        )
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )


class TestRegisterDelegatedAdminUpdate:
    """Validates: Update is treated the same as Create for RegisterDelegatedAdmin."""

    def test_register_delegated_admin_update_calls_register(
        self, mock_orgs_client, lambda_context
    ):
        """Update event calls register_delegated_administrator and sends SUCCESS."""
        event = _make_event(
            "Update",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        mock_orgs_client.register_delegated_administrator.assert_called_once_with(
            AccountId=OPS_ACCOUNT_ID, ServicePrincipal="mgn.amazonaws.com"
        )
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )

    def test_register_delegated_admin_update_already_registered(
        self, mock_orgs_client, lambda_context
    ):
        """Update when already registered still sends SUCCESS."""
        mock_orgs_client.register_delegated_administrator.side_effect = (
            mock_orgs_client.exceptions.AccountAlreadyRegisteredException(
                "Account is already a delegated administrator"
            )
        )
        event = _make_event(
            "Update",
            "RegisterDelegatedAdmin",
            extra_props={"OperationsAccountId": OPS_ACCOUNT_ID},
        )

        handler(event, lambda_context)

        mock_orgs_client.register_delegated_administrator.assert_called_once()
        cfnresponse_stub.send.assert_called_once_with(
            event, lambda_context, cfnresponse_stub.SUCCESS, {}
        )


# ---------------------------------------------------------------------------
# Tests – Unknown ResourceType
# ---------------------------------------------------------------------------


class TestUnknownResourceType:
    """Validates: the ValueError branch for unknown ResourceType values."""

    def test_unknown_resource_type_sends_failed(
        self, mock_orgs_client, lambda_context
    ):
        """An unrecognized ResourceType sends FAILED with error message."""
        event = _make_event("Create", "SomethingInvalid")

        handler(event, lambda_context)

        cfnresponse_stub.send.assert_called_once()
        call_args = cfnresponse_stub.send.call_args
        assert call_args[0][2] == cfnresponse_stub.FAILED
        response_data = call_args[0][3]
        assert "Error" in response_data
        assert "Unknown ResourceType: SomethingInvalid" in response_data["Error"]
