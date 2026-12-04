"""
Ayudas para las migraciones de Alembic en la base compartida.

Las tablas de facturación también las crean los scripts `db/*.sql` (y
`dbo.OutboxEvents` el gateway), así que las migraciones no deben fallar si la
tabla o el índice ya existen: crean solo lo que falta. En modo offline
(`alembic upgrade --sql`) no hay conexión para preguntar y se emite el DDL tal cual.
"""
import sqlalchemy as sa
from alembic import op


def _inspector():
    if op.get_context().as_sql:
        return None
    return sa.inspect(op.get_bind())


def existe_tabla(nombre: str, schema: str = "dbo") -> bool:
    insp = _inspector()
    return insp is not None and insp.has_table(nombre, schema=schema)


def crear_tabla(nombre: str, *columnas, schema: str = "dbo", **kw) -> bool:
    """create_table si la tabla no existe. Devuelve True si la creó."""
    if existe_tabla(nombre, schema):
        return False
    op.create_table(nombre, *columnas, schema=schema, **kw)
    return True


def crear_indice(nombre: str, tabla: str, columnas, schema: str = "dbo", **kw) -> None:
    insp = _inspector()
    if insp is not None and any(i["name"] == nombre for i in insp.get_indexes(tabla, schema=schema)):
        return
    op.create_index(nombre, tabla, columnas, schema=schema, **kw)


def incluir_en_autogenerate(objeto, nombre, tipo, reflejado, comparado_con) -> bool:
    """
    `include_object` para env.py: en la base compartida hay tablas de otros
    servicios (alm.*, com.*, lic.*, seg.*, alembic_version_*). Una tabla que existe
    en la base pero no en nuestros modelos no es nuestra: autogenerate no debe
    proponer borrarla.
    """
    return not (tipo == "table" and reflejado and comparado_con is None)
