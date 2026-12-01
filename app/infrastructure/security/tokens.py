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
    """Payload del token, o None si es inválido, venció o el emisor no se acepta.

    Emisores aceptados: el del gateway (GATEWAY_JWT_ISSUER) y, mientras dure la
    migración (TOKENS_LEGACY), el propio `facturacion-api`."""
    emisores = {config.GATEWAY_JWT_ISSUER} | ({_EMISOR} if config.TOKENS_LEGACY else set())
    try:
        payload = jwt.decode(
            token, config.SECRET_KEY, algorithms=[_ALGORITMO],
            options={"require": ["exp", "sub", "iss"], "verify_iss": False},
        )
    except jwt.PyJWTError:
        return None
    return payload if payload.get("iss") in emisores else None


def es_del_gateway(payload: dict) -> bool:
    return payload.get("iss") == config.GATEWAY_JWT_ISSUER
