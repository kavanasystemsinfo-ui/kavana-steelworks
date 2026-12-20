"""Qué tokens de sesión se aceptan y cuáles no (T-197).

Fija el comportamiento de verify_token para que un cambio de librería JWT no
lo altere en silencio.
"""

import base64
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import get_settings
from app.services.auth import verify_token

settings = get_settings()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _token(payload: dict, *, secreto: str | None = None, alg: str = "HS256") -> str:
    """Token firmado a mano, sin depender de ninguna librería JWT."""
    import hashlib
    import hmac

    cabecera = _b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    cuerpo = _b64(json.dumps(payload).encode())
    if alg == "none":
        return f"{cabecera}.{cuerpo}."
    clave = (secreto or settings.jwt_secret).encode()
    firma = hmac.new(clave, f"{cabecera}.{cuerpo}".encode(), hashlib.sha256).digest()
    return f"{cabecera}.{cuerpo}.{_b64(firma)}"


def _payload(horas: int = 1) -> dict:
    exp = datetime.now(UTC) + timedelta(hours=horas)
    return {"sub": "u1", "role": "operator", "exp": int(exp.timestamp())}


def test_token_bien_firmado_se_acepta():
    assert verify_token(_token(_payload()))["sub"] == "u1"


@pytest.mark.parametrize(
    "token",
    [
        _token(_payload(), secreto="otro-secreto-" * 4),
        _token(_payload(horas=-1)),
        _token(_payload(), alg="none"),
        "esto-no-es-un-token",
        "",
    ],
    ids=["otro_secreto", "caducado", "sin_firma", "basura", "vacio"],
)
def test_token_no_valido_se_rechaza(token):
    assert verify_token(token) is None
