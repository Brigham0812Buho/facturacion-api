"""Pagos y notas de crédito/débito

Revision ID: 003_pagos_notas
Revises: 002_add_audit_log
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.infrastructure.db.migraciones import crear_indice, crear_tabla

revision: str = "003_pagos_notas"
down_revision: Union[str, None] = "002_add_audit_log"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    crear_tabla(
        "Pagos",
        sa.Column("Id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("InvoiceId", sa.Integer(), nullable=False),
        sa.Column("Provider", sa.String(length=20), nullable=False, server_default="IZIPAY"),
        sa.Column("Mode", sa.String(length=20), nullable=False, server_default="sandbox"),
        sa.Column("Method", sa.String(length=20), nullable=False, server_default="TARJETA"),
        sa.Column("Status", sa.String(length=20), nullable=False, server_default="PENDIENTE"),
        sa.Column("Amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("Currency", sa.String(length=3), nullable=False, server_default="PEN"),
        sa.Column("Reference", sa.String(length=64), nullable=True),
        sa.Column("ExternalId", sa.String(length=100), nullable=True),
        sa.Column("AuthorizationCode", sa.String(length=50), nullable=True),
        sa.Column("CardBrand", sa.String(length=30), nullable=True),
        sa.Column("CardLast4", sa.String(length=4), nullable=True),
        sa.Column("Installments", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("ErrorCode", sa.String(length=50), nullable=True),
        sa.Column("ErrorMessage", sa.String(length=300), nullable=True),
        sa.Column("Payload", sa.Text(), nullable=True),
        sa.Column("CreatedAt", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("UpdatedAt", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["InvoiceId"], ["dbo.Invoices.Id"], ),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )
    crear_indice("IX_Pagos_InvoiceId", "Pagos", ["InvoiceId"], schema="dbo")
    crear_indice("IX_Pagos_Reference", "Pagos", ["Reference"], schema="dbo")
    crear_indice("IX_Pagos_ExternalId", "Pagos", ["ExternalId"], schema="dbo")

    crear_tabla(
        "CreditDebitNotes",
        sa.Column("Id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("InvoiceId", sa.Integer(), nullable=False),
        sa.Column("Type", sa.String(length=10), nullable=False),
        sa.Column("Series", sa.String(length=10), nullable=False),
        sa.Column("Number", sa.String(length=20), nullable=False),
        sa.Column("IssueDate", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("Currency", sa.String(length=3), nullable=False, server_default="PEN"),
        sa.Column("ReasonCode", sa.String(length=4), nullable=False),
        sa.Column("ReasonDescription", sa.String(length=300), nullable=False),
        sa.Column("Subtotal", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("IGV", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("ISC", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("ICBPER", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("Total", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("Status", sa.String(length=20), nullable=False, server_default="EMITIDA"),
        sa.Column("CreatedBy", sa.String(length=50), nullable=True),
        sa.ForeignKeyConstraint(["InvoiceId"], ["dbo.Invoices.Id"], ),
        sa.PrimaryKeyConstraint("Id"),
        sa.UniqueConstraint("Type", "Series", "Number", name="UQ_CreditDebitNotes_Numero"),
        schema="dbo",
    )
    crear_indice("IX_CreditDebitNotes_InvoiceId", "CreditDebitNotes", ["InvoiceId"], schema="dbo")

    crear_tabla(
        "CreditDebitNoteItems",
        sa.Column("Id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("NoteId", sa.Integer(), nullable=False),
        sa.Column("ProductId", sa.Integer(), nullable=True),
        sa.Column("Sku", sa.String(length=50), nullable=True),
        sa.Column("Description", sa.String(length=150), nullable=False),
        sa.Column("Quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("UnitValue", sa.Numeric(12, 4), nullable=False, server_default="0"),
        sa.Column("LineValue", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("LineIGV", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("LineISC", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("LineICBPER", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("IsGravadoIGV", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("IGVRate", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("ISCRate", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("ICBPERUnit", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["NoteId"], ["dbo.CreditDebitNotes.Id"], ),
        sa.ForeignKeyConstraint(["ProductId"], ["dbo.Products.Id"], ),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )
    crear_indice("IX_CreditDebitNoteItems_NoteId", "CreditDebitNoteItems", ["NoteId"], schema="dbo")

    crear_tabla(
        "CreditDebitNoteSunat",
        sa.Column("NoteId", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("Environment", sa.String(length=20), nullable=True),
        sa.Column("Status", sa.String(length=20), nullable=False, server_default="PENDIENTE"),
        sa.Column("FileName", sa.String(length=100), nullable=True),
        sa.Column("HashCode", sa.String(length=100), nullable=True),
        sa.Column("ResponseCode", sa.String(length=10), nullable=True),
        sa.Column("ResponseDescription", sa.String(length=1000), nullable=True),
        sa.Column("Observations", sa.Text(), nullable=True),
        sa.Column("SignedXml", sa.LargeBinary(), nullable=True),
        sa.Column("CdrZip", sa.LargeBinary(), nullable=True),
        sa.Column("Attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("LastAttemptAt", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["NoteId"], ["dbo.CreditDebitNotes.Id"], ),
        sa.PrimaryKeyConstraint("NoteId"),
        schema="dbo",
    )


def downgrade() -> None:
    op.drop_table("CreditDebitNoteSunat", schema="dbo")
    op.drop_index("IX_CreditDebitNoteItems_NoteId", table_name="CreditDebitNoteItems", schema="dbo")
    op.drop_table("CreditDebitNoteItems", schema="dbo")
    op.drop_index("IX_CreditDebitNotes_InvoiceId", table_name="CreditDebitNotes", schema="dbo")
    op.drop_table("CreditDebitNotes", schema="dbo")
    op.drop_index("IX_Pagos_ExternalId", table_name="Pagos", schema="dbo")
    op.drop_index("IX_Pagos_Reference", table_name="Pagos", schema="dbo")
    op.drop_index("IX_Pagos_InvoiceId", table_name="Pagos", schema="dbo")
    op.drop_table("Pagos", schema="dbo")
