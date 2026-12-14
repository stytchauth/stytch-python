from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple

import jwt as pyjwt
import pydantic

from stytch.shared import mldsa
from stytch.shared.jwks_client import StytchJWKClient


class GenericClaims(pydantic.BaseModel):
    reserved_claims: Dict[str, Any]
    untyped_claims: Dict[str, Any]


def authenticate_jwt_local(
    *,
    jwks_client: pyjwt.PyJWKClient,
    project_id: str,
    jwt: str,
    base_url: str,
    max_token_age_seconds: Optional[int] = None,
    leeway: int = 0,
) -> Optional[GenericClaims]:
    """Parse a JWT and verify the signature locally
    (without calling /authenticate in the API).

    If max_token_age_seconds is set, this will return an error if the JWT was issued
    (based on the "iat" claim) more than maxTokenAge seconds ago.

    If max_token_age_seconds is explicitly set to zero, all tokens will be
    considered too old, even if they are otherwise valid.

    The value for leeway is the maximum allowable difference in seconds when
    comparing timestamps. It defaults to zero.
    """
    key, algorithm = _signing_key(jwks_client, jwt)
    return _authenticate_jwt_local(
        key=key,
        algorithm=algorithm,
        project_id=project_id,
        jwt=jwt,
        base_url=base_url,
        max_token_age_seconds=max_token_age_seconds,
        leeway=leeway,
    )


async def authenticate_jwt_local_async(
    *,
    jwks_client: pyjwt.PyJWKClient,
    project_id: str,
    jwt: str,
    base_url: str,
    max_token_age_seconds: Optional[int] = None,
    leeway: int = 0,
) -> Optional[GenericClaims]:
    key, algorithm = await asyncio.to_thread(_signing_key, jwks_client, jwt)
    return _authenticate_jwt_local(
        key=key,
        algorithm=algorithm,
        project_id=project_id,
        jwt=jwt,
        base_url=base_url,
        max_token_age_seconds=max_token_age_seconds,
        leeway=leeway,
    )


def _signing_key(jwks_client: pyjwt.PyJWKClient, jwt: str) -> Tuple[Any, str]:
    header = pyjwt.get_unverified_header(jwt)
    if header.get("alg") != mldsa.ALGORITHM:
        return jwks_client.get_signing_key_from_jwt(jwt).key, "RS256"
    if not isinstance(jwks_client, StytchJWKClient):
        raise pyjwt.PyJWKClientError(
            "ML-DSA-44 tokens need a StytchJWKClient to look up their signing key"
        )
    return jwks_client.get_mldsa_key(header.get("kid")), mldsa.ALGORITHM


def _authenticate_jwt_local(
    *,
    key: Any,
    algorithm: str,
    project_id: str,
    jwt: str,
    base_url: str,
    max_token_age_seconds: Optional[int] = None,
    leeway: int = 0,
) -> Optional[GenericClaims]:
    jwt_audience = project_id
    default_issuer = f"stytch.com/{project_id}"
    allowed_issuers: List[str] = [
        default_issuer,
        base_url.rstrip(
            "/"
        ),  # Remove trailing slash, our issuers will never have a trailing slash
    ]

    now = time.time()

    pyjwt_verifies_signature = algorithm != mldsa.ALGORITHM

    try:
        if not pyjwt_verifies_signature:
            # PyJWT cannot verify ML-DSA-44, so the signature is checked here and
            # PyJWT checks only the claims.
            mldsa.verify_signature(jwt, key)

        # NOTE: The max_token_age_seconds value is applied after decoding.
        payload = pyjwt.decode(
            jwt,
            key if pyjwt_verifies_signature else "",
            algorithms=[algorithm] if pyjwt_verifies_signature else None,
            options={
                "require": ["aud", "iss", "exp", "iat", "nbf"],
                "verify_signature": pyjwt_verifies_signature,
                "verify_aud": True,
                "verify_iss": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_nbf": True,
            },
            audience=jwt_audience,
            issuer=allowed_issuers,
            leeway=leeway,
        )
    except Exception:
        # In the event of a failure to decode, such as an expired token, we should return None
        return None

    if max_token_age_seconds is not None:
        iat = payload["iat"]
        if now - iat >= max_token_age_seconds:
            # JWT was issued too long ago, don't verify
            return None

    # Parse custom claims by taking everything other than the reserved claims
    reserved_claim_keys = [
        "aud",
        "exp",
        "iat",
        "iss",
        "jti",
        "nbf",
        "sub",
    ]
    untyped_claims = {k: v for k, v in payload.items() if k not in reserved_claim_keys}
    reserved_claims = {k: v for k, v in payload.items() if k in reserved_claim_keys}

    return GenericClaims(reserved_claims=reserved_claims, untyped_claims=untyped_claims)
