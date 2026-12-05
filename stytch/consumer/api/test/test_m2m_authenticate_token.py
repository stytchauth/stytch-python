#!/usr/bin/env python3

import unittest
from unittest.mock import MagicMock, patch

from stytch.consumer.api.m2m import M2M
from stytch.shared.jwt_helpers import GenericClaims

FAKE_JWT = "fake.jwt.token"
FAKE_PROJECT_ID = "project-test-abc123"

FAKE_GENERIC_CLAIMS = GenericClaims(
    reserved_claims={"sub": "m2m-client-test-123", "exp": 9999999999},
    untyped_claims={"scope": "read:docs write:docs"},
)

SESSION_CLAIMS = GenericClaims(
    reserved_claims={"sub": "user-test-123", "exp": 9999999999},
    untyped_claims={
        "scope": "read:docs write:docs",
        "https://stytch.com/session": {"id": "session-test-123"},
    },
)


def _make_m2m() -> M2M:
    mock_api_base = MagicMock()
    mock_api_base.base_url = "https://test.stytch.com/"
    return M2M(
        api_base=mock_api_base,
        sync_client=MagicMock(),
        async_client=MagicMock(),
        jwks_client=MagicMock(),
        project_id=FAKE_PROJECT_ID,
    )


class TestM2MAuthenticateToken(unittest.TestCase):
    def setUp(self) -> None:
        self.m2m = _make_m2m()

    @patch("stytch.consumer.api.m2m.jwt_helpers.authenticate_jwt_local")
    def test_returns_none_for_invalid_jwt(self, mock_jwt) -> None:
        mock_jwt.return_value = None
        self.assertIsNone(self.m2m.authenticate_token(access_token=FAKE_JWT))

    @patch("stytch.consumer.api.m2m.jwt_helpers.authenticate_jwt_local")
    def test_returns_claims_for_valid_jwt(self, mock_jwt) -> None:
        mock_jwt.return_value = FAKE_GENERIC_CLAIMS
        result = self.m2m.authenticate_token(access_token=FAKE_JWT)
        self.assertIsNotNone(result)
        if result is not None:
            self.assertEqual(result.client_id, "m2m-client-test-123")
            self.assertEqual(result.scopes, ["read:docs", "write:docs"])

    @patch("stytch.consumer.api.m2m.jwt_helpers.authenticate_jwt_local")
    def test_returns_none_for_session_jwt(self, mock_jwt) -> None:
        mock_jwt.return_value = SESSION_CLAIMS
        self.assertIsNone(self.m2m.authenticate_token(access_token=FAKE_JWT))


if __name__ == "__main__":
    unittest.main()
