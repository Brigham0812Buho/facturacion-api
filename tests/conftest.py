"""
Pruebas de autenticación y permisos sin SQL Server: SQLite en memoria con los
esquemas `dbo` y `seg` adjuntos (ATTACH), una sola conexión (StaticPool).
"""
import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "x" * 40
os.environ["API_KEY"] = "clave-integracion-123"
os.environ["ALMACEN_MODO"] = "off"
os.environ.setdefault("SUNAT_MODO", "simulacion")

from datetime import datetime, timedelta, timezone  # noqa: E402

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.infrastructure.db.database import Base, get_db  # noqa: E402
from app.infrastructure.db.models import Usuario, UsuarioSeg  # noqa: E402
from app.infrastructure.security.passwords import hash_password  # noqa: E402
from app.infrastructure.security.tokens import crear_token  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def session_factory():
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _adjuntar(dbapi_conn, _):
        dbapi_conn.execute("ATTACH DATABASE ':memory:' AS dbo")
        dbapi_conn.execute("ATTACH DATABASE ':memory:' AS seg")

    Base.metadata.create_all(eng)
    fabrica = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    with fabrica() as db:
        db.add_all([
            Usuario(id=1, usuario="admin", password_hash=hash_password("admin123", iteraciones=1000),
                    nombre="Administrador", rol="ADMIN", activo=True),
            Usuario(id=2, usuario="vendedor", password_hash=hash_password("vendedor123", iteraciones=1000),
                    nombre="Vendedor", rol="VENDEDOR", activo=True),
            UsuarioSeg(id=10, usuario="rosa", nombre="Rosa", activo=True, version_token=3),
            UsuarioSeg(id=11, usuario="baja", nombre="Baja", activo=False, version_token=1),
        ])
        db.commit()
    yield fabrica
    eng.dispose()


@pytest.fixture()
def db(session_factory):
    with session_factory() as s:
        yield s


@pytest.fixture()
def client(session_factory):
    def _get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def legacy(id_: int, usuario: str, rol: str) -> dict:
    return {"Authorization": f"Bearer {crear_token(id_, usuario, rol)[0]}"}


def gateway(perms=("facturacion.clientes:ver",), sis=("facturacion",), id_=10, tv=3, iss="erp-gateway") -> dict:
    ahora = datetime.now(timezone.utc)
    token = jwt.encode({"sub": str(id_), "usr": "rosa", "nom": "Rosa", "perms": list(perms), "sis": list(sis), "tv": tv,
                        "iss": iss, "iat": ahora, "exp": ahora + timedelta(minutes=5)}, "x" * 40, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}
