"""
Configuración centralizada, leída desde `.env` (raíz del proyecto).

No cae a SQLite en silencio si falta alguna variable: lanza un error
explícito al arrancar, listando exactamente qué variable falta.
"""

import os
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()


def _bool_env(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "si", "sí")


def _build_database_url() -> str:
    explicit = os.getenv("DATABASE_URL")
    if explicit:
        return explicit

    db_user = os.getenv("DB_USER")
    db_password = os.getenv("DB_PASSWORD")
    db_server = os.getenv("DB_SERVER")
    db_port = os.getenv("DB_PORT")
    db_name = os.getenv("DB_NAME")
    odbc_driver = os.getenv("ODBC_DRIVER")

    requeridas = {
        "DB_USER": db_user,
        "DB_PASSWORD": db_password,
        "DB_SERVER": db_server,
        "DB_NAME": db_name,
        "ODBC_DRIVER": odbc_driver,
    }
    faltantes = [nombre for nombre, valor in requeridas.items() if not valor]

    if faltantes:
        raise RuntimeError(
            "No se pudo armar la conexión a SQL Server. "
            f"Faltan estas variables de entorno: {faltantes}. "
            f"cwd actual: {os.getcwd()}. "
            "Verifica que el archivo .env exista en esa carpeta y que "
            "estés arrancando uvicorn desde ahí mismo."
        )

    trust_cert = "yes" if _bool_env(os.getenv("TRUST_SERVER_CERTIFICATE"), default=False) else "no"
    port_part = f":{db_port}" if db_port else ""

    usuario = quote_plus(db_user)
    password = quote_plus(db_password)
    driver = quote_plus(odbc_driver)

    return (
        f"mssql+pyodbc://{usuario}:{password}@{db_server}{port_part}/{db_name}"
        f"?driver={driver}&TrustServerCertificate={trust_cert}"
    )


def _require_secret_key() -> str:
    secret = (os.getenv("SECRET_KEY") or "").strip()
    if len(secret) < 32:
        raise RuntimeError(
            "Falta SECRET_KEY en el .env (mínimo 32 caracteres). Se usa para firmar "
            "los tokens de sesión y cifrar la clave SOL y el certificado. Genera una con: "
            'python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )
    return secret


def _optional_api_key() -> str | None:
    api_key = (os.getenv("API_KEY") or "").strip()
    if not api_key:
        return None
    if len(api_key) < 16:
        raise RuntimeError("API_KEY debe tener al menos 16 caracteres (o déjala vacía para desactivarla)")
    return api_key


def _parse_origins(value: str | None) -> list[str]:
    if not value:
        return []
    return [o.strip() for o in value.split(",") if o.strip()]


DATABASE_URL: str = _build_database_url()
SECRET_KEY: str = _require_secret_key()
# Opcional: acceso servidor-a-servidor (p. ej. el servicio de Almacenes) con
# el header X-API-Key. Las personas entran con usuario y contraseña (JWT).
API_KEY: str | None = _optional_api_key()
JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
# Tokens del gateway (erp-gateway): emisor esperado. Llevan los permisos del usuario.
GATEWAY_JWT_ISSUER: str = (os.getenv("GATEWAY_JWT_ISSUER") or "erp-gateway").strip()
# Aceptar también los tokens propios (POST /auth/login, emisor facturacion-api) mientras dure la migración.
TOKENS_LEGACY: bool = (os.getenv("TOKENS_LEGACY") or "true").strip().lower() in ("1", "true", "yes", "si", "sí")
# "Hoy" y "mes" de GET /reportes/ventas-resumen en hora local (Perú = -5).
ZONA_UTC_OFFSET: float = float(os.getenv("ZONA_UTC_OFFSET", "-5"))
# Orígenes permitidos para CORS, separados por coma. Vacío = ninguno
# (solo llamadas servidor-a-servidor o desde el mismo origen).
CORS_ORIGINS: list[str] = _parse_origins(os.getenv("CORS_ORIGINS"))
TAX_IGV_RATE: str = os.getenv("TAX_IGV_RATE", "0.18")

# ---------- Pagos (Izipay) ----------
# IZIPAY_MODO: sandbox (pruebas) | produccion. Con credenciales vacías se usa
# el simulador local (terminal de prueba) y nunca se llama a Izipay.
IZIPAY_MODO: str = (os.getenv("IZIPAY_MODO") or "sandbox").strip().lower()
if IZIPAY_MODO not in ("sandbox", "produccion"):
    raise RuntimeError(f"IZIPAY_MODO inválido: {IZIPAY_MODO!r} (usa sandbox o produccion)")
IZIPAY_SHOP_ID: str | None = (os.getenv("IZIPAY_SHOP_ID") or "").strip() or None
IZIPAY_API_KEY: str | None = (os.getenv("IZIPAY_API_KEY") or "").strip() or None
IZIPAY_PUBLIC_KEY: str | None = (os.getenv("IZIPAY_PUBLIC_KEY") or "").strip() or None
IZIPAY_HASH_KEY: str | None = (os.getenv("IZIPAY_HASH_KEY") or "").strip() or None
IZIPAY_URL: str = (
    os.getenv("IZIPAY_URL")
    or ("https://api.micuentaweb.pe" if IZIPAY_MODO == "produccion" else "https://sandbox-api.micuentaweb.pe")
).rstrip("/")
IZIPAY_TIMEOUT: float = float(os.getenv("IZIPAY_TIMEOUT", "15"))
# El simulador se activa solo si no hay credenciales de servidor configuradas.
IZIPAY_SIMULADO: bool = not (IZIPAY_SHOP_ID and IZIPAY_API_KEY)
# En producción nunca se cae al simulador (aprobaría tarjetas de prueba) ni se
# aceptan confirmaciones sin la clave HMAC: falta algo y el servicio no arranca.
if IZIPAY_MODO == "produccion":
    _faltan = [nombre for nombre, valor in (
        ("IZIPAY_SHOP_ID", IZIPAY_SHOP_ID),
        ("IZIPAY_API_KEY", IZIPAY_API_KEY),
        ("IZIPAY_HASH_KEY", IZIPAY_HASH_KEY),
    ) if not valor]
    if _faltan:
        raise RuntimeError(f"IZIPAY_MODO=produccion requiere {', '.join(_faltan)}")

# Servicio de Almacén (catálogo y stock). Vacío = se usa solo dbo.Products.
ALMACEN_URL: str | None = (os.getenv("ALMACEN_URL") or "").strip() or None
ALMACEN_API_KEY: str | None = (os.getenv("ALMACEN_API_KEY") or "").strip() or None
ALMACEN_TIMEOUT: float = float(os.getenv("ALMACEN_TIMEOUT", "3"))


def _modo_almacen() -> str:
    modo = (os.getenv("ALMACEN_MODO") or "").strip().lower()
    if not modo:
        modo = "mock" if (ALMACEN_URL or "").lower() == "mock" else ("http" if ALMACEN_URL else "off")
    if modo not in ("http", "mock", "off"):
        raise RuntimeError(f"ALMACEN_MODO inválido: {modo!r} (usa http, mock u off)")
    if modo == "http" and (not ALMACEN_URL or ALMACEN_URL.lower() == "mock"):
        raise RuntimeError("ALMACEN_MODO=http requiere ALMACEN_URL (p. ej. http://127.0.0.1:8001/integracion)")
    return modo


def _respaldo_almacen() -> str:
    respaldo = (os.getenv("ALMACEN_RESPALDO") or "local").strip().lower()
    if respaldo not in ("local", "mock"):
        raise RuntimeError(f"ALMACEN_RESPALDO inválido: {respaldo!r} (usa local o mock)")
    return respaldo


# http: servicio real | mock: almacén simulado en memoria (desarrollo/demos) | off: solo dbo.Products
ALMACEN_MODO: str = _modo_almacen()
# Catálogo a usar si el servicio real (modo http) no responde: local (dbo.Products) o mock.
ALMACEN_RESPALDO: str = _respaldo_almacen()
