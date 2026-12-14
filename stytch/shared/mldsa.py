from __future__ import annotations

import base64
import binascii
from typing import Any, Dict, Optional, cast

import jwt as pyjwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey
from jwt.algorithms import Algorithm

ALGORITHM = "ML-DSA-44"
PUBLIC_KEY_SIZE = 1312


class MLDSAUnsupportedError(pyjwt.PyJWKClientError):
    """The installed cryptography build cannot verify ML-DSA-44 signatures.

    The cryptography>=48 wheels on PyPI support ML-DSA-44. A build from source
    against an older system OpenSSL may not.
    """


class _MLDSA44Algorithm(Algorithm):
    def prepare_key(self, key: Any) -> MLDSA44PublicKey:
        if not isinstance(key, MLDSA44PublicKey):
            raise pyjwt.InvalidKeyError(f"{ALGORITHM} requires an MLDSA44PublicKey")
        return key

    def verify(self, msg: bytes, key: Any, sig: bytes) -> bool:
        try:
            key.verify(sig, msg)
        except InvalidSignature:
            return False
        return True

    def sign(self, msg: bytes, key: Any) -> bytes:
        raise NotImplementedError

    @staticmethod
    def to_jwk(key_obj: Any, as_dict: bool = False) -> Any:
        raise NotImplementedError

    @staticmethod
    def from_jwk(jwk: Any) -> Any:
        raise NotImplementedError


# A private PyJWS, not a private PyJWT: PyJWT 2.9.0's PyJWT.decode_complete
# always uses the module-level PyJWS, which must never accept ML-DSA-44.
_jws = pyjwt.PyJWS(algorithms=[])
_jws.register_algorithm(ALGORITHM, _MLDSA44Algorithm())


def verify_signature(token: str, key: MLDSA44PublicKey) -> None:
    _jws.decode_complete(token, cast(Any, key), algorithms=[ALGORITHM])


def public_key_from_jwk(jwk: Dict[str, Any]) -> Optional[MLDSA44PublicKey]:
    """Raises cryptography's UnsupportedAlgorithm if the backend has no ML-DSA-44."""
    if jwk.get("kty") != "AKP" or jwk.get("alg") != ALGORITHM:
        return None
    pub = jwk.get("pub")
    if not isinstance(pub, str) or not pub:
        return None
    try:
        raw = base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4))
    except (binascii.Error, ValueError):
        return None
    if len(raw) != PUBLIC_KEY_SIZE:
        return None
    try:
        return MLDSA44PublicKey.from_public_bytes(raw)
    except ValueError:
        return None
