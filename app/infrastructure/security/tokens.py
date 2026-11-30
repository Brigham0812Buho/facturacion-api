"""Tokens de sesión (JWT HS256) firmados con SECRET_KEY."""
from datetime import datetime, timedelta, timezone

import jwt

from app import config

_ALGORITMO = "HS256"
_EMISOR = "facturacion-api"


def crear_token(usuario_id: int, usuario: str, rol: str) -> tuple[str, int]:
    """Devuelve (token, segundos de validez)."""
    segundos = config.JWT_EXPIRE_MINUTES * 60
    ahora = datetime.now(timezone.utc)
    payload = {
        "sub": str(usuario_id),
        "usr": usuario,
        "rol": rol,
        "iss": _EMISOR,
        "iat": ahora,
        "exp": ahora + timedelta(seconds=segundos),
    }
    return jwt.encode(payload, config.SECRET_KEY, algorithm=_ALGORITMO), segundos


def leer_token(token: str) -> dict | None:
    """Payload del token, o None si es inválido o venció."""
    try:
        return jwt.decode(
            token, config.SECRET_KEY, algorithms=[_ALGORITMO], issuer=_EMISOR,
            options={"require": ["exp", "sub", "iss"]},
        )
    except jwt.PyJWTError:
        return None
