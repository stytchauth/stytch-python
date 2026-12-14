#!/usr/bin/env python3

import unittest
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock

from stytch.b2b.api.sessions import Sessions as B2BSessions
from stytch.consumer.api.sessions import Sessions as ConsumerSessions
from stytch.shared.tests.mldsa_fixtures import (
    PROJECT_ID,
    JWKSServer,
    claims,
    jwks_client,
    sign_mldsa,
    sign_rs256,
)

_SESSION_CLAIM = "https://stytch.com/session"
_ORG_CLAIM = "https://stytch.com/organization"


class _FellBackToAPI(Exception):
    pass


def _session_payload() -> Dict[str, Any]:
    return claims(
        sub="user-test-123",
        scope=None,
        **{
            _SESSION_CLAIM: {
                "id": "session-test-123",
                "attributes": {},
                "authentication_factors": [],
                "last_accessed_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
                "expires_at": "2026-01-01T01:00:00Z",
                "roles": ["stytch_member"],
            },
            _ORG_CLAIM: {"organization_id": "org-test-123", "slug": "test-org"},
        },
    )


SIGNED_SESSIONS = {
    "RS256": lambda: sign_rs256(_session_payload()),
    "ML-DSA-44": lambda: sign_mldsa(_session_payload()),
}


def _unknown_key_jwt() -> str:
    return sign_mldsa(_session_payload(), kid="jwk-test-not-in-jwks")


SESSIONS_CLASSES = [ConsumerSessions, B2BSessions]


class TestSessionJWTWithUnknownSigningKey(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.server = JWKSServer()

    def tearDown(self) -> None:
        self.server.close()

    def _make_sessions(self, sessions_cls: Any) -> Any:
        mock_api_base = MagicMock()
        mock_api_base.base_url = "https://test.stytch.com/"
        sessions = sessions_cls(
            api_base=mock_api_base,
            sync_client=MagicMock(),
            async_client=MagicMock(),
            jwks_client=jwks_client(self.server.url),
            project_id=PROJECT_ID,
            policy_cache=MagicMock(),
        )
        sessions.authenticate = MagicMock(side_effect=_FellBackToAPI)
        sessions.authenticate_async = AsyncMock(side_effect=_FellBackToAPI)
        return sessions

    def test_authenticate_jwt_falls_back_to_api(self) -> None:
        for sessions_cls in SESSIONS_CLASSES:
            with self.subTest(sessions_cls.__module__):
                sessions = self._make_sessions(sessions_cls)
                with self.assertRaises(_FellBackToAPI):
                    sessions.authenticate_jwt(session_jwt=_unknown_key_jwt())

    async def test_authenticate_jwt_async_falls_back_to_api(self) -> None:
        for sessions_cls in SESSIONS_CLASSES:
            with self.subTest(sessions_cls.__module__):
                sessions = self._make_sessions(sessions_cls)
                with self.assertRaises(_FellBackToAPI):
                    await sessions.authenticate_jwt_async(
                        session_jwt=_unknown_key_jwt()
                    )

    def test_authenticate_jwt_verifies_locally(self) -> None:
        for sessions_cls in SESSIONS_CLASSES:
            for algorithm, sign in SIGNED_SESSIONS.items():
                with self.subTest(sessions_cls.__module__, algorithm=algorithm):
                    sessions = self._make_sessions(sessions_cls)
                    resp = sessions.authenticate_jwt(session_jwt=sign())
                    self.assertEqual(resp.status_code, 200)
                    sessions.authenticate.assert_not_called()

    async def test_authenticate_jwt_async_verifies_locally(self) -> None:
        for sessions_cls in SESSIONS_CLASSES:
            for algorithm, sign in SIGNED_SESSIONS.items():
                with self.subTest(sessions_cls.__module__, algorithm=algorithm):
                    sessions = self._make_sessions(sessions_cls)
                    resp = await sessions.authenticate_jwt_async(session_jwt=sign())
                    self.assertEqual(resp.status_code, 200)
                    sessions.authenticate_async.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
