import base64
import inspect
import json
import pathlib
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey

from stytch.shared.jwks_client import StytchJWKClient

FIXTURES: Dict[str, Any] = json.loads(
    (pathlib.Path(__file__).parent / "data" / "mldsa44_fixtures.json").read_text()
)
PROJECT_ID: str = FIXTURES["project_id"]
JWKS: Dict[str, Any] = FIXTURES["jwks"]
TOKENS: Dict[str, Dict[str, str]] = FIXTURES["tokens"]
BASE_URL = "https://test.stytch.com/"
ISSUER = f"stytch.com/{PROJECT_ID}"

RSA_KID: str = next(k["kid"] for k in JWKS["keys"] if k["kty"] == "RSA")
MLDSA_KID: str = next(k["kid"] for k in JWKS["keys"] if k["kty"] == "AKP" and k["pub"])
RSA_PRIVATE_KEY: Any = serialization.load_pem_private_key(
    FIXTURES["private_keys"]["rsa_pkcs8_pem"].encode(), password=None
)


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


MLDSA_PRIVATE_KEY = MLDSA44PrivateKey.from_seed_bytes(
    b64url_decode(FIXTURES["private_keys"]["mldsa44_seed_b64url"])
)


def jwks_without_mldsa() -> Dict[str, Any]:
    return {"keys": [k for k in JWKS["keys"] if k["kty"] != "AKP"]}


def claims(**overrides: Any) -> Dict[str, Any]:
    now = int(time.time())
    payload: Dict[str, Any] = {
        "aud": [PROJECT_ID],
        "iss": ISSUER,
        "sub": "m2m-client-test-123",
        "scope": "read:users write:users",
        "iat": now,
        "nbf": now,
        "exp": now + 3600,
    }
    payload.update(overrides)
    return {k: v for k, v in payload.items() if v is not None}


def sign_mldsa(payload: Dict[str, Any], kid: str = MLDSA_KID) -> str:
    header = {"alg": "ML-DSA-44", "kid": kid, "typ": "JWT"}
    signing_input = (
        b64url(json.dumps(header).encode()) + "." + b64url(json.dumps(payload).encode())
    )
    return signing_input + "." + b64url(MLDSA_PRIVATE_KEY.sign(signing_input.encode()))


def sign_rs256(payload: Dict[str, Any], kid: str = RSA_KID) -> str:
    return jwt.encode(payload, RSA_PRIVATE_KEY, algorithm="RS256", headers={"kid": kid})


SIGNERS = {"RS256": sign_rs256, "ML-DSA-44": sign_mldsa}


class JWKSServer:
    """Serves a JWKS over HTTP, so tests exercise PyJWKClient's real fetch path."""

    def __init__(self, jwks: Optional[Dict[str, Any]] = None) -> None:
        self.jwks: Dict[str, Any] = JWKS if jwks is None else jwks
        self.hits = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                server.hits += 1
                body = json.dumps(server.jwks).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        self._httpd = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
        ).start()
        port = self._httpd.server_address[1]
        self.url = f"http://127.0.0.1:{port}/v1/sessions/jwks/{PROJECT_ID}"

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


def jwks_client(url: str, **kwargs: Any) -> StytchJWKClient:
    # PyJWT 2.10+ skips a refresh within cooldown_duration of the last fetch.
    if "cooldown_duration" in inspect.signature(jwt.PyJWKClient.__init__).parameters:
        kwargs.setdefault("cooldown_duration", 0)
    return StytchJWKClient(url, **kwargs)
