"""Outbox de eventos de dominio

Revision ID: 004_outbox_eventos
Revises: 003_pagos_notas
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "004_outbox_eventos"
down_revision: Union[str, None] = "003_pagos_notas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "OutboxEvents",
        sa.Column("Id", sa.String(length=36), nullable=False),
        sa.Column("OccurredAt", sa.DateTime(), nullable=False),
        sa.Column("AggregateType", sa.String(length=40), nullable=False),
        sa.Column("AggregateId", sa.String(length=60), nullable=False),
        sa.Column("EventType", sa.String(length=80), nullable=False),
        sa.Column("Payload", sa.Text(), nullable=False),
        sa.Column("CorrelationId", sa.String(length=64), nullable=True),
        sa.Column("PublishedAt", sa.DateTime(), nullable=True),
        sa.Column("Attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("LastError", sa.String(length=1000), nullable=True),
        sa.Column("NextAttemptAt", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )
    op.create_index("IX_Outbox_Pendientes", "OutboxEvents", ["PublishedAt", "OccurredAt"], schema="dbo")
    op.create_index("IX_Outbox_Agregado", "OutboxEvents", ["AggregateType", "AggregateId"], schema="dbo")


def downgrade() -> None:
    op.drop_index("IX_Outbox_Agregado", table_name="OutboxEvents", schema="dbo")
    op.drop_index("IX_Outbox_Pendientes", table_name="OutboxEvents", schema="dbo")
    op.drop_table("OutboxEvents", schema="dbo")
