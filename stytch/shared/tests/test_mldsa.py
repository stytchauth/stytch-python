#!/usr/bin/env python3

import time
import unittest
import warnings
from typing import Any, Dict, Optional, cast
from unittest.mock import patch

import jwt
from cryptography.exceptions import UnsupportedAlgorithm

import stytch
from stytch.shared import jwt_helpers, mldsa
from stytch.shared.jwks_client import StytchJWKClient
from stytch.shared.tests.mldsa_fixtures import (
    BASE_URL,
    ISSUER,
    JWKS,
    MLDSA_KID,
    MLDSA_PRIVATE_KEY,
    PROJECT_ID,
    RSA_KID,
    RSA_PRIVATE_KEY,
    SIGNERS,
    TOKENS,
    JWKSServer,
    b64url,
    claims,
    jwks_client,
    jwks_without_mldsa,
    sign_mldsa,
)

OK = "ok"
REJECTED = "rejected"
KEY_NOT_FOUND = "key_not_found"


def _outcome(
    client: Any,
    token: str,
    max_token_age_seconds: Optional[int] = None,
    leeway: int = 0,
) -> str:
    try:
        result = jwt_helpers.authenticate_jwt_local(
            jwks_client=client,
            project_id=PROJECT_ID,
            jwt=token,
            base_url=BASE_URL,
            max_token_age_seconds=max_token_age_seconds,
            leeway=leeway,
        )
    except jwt.PyJWKClientError:
        return KEY_NOT_FOUND
    return REJECTED if result is None else OK


async def _outcome_async(client: Any, token: str) -> str:
    try:
        result = await jwt_helpers.authenticate_jwt_local_async(
            jwks_client=client, project_id=PROJECT_ID, jwt=token, base_url=BASE_URL
        )
    except jwt.PyJWKClientError:
        return KEY_NOT_FOUND
    return REJECTED if result is None else OK


# What each fixture "expect" means at the jwt_helpers boundary, which returns
# None for a bad signature or bad claims and raises when no key is found. The
# "reject" tokens name a kid whose key has the other algorithm's type.
FIXTURE_OUTCOMES: Dict[str, str] = {
    "ok": OK,
    "unknown_kid": KEY_NOT_FOUND,
    "bad_signature": REJECTED,
    "expired": REJECTED,
    "bad_claims": REJECTED,
    "reject": KEY_NOT_FOUND,
}


class _ServedJWKS:
    def setUp(self) -> None:
        self.server = JWKSServer()
        self.client = jwks_client(self.server.url)

    def tearDown(self) -> None:
        self.server.close()


class TestFixtureTokens(_ServedJWKS, unittest.TestCase):
    def test_every_fixture_token(self) -> None:
        self.assertEqual(len(TOKENS), 10)
        for name, fixture in sorted(TOKENS.items()):
            with self.subTest(name), warnings.catch_warnings():
                warnings.simplefilter("error")
                got = _outcome(self.client, fixture["token"])
                self.assertEqual(got, FIXTURE_OUTCOMES[fixture["expect"]])

    def test_tampered_token_fails_on_its_signature(self) -> None:
        key = self.client.get_mldsa_key(MLDSA_KID)
        with self.assertRaises(jwt.InvalidSignatureError):
            mldsa.verify_signature(TOKENS["tampered_mldsa"]["token"], key)

    def test_expired_and_wrong_claims_tokens_have_genuine_signatures(self) -> None:
        key = self.client.get_mldsa_key(MLDSA_KID)
        for name in [
            "valid_mldsa",
            "expired_mldsa",
            "wrong_aud_mldsa",
            "wrong_iss_mldsa",
        ]:
            with self.subTest(name):
                mldsa.verify_signature(TOKENS[name]["token"], key)

    def test_unknown_kid_refreshes_once(self) -> None:
        self.client.get_jwk_set()
        hits = self.server.hits
        self.assertEqual(
            _outcome(self.client, TOKENS["unknown_kid_mldsa"]["token"]), KEY_NOT_FOUND
        )
        self.assertEqual(self.server.hits, hits + 1)

    def test_valid_mldsa_claims(self) -> None:
        result = jwt_helpers.authenticate_jwt_local(
            jwks_client=self.client,
            project_id=PROJECT_ID,
            jwt=TOKENS["valid_mldsa"]["token"],
            base_url=BASE_URL,
        )
        assert result is not None
        self.assertEqual(result.reserved_claims["iss"], ISSUER)
        self.assertEqual(result.untyped_claims, {"scope": "read:users write:users"})


class TestFixtureTokensAsync(_ServedJWKS, unittest.IsolatedAsyncioTestCase):
    async def test_every_fixture_token_async(self) -> None:
        for name, fixture in sorted(TOKENS.items()):
            with self.subTest(name):
                got = await _outcome_async(self.client, fixture["token"])
                self.assertEqual(got, FIXTURE_OUTCOMES[fixture["expect"]])


# Each case runs once per algorithm. Both must give the expected outcome.
def _claim_cases() -> Dict[str, Any]:
    now = int(time.time())
    return {
        "valid": (claims(), {}, OK),
        "aud as a string": (claims(aud=PROJECT_ID), {}, OK),
        "issuer is the base URL": (claims(iss=BASE_URL.rstrip("/")), {}, OK),
        "wrong aud": (claims(aud=["project-test-other"]), {}, REJECTED),
        "wrong iss": (claims(iss="stytch.com/project-test-other"), {}, REJECTED),
        "missing aud": (claims(aud=None), {}, REJECTED),
        "missing iss": (claims(iss=None), {}, REJECTED),
        "missing exp": (claims(exp=None), {}, REJECTED),
        "missing iat": (claims(iat=None), {}, REJECTED),
        "missing nbf": (claims(nbf=None), {}, REJECTED),
        "expired": (claims(exp=now - 30), {}, REJECTED),
        "expired within leeway": (claims(exp=now - 30), {"leeway": 60}, OK),
        "not yet valid": (claims(nbf=now + 30), {}, REJECTED),
        "not yet valid within leeway": (claims(nbf=now + 30), {"leeway": 60}, OK),
        "max age not reached": (claims(), {"max_token_age_seconds": 60}, OK),
        "max age exceeded": (
            claims(iat=now - 120, nbf=now - 120),
            {"max_token_age_seconds": 60},
            REJECTED,
        ),
        "max age zero": (claims(), {"max_token_age_seconds": 0}, REJECTED),
    }


class TestClaimChecksMatchAcrossAlgorithms(_ServedJWKS, unittest.TestCase):
    def test_claim_cases(self) -> None:
        for name, (payload, kwargs, expected) in _claim_cases().items():
            for algorithm, sign in SIGNERS.items():
                with self.subTest(name, algorithm=algorithm):
                    got = _outcome(self.client, sign(payload), **kwargs)
                    self.assertEqual(got, expected)


class TestAlgorithmKeyBinding(_ServedJWKS, unittest.TestCase):
    def test_mldsa_header_with_rsa_kid_is_rejected(self) -> None:
        token = sign_mldsa(claims(), kid=RSA_KID)
        self.assertEqual(_outcome(self.client, token), KEY_NOT_FOUND)

    def test_rs256_signature_relabelled_as_mldsa_is_rejected(self) -> None:
        rs256 = jwt.encode(
            claims(), RSA_PRIVATE_KEY, algorithm="RS256", headers={"kid": MLDSA_KID}
        )
        header = b64url(b'{"alg":"ML-DSA-44","kid":"' + MLDSA_KID.encode() + b'"}')
        token = header + rs256[rs256.index(".") :]
        self.assertEqual(_outcome(self.client, token), REJECTED)

    def test_verifier_refuses_non_mldsa_keys(self) -> None:
        with self.assertRaises(jwt.InvalidKeyError):
            mldsa.verify_signature(sign_mldsa(claims()), RSA_PRIVATE_KEY.public_key())

    def test_pyjwt_default_algorithms_do_not_include_mldsa(self) -> None:
        with self.assertRaises(jwt.InvalidAlgorithmError):
            jwt.decode(
                sign_mldsa(claims()),
                cast(Any, MLDSA_PRIVATE_KEY.public_key()),
                algorithms=["ML-DSA-44"],
                audience=PROJECT_ID,
            )

    def test_plain_pyjwk_client_cannot_verify_mldsa(self) -> None:
        client = jwt.PyJWKClient(self.server.url)
        self.assertEqual(_outcome(client, sign_mldsa(claims())), KEY_NOT_FOUND)
        self.assertEqual(_outcome(client, SIGNERS["RS256"](claims())), OK)


def _akp(kid: str, **fields: Any) -> Dict[str, Any]:
    base = next(k for k in JWKS["keys"] if k["kid"] == MLDSA_KID)
    return {**base, "kid": kid, **fields}


class TestJWKSParsing(unittest.TestCase):
    def test_unusable_akp_keys_are_skipped(self) -> None:
        valid_pub = _akp("x")["pub"]
        jwks = {
            "keys": JWKS["keys"]
            + [
                _akp("short", pub=valid_pub[:-8]),
                _akp("not-base64", pub="!" * len(valid_pub)),
                _akp("wrong-alg", alg="ML-DSA-65"),
                _akp("no-alg", alg=None),
                _akp("pub-not-string", pub=123),
            ]
        }
        server = JWKSServer(jwks)
        self.addCleanup(server.close)
        client = jwks_client(server.url)
        client.get_jwk_set()
        self.assertEqual(list(client._mldsa_keys), [MLDSA_KID])
        self.assertEqual(_outcome(client, SIGNERS["RS256"](claims())), OK)
        self.assertEqual(_outcome(client, sign_mldsa(claims())), OK)

    def test_key_published_after_first_fetch_is_found_by_refresh(self) -> None:
        server = JWKSServer(jwks_without_mldsa())
        self.addCleanup(server.close)
        client = jwks_client(server.url)
        token = sign_mldsa(claims())
        self.assertEqual(_outcome(client, token), KEY_NOT_FOUND)
        server.jwks = JWKS
        self.assertEqual(_outcome(client, token), OK)

    def test_mldsa_keys_expire_with_the_jwks_cache(self) -> None:
        server = JWKSServer()
        self.addCleanup(server.close)
        client = jwks_client(server.url, lifespan=0.5)
        token = sign_mldsa(claims())
        self.assertEqual(_outcome(client, token), OK)
        server.jwks = jwks_without_mldsa()
        self.assertEqual(_outcome(client, token), OK)
        time.sleep(0.6)
        self.assertEqual(_outcome(client, token), KEY_NOT_FOUND)

    def test_akp_only_jwks_verifies_mldsa(self) -> None:
        server = JWKSServer({"keys": [k for k in JWKS["keys"] if k["kty"] == "AKP"]})
        self.addCleanup(server.close)
        client = jwks_client(server.url)
        self.assertEqual(_outcome(client, sign_mldsa(claims())), OK)
        self.assertEqual(_outcome(client, sign_mldsa(claims())), OK)
        self.assertEqual(server.hits, 1)

    def test_akp_only_jwks_finds_a_new_key_when_the_cache_expires(self) -> None:
        server = JWKSServer({"keys": [_akp("other")]})
        self.addCleanup(server.close)
        client = jwks_client(server.url, lifespan=0.5)
        token = sign_mldsa(claims())
        self.assertEqual(_outcome(client, token), KEY_NOT_FOUND)
        server.jwks = {"keys": [k for k in JWKS["keys"] if k["kty"] == "AKP"]}
        time.sleep(0.6)
        self.assertEqual(_outcome(client, token), OK)

    def test_unsupported_backend_raises_a_specific_error(self) -> None:
        server = JWKSServer()
        self.addCleanup(server.close)
        with patch.object(
            mldsa.MLDSA44PublicKey,
            "from_public_bytes",
            side_effect=UnsupportedAlgorithm("no ML-DSA"),
        ):
            client = jwks_client(server.url)
            with self.assertRaises(mldsa.MLDSAUnsupportedError):
                jwt_helpers.authenticate_jwt_local(
                    jwks_client=client,
                    project_id=PROJECT_ID,
                    jwt=sign_mldsa(claims()),
                    base_url=BASE_URL,
                )
            self.assertEqual(_outcome(client, SIGNERS["RS256"](claims())), OK)


class TestClientsUseStytchJWKClient(unittest.TestCase):
    def test_consumer_and_b2b_clients(self) -> None:
        for client_cls in [stytch.Client, stytch.B2BClient]:
            with self.subTest(client_cls.__module__):
                client = client_cls(PROJECT_ID, "secret-test-123")
                self.assertIsInstance(client.jwks_client, StytchJWKClient)


if __name__ == "__main__":
    unittest.main()
