"""Carga del certificado digital (.pfx/.p12) o generación de uno autofirmado."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID


@dataclass(frozen=True)
class Certificado:
    key_pem: bytes
    cert_pem: bytes
    sujeto: str
    vence: datetime
    autofirmado: bool


def _a_pem(key, cert: x509.Certificate) -> tuple[bytes, bytes]:
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return key_pem, cert.public_bytes(serialization.Encoding.PEM)


def cargar_pfx(data: bytes, password: str | None) -> Certificado:
    """Lanza ValueError con un mensaje legible si el archivo o la contraseña no sirven."""
    try:
        key, cert, _extra = pkcs12.load_key_and_certificates(
            data, password.encode() if password else None
        )
    except ValueError as e:
        raise ValueError("No se pudo abrir el certificado: archivo inválido o contraseña incorrecta") from e
    if key is None or cert is None:
        raise ValueError("El archivo no contiene clave privada y certificado")
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("SUNAT exige un certificado con clave RSA")
    vence = cert.not_valid_after_utc
    if vence < datetime.now(timezone.utc):
        raise ValueError(f"El certificado venció el {vence:%Y-%m-%d}")
    key_pem, cert_pem = _a_pem(key, cert)
    return Certificado(key_pem, cert_pem, cert.subject.rfc4514_string(), vence, autofirmado=False)


def generar_autofirmado(ruc: str, razon_social: str) -> Certificado:
    """Certificado de prueba: SUNAT beta lo acepta; producción NO."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "PE"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, razon_social[:64]),
        x509.NameAttribute(NameOID.COMMON_NAME, f"{ruc} PRUEBAS"),
    ])
    ahora = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nombre)
        .issuer_name(nombre)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - timedelta(minutes=5))
        .not_valid_after(ahora + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    key_pem, cert_pem = _a_pem(key, cert)
    return Certificado(key_pem, cert_pem, cert.subject.rfc4514_string(), cert.not_valid_after_utc, autofirmado=True)
