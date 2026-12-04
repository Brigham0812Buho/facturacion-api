"""
Las migraciones son idempotentes: en la base compartida las tablas pueden
existir ya (db/*.sql, o el gateway para dbo.OutboxEvents). Corre 001→004 sobre
SQLite con el esquema `dbo` adjunto, dos veces, y sobre tablas ya creadas.
"""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

VERSIONES = Path(__file__).resolve().parent.parent / "alembic" / "versions"
ORDEN = ["001_initial_schema", "002_add_audit_log", "003_pagos_notas", "004_outbox_eventos"]


def _modulo(nombre):
    spec = importlib.util.spec_from_file_location(f"mig_{nombre}", VERSIONES / f"{nombre}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def motor():
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _adjuntar(dbapi_conn, _):
        dbapi_conn.execute("ATTACH DATABASE ':memory:' AS dbo")

    return eng


def _correr(eng, funcion="upgrade", nombres=ORDEN):
    with eng.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            for nombre in nombres:
                getattr(_modulo(nombre), funcion)()


def _tablas(eng):
    return set(sa.inspect(eng).get_table_names(schema="dbo"))


def test_upgrade_dos_veces_no_falla(motor):
    _correr(motor)
    tablas = _tablas(motor)
    assert {"Invoices", "audit_log", "Pagos", "CreditDebitNotes", "OutboxEvents"} <= tablas
    _correr(motor)  # la segunda vez todo existe: no debe intentar crearlo
    assert _tablas(motor) == tablas


def test_upgrade_sobre_outbox_creada_por_el_gateway(motor):
    with motor.begin() as conn:
        conn.execute(sa.text('CREATE TABLE dbo."OutboxEvents" ("Id" VARCHAR(36) PRIMARY KEY, "Extra" INT)'))
        conn.execute(sa.text('CREATE INDEX dbo."IX_Outbox_Pendientes" ON "OutboxEvents" ("Id")'))
    _correr(motor)
    columnas = {c["name"] for c in sa.inspect(motor).get_columns("OutboxEvents", schema="dbo")}
    assert "Extra" in columnas  # no la recreó


def test_downgrade_004_no_borra_la_outbox_compartida(motor):
    _correr(motor)
    _correr(motor, "downgrade", ["004_outbox_eventos"])
    assert "OutboxEvents" in _tablas(motor)


def test_autogenerate_ignora_tablas_de_otros_servicios():
    from app.infrastructure.db.migraciones import incluir_en_autogenerate

    tabla = sa.Table("Productos", sa.MetaData(), schema="alm")
    assert incluir_en_autogenerate(tabla, "Productos", "table", True, None) is False
    assert incluir_en_autogenerate(tabla, "Productos", "table", False, None) is True
    assert incluir_en_autogenerate(tabla, "Productos", "table", True, tabla) is True
