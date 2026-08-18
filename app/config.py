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


DATABASE_URL: str = _build_database_url()
TAX_IGV_RATE: str = os.getenv("TAX_IGV_RATE", "0.18")
