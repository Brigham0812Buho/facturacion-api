"""
Cifrado simétrico (Fernet: AES-128-CBC + HMAC) para secretos guardados en
BD: clave SOL, certificado .pfx y su contraseña. La llave se deriva de
SECRET_KEY, así que si cambias SECRET_KEY hay que volver a cargar esos datos.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app import config


def _fernet() -> Fernet:
    llave = hashlib.sha256(b"facturacion-api/secretos:" + config.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(llave))


def cifrar(dato: bytes | str | None) -> bytes | None:
    if dato is None:
        return None
    if isinstance(dato, str):
        dato = dato.encode("utf-8")
    return _fernet().encrypt(dato)


def descifrar(dato: bytes | None) -> bytes | None:
    if dato is None:
        return None
    try:
        return _fernet().decrypt(bytes(dato))
    except InvalidToken as e:
        raise RuntimeError(
            "No se pudo descifrar un secreto guardado en BD (¿cambió SECRET_KEY?). "
            "Vuelve a cargar la clave SOL y el certificado desde Configuración."
        ) from e


def descifrar_texto(dato: bytes | None) -> str | None:
    plano = descifrar(dato)
    return plano.decode("utf-8") if plano is not None else None
