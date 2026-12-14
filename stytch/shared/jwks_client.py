from __future__ import annotations

from typing import Any, Dict

import jwt as pyjwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey

from stytch.shared import mldsa


class StytchJWKClient(pyjwt.PyJWKClient):
    """A PyJWKClient that also keeps the JWKS's ML-DSA-44 keys.

    PyJWK cannot represent AKP keys, so they are parsed from the same fetch and
    held beside PyJWT's key set, with the same cache lifetime.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._mldsa_keys: Dict[str, MLDSA44PublicKey] = {}
        self._mldsa_unsupported = False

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
        return data

    def get_mldsa_key(self, kid: Any) -> MLDSA44PublicKey:
        if not isinstance(kid, str):
            raise pyjwt.PyJWKClientError("ML-DSA-44 tokens must have a string kid")
        self.get_jwk_set()
        key = self._mldsa_keys.get(kid)
        if key is None:
            try:
                # Refreshes the JWKS, under the same rate limit as RS256 lookups.
                self.get_signing_key(kid)
            except pyjwt.PyJWKClientError:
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
