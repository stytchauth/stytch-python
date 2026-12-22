#!/usr/bin/env python3

import unittest
from typing import Any
from unittest.mock import MagicMock

from stytch.b2b.api.idp import IDP as B2BIDP
from stytch.consumer.api.idp import IDP as ConsumerIDP
from stytch.consumer.api.m2m import M2M
from stytch.shared.tests.mldsa_fixtures import (
    PROJECT_ID,
    SIGNERS,
    TOKENS,
    JWKSServer,
    claims,
    jwks_client,
)

_ORG_CLAIM = "https://stytch.com/organization"


class _CallerDeps:
    def setUp(self) -> None:
        self.server = JWKSServer()
        api_base = MagicMock()
        api_base.base_url = "https://test.stytch.com/"
        self.deps: Any = dict(
            api_base=api_base,
            sync_client=MagicMock(),
            async_client=MagicMock(),
            jwks_client=jwks_client(self.server.url),
            project_id=PROJECT_ID,
        )

    def tearDown(self) -> None:
        self.server.close()


class TestMLDSACallers(_CallerDeps, unittest.TestCase):
    def test_m2m_authenticate_token(self) -> None:
        m2m = M2M(**self.deps)
        result = m2m.authenticate_token(
            access_token=TOKENS["valid_mldsa"]["token"], required_scopes=["read:users"]
        )
        assert result is not None
        self.assertEqual(result.scopes, ["read:users", "write:users"])
        self.assertIsNone(
            m2m.authenticate_token(access_token=TOKENS["tampered_mldsa"]["token"])
        )

    def test_consumer_idp_introspect_access_token_local(self) -> None:
        idp = ConsumerIDP(**self.deps, policy_cache=MagicMock())
        for algorithm, sign in SIGNERS.items():
            with self.subTest(algorithm):
                result = idp.introspect_access_token_local(access_token=sign(claims()))
                assert result is not None
                self.assertEqual(result.scope, "read:users write:users")
        self.assertIsNone(
            idp.introspect_access_token_local(
                access_token=TOKENS["wrong_aud_mldsa"]["token"]
            )
        )

    def test_b2b_idp_introspect_access_token_local(self) -> None:
        idp = B2BIDP(**self.deps, policy_cache=MagicMock())
        org = {"organization_id": "organization-test-123", "slug": "test-org"}
        for algorithm, sign in SIGNERS.items():
            with self.subTest(algorithm):
                token = sign(claims(**{_ORG_CLAIM: org}))
                result = idp.introspect_access_token_local(access_token=token)
                assert result is not None
                self.assertEqual(result.organization_claim, org)
        self.assertIsNone(
            idp.introspect_access_token_local(
                access_token=TOKENS["wrong_iss_mldsa"]["token"]
            )
        )


class TestMLDSACallersAsync(_CallerDeps, unittest.IsolatedAsyncioTestCase):
    async def test_m2m_authenticate_token_async(self) -> None:
        m2m = M2M(**self.deps)
        result = await m2m.authenticate_token_async(
            access_token=TOKENS["valid_mldsa"]["token"], required_scopes=["read:users"]
        )
        assert result is not None
        self.assertEqual(result.scopes, ["read:users", "write:users"])
        self.assertIsNone(
            await m2m.authenticate_token_async(
                access_token=TOKENS["expired_mldsa"]["token"]
            )
        )


if __name__ == "__main__":
    unittest.main()
