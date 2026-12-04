"""Agregar tabla de auditoría

Revision ID: 002_add_audit_log
Revises: 001_initial_schema
Create Date: 2026-12-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.infrastructure.db.migraciones import crear_indice, crear_tabla
from sqlalchemy.dialects import mssql

# revision identifiers, used by Alembic.
revision: str = "002_add_audit_log"
down_revision: Union[str, None] = "001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    crear_tabla(
        "audit_log",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("Tabla", sa.String(length=50), nullable=False),
        sa.Column("RegistroId", sa.Integer(), nullable=False),
        sa.Column("Accion", sa.String(length=20), nullable=False),
        sa.Column("UsuarioId", sa.Integer(), nullable=True),
        sa.Column("Fecha", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("Detalle", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )
    crear_indice("ix_audit_log_tabla", "audit_log", ["Tabla"], unique=False, schema="dbo")
    crear_indice("ix_audit_log_fecha", "audit_log", ["Fecha"], unique=False, schema="dbo")


def downgrade() -> None:
    op.drop_index("ix_audit_log_fecha", table_name="audit_log", schema="dbo")
    op.drop_index("ix_audit_log_tabla", table_name="audit_log", schema="dbo")
    op.drop_table("audit_log", schema="dbo")
