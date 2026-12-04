"""Configuración de Alembic para facturacion-api.

Lee DATABASE_URL desde app/config.py (que a su vez lee de .env).
"""
import sys
import os
from logging.config import fileConfig

from sqlalchemy import create_engine, pool
from alembic import context

# Agregar el directorio raíz al path para importar app
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import DATABASE_URL  # noqa: E402
from app.infrastructure.db.models import Base  # noqa: E402
from app.infrastructure.db.migraciones import incluir_en_autogenerate  # noqa: E402

# Interpretar el archivo de configuración de Alembic para logging
config = context.config

# Nota: no usamos fileConfig para evitar problemas con el formato del INI
# El logging se configura desde la aplicación principal (main.py)

if config.config_file_name is not None:
    try:
        fileConfig(config.config_file_name, disable_existing_loggers=False)
    except Exception:
        pass  # Si no hay configuración de logging, continuamos sin ella

# Sobrescribir la URL de la base de datos desde config.py (que lee .env)
# Escapar % para ConfigParser de Alembic
db_url = DATABASE_URL.replace("%", "%%")
config.set_main_option("sqlalchemy.url", db_url)

# Metadatos de los modelos SQLAlchemy (para autogenerar migraciones)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Ejecutar migraciones en modo 'offline' (sin conexión a DB)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=incluir_en_autogenerate,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Ejecutar migraciones en modo 'online' (con conexión a DB)."""
    url = config.get_main_option("sqlalchemy.url").replace("%%", "%")
    connectable = create_engine(url, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=incluir_en_autogenerate,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
