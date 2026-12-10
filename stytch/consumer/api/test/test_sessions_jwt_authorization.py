#!/usr/bin/env python3

import json
import time
import unittest
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from stytch.consumer.api.sessions import Sessions
from stytch.consumer.models.rbac import Policy, PolicyRole, PolicyRolePermission
from stytch.consumer.models.sessions import AuthorizationCheck
from stytch.shared.rbac_local import RBACConsumerPermissionError

PROJECT_ID = "project-test-abc123"
KID = "jwk-test-rsa"
_SESSION_CLAIM = "https://stytch.com/session"

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

JWKS: Dict[str, Any] = {
    "keys": [
        {
            **json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(PRIVATE_KEY.public_key())),
            "kid": KID,
            "alg": "RS256",
            "use": "sig",
        }
    ]
}

POLICY = Policy(
    roles=[
        PolicyRole(
            role_id="reader",
            description="Reads documents",
            permissions=[
                PolicyRolePermission(actions=["read"], resource_id="documents")
            ],
        ),
    ],
    resources=[],
    scopes=[],
)

READ_DOCUMENTS = AuthorizationCheck(resource_id="documents", action="read")


class _FellBackToAPI(Exception):
    pass


def _session_jwt(roles: List[str]) -> str:
    now = int(time.time())
    payload = {
        "aud": [PROJECT_ID],
        "iss": f"stytch.com/{PROJECT_ID}",
        "sub": "user-test-123",
        "exp": now + 300,
        "iat": now,
        "nbf": now,
        _SESSION_CLAIM: {
            "id": "session-test-123",
            "attributes": {},
            "authentication_factors": [],
            "last_accessed_at": "2026-01-01T00:00:00Z",
            "started_at": "2026-01-01T00:00:00Z",
            "expires_at": "2026-01-01T01:00:00Z",
            "roles": roles,
        },
    }
    return jwt.encode(payload, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})


def _make_sessions() -> Any:
    jwks_client = jwt.PyJWKClient(
        "https://test.stytch.com/v1/sessions/jwks/" + PROJECT_ID
    )
    jwks_client.fetch_data = MagicMock(return_value=JWKS)  # type: ignore[method-assign]

    policy_cache = MagicMock()
    policy_cache.get = MagicMock(return_value=POLICY)
    policy_cache.get_async = AsyncMock(return_value=POLICY)

    mock_api_base = MagicMock()
    mock_api_base.base_url = "https://test.stytch.com/"
    sessions: Any = Sessions(
        api_base=mock_api_base,
        sync_client=MagicMock(),
        async_client=MagicMock(),
        jwks_client=jwks_client,
        project_id=PROJECT_ID,
        policy_cache=policy_cache,
    )
    sessions.authenticate = MagicMock(side_effect=_FellBackToAPI)
    sessions.authenticate_async = AsyncMock(side_effect=_FellBackToAPI)
    return sessions


class TestAuthenticateJWTAuthorizationCheck(unittest.IsolatedAsyncioTestCase):
    def test_denies_roles_without_permission(self) -> None:
        sessions = _make_sessions()
        with self.assertRaises(RBACConsumerPermissionError):
            sessions.authenticate_jwt(
                session_jwt=_session_jwt(["stytch_user"]),
                authorization_check=READ_DOCUMENTS,
            )
        sessions.authenticate.assert_not_called()

    def test_allows_roles_with_permission(self) -> None:
        sessions = _make_sessions()
        resp = sessions.authenticate_jwt(
            session_jwt=_session_jwt(["stytch_user", "reader"]),
            authorization_check=READ_DOCUMENTS,
        )
        self.assertEqual(resp.status_code, 200)
        sessions.authenticate.assert_not_called()

    async def test_async_denies_roles_without_permission(self) -> None:
        sessions = _make_sessions()
        with self.assertRaises(RBACConsumerPermissionError):
            await sessions.authenticate_jwt_async(
                session_jwt=_session_jwt(["stytch_user"]),
                authorization_check=READ_DOCUMENTS,
            )
        sessions.authenticate_async.assert_not_awaited()

    async def test_async_allows_roles_with_permission(self) -> None:
        sessions = _make_sessions()
        resp = await sessions.authenticate_jwt_async(
            session_jwt=_session_jwt(["stytch_user", "reader"]),
            authorization_check=READ_DOCUMENTS,
        )
        self.assertEqual(resp.status_code, 200)
        sessions.authenticate_async.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
