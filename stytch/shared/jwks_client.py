from __future__ import annotations

import time
from typing import Any, Dict, Optional

import jwt as pyjwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey
from jwt.jwk_set_cache import JWKSetCache

from stytch.shared import mldsa


class _RSACache(JWKSetCache):
    # PyJWT 2.15 parses on put, so a JWKS with no RSA keys would fail the
    # fetch before its ML-DSA keys are read.
    def put(self, jwk_set: Any) -> None:
        try:
            super().put(jwk_set)
        except pyjwt.PyJWKSetError:
            super().put(None)


class StytchJWKClient(pyjwt.PyJWKClient):
    """A PyJWKClient that also keeps the JWKS's ML-DSA-44 keys.

    PyJWK cannot represent AKP keys, so they are parsed from the same fetch and
    held beside PyJWT's key set, with the same cache lifetime.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._mldsa_keys: Dict[str, MLDSA44PublicKey] = {}
        self._mldsa_unsupported = False
        self._mldsa_fetched_at: Optional[float] = None
        if self.jwk_set_cache is not None:
            self.jwk_set_cache = _RSACache(self.jwk_set_cache.lifespan)

    def fetch_data(self) -> Any:
        data = super().fetch_data()
        keys: Dict[str, MLDSA44PublicKey] = {}
        unsupported = False
        jwks = data.get("keys") if isinstance(data, dict) else None
        for jwk in jwks if isinstance(jwks, list) else []:
            if not isinstance(jwk, dict) or not isinstance(jwk.get("kid"), str):
                continue
            try:
                key = mldsa.public_key_from_jwk(jwk)
            except UnsupportedAlgorithm:
                unsupported = True
                continue
            if key is not None:
                keys[jwk["kid"]] = key
        self._mldsa_keys = keys
        self._mldsa_unsupported = unsupported
        self._mldsa_fetched_at = time.monotonic()
        return data

    # Not get_jwk_set: PyJWKSet.from_dict raises on a JWKS with no RSA keys.
    def _load_mldsa_keys(self) -> None:
        if (
            self.jwk_set_cache is None
            or self._mldsa_fetched_at is None
            or time.monotonic() > self._mldsa_fetched_at + self.jwk_set_cache.lifespan
        ):
            self.fetch_data()

    def get_mldsa_key(self, kid: Any) -> MLDSA44PublicKey:
        if not isinstance(kid, str):
            raise pyjwt.PyJWKClientError("ML-DSA-44 tokens must have a string kid")
        self._load_mldsa_keys()
        key = self._mldsa_keys.get(kid)
        if key is None:
            try:
                # Refreshes the JWKS, under the same rate limit as RS256 lookups.
                self.get_signing_key(kid)
            except (pyjwt.PyJWKClientError, pyjwt.PyJWKSetError):
                pass
            key = self._mldsa_keys.get(kid)
        if key is not None:
            return key
        if self._mldsa_unsupported:
            raise mldsa.MLDSAUnsupportedError(
                "This cryptography build cannot verify ML-DSA-44. Install the "
                "cryptography>=48 wheel, or build it against OpenSSL 3.5+."
            )
        raise pyjwt.PyJWKClientError(
            f'Unable to find an ML-DSA-44 signing key that matches: "{kid}"'
        )
