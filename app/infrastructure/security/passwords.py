"""Hash de contraseñas con PBKDF2-SHA256 (librería estándar, sin dependencias)."""
import base64
import hashlib
import hmac
import secrets

_ALGORITMO = "pbkdf2_sha256"
_ITERACIONES = 390_000


def hash_password(password: str, *, iteraciones: int = _ITERACIONES, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iteraciones)
    return "$".join([
        _ALGORITMO,
        str(iteraciones),
        base64.b64encode(salt).decode(),
        base64.b64encode(dk).decode(),
    ])


def verificar_password(password: str, guardado: str) -> bool:
    try:
        algoritmo, iteraciones, salt_b64, hash_b64 = guardado.split("$")
        if algoritmo != _ALGORITMO:
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), base64.b64decode(salt_b64), int(iteraciones)
        )
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False
