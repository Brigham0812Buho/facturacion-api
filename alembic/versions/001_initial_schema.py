"""Esquema inicial de facturación

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.infrastructure.db.migraciones import crear_indice, crear_tabla
from sqlalchemy.dialects import mssql

# revision identifiers, used by Alembic.
revision: str = "001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ### comandos generados por Alembic - ajustar según sea necesario ###
    crear_tabla(
        "Customers",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("DocumentType", sa.String(length=10), nullable=False, server_default="DNI"),
        sa.Column("DocumentNumber", sa.String(length=20), nullable=False),
        sa.Column("FullName", sa.String(length=150), nullable=False),
        sa.Column("Email", sa.String(length=150), nullable=True),
        sa.Column("Address", sa.String(length=300), nullable=True),
        sa.Column("Phone", sa.String(length=50), nullable=True),
        sa.PrimaryKeyConstraint("Id"),
        sa.UniqueConstraint("DocumentNumber", name="uq_customers_document"),
        schema="dbo",
    )

    crear_tabla(
        "Products",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("Sku", sa.String(length=50), nullable=False),
        sa.Column("Name", sa.String(length=150), nullable=False),
        sa.Column("UnitPrice", sa.Numeric(precision=10, scale=2), nullable=False, server_default="0"),
        sa.Column("Stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("IsActive", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("AlmacenProductoRef", sa.String(length=100), nullable=True),
        sa.Column("IsGravadoIGV", sa.Boolean(), nullable=True, server_default="1"),
        sa.Column("ProductIGVRate", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("ISC_Rate", sa.Numeric(precision=5, scale=2), nullable=False, server_default="0"),
        sa.Column("ICBPER_Unit", sa.Numeric(precision=10, scale=2), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("Id"),
        sa.UniqueConstraint("Sku", name="uq_products_sku"),
        schema="dbo",
    )
    crear_indice("ix_products_sku", "Products", ["Sku"], unique=False, schema="dbo")

    crear_tabla(
        "Invoices",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("CustomerId", sa.Integer(), nullable=False),
        sa.Column("CreatedAt", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("Currency", sa.String(length=3), nullable=False, server_default="PEN"),
        sa.Column("InvoiceType", sa.String(length=20), nullable=False, server_default="FACTURA"),
        sa.Column("Series", sa.String(length=10), nullable=True),
        sa.Column("InvoiceNumber", sa.String(length=20), nullable=True),
        sa.Column("Status", sa.String(length=20), nullable=False, server_default="ISSUED"),
        sa.Column("Subtotal", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("IGV", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("ISC", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("ICBPER", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("Total", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["CustomerId"], ["dbo.Customers.Id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("Id"),
        sa.UniqueConstraint("InvoiceNumber", name="uq_invoices_number"),
        schema="dbo",
    )
    crear_indice("ix_invoices_customer", "Invoices", ["CustomerId"], unique=False, schema="dbo")
    crear_indice("ix_invoices_id", "Invoices", ["Id"], unique=False, schema="dbo")

    crear_tabla(
        "InvoiceItems",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("InvoiceId", sa.Integer(), nullable=False),
        sa.Column("ProductId", sa.Integer(), nullable=False),
        sa.Column("Quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("UnitPrice", sa.Numeric(precision=10, scale=2), nullable=False, server_default="0"),
        sa.Column("LineImporte", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("LineIGV", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("LineISC", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.Column("LineICBPER", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["InvoiceId"], ["dbo.Invoices.Id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ProductId"], ["dbo.Products.Id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )
    crear_indice("ix_invoiceitems_invoice", "InvoiceItems", ["InvoiceId"], unique=False, schema="dbo")
    crear_indice("ix_invoiceitems_product", "InvoiceItems", ["ProductId"], unique=False, schema="dbo")
    crear_indice("ix_invoiceitems_id", "InvoiceItems", ["Id"], unique=False, schema="dbo")

    crear_tabla(
        "StockMovementLog",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("ProductId", sa.Integer(), nullable=False),
        sa.Column("InvoiceId", sa.Integer(), nullable=True),
        sa.Column("QuantityChange", sa.Integer(), nullable=False),
        sa.Column("Reason", sa.String(length=50), nullable=False, server_default="SALE_SIMULATED"),
        sa.Column("CreatedAt", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["ProductId"], ["dbo.Products.Id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["InvoiceId"], ["dbo.Invoices.Id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )
    crear_indice("ix_stockmovement_product", "StockMovementLog", ["ProductId"], unique=False, schema="dbo")
    crear_indice("ix_stockmovement_invoice", "StockMovementLog", ["InvoiceId"], unique=False, schema="dbo")
    crear_indice("ix_stockmovement_id", "StockMovementLog", ["Id"], unique=False, schema="dbo")

    crear_tabla(
        "Users",
        sa.Column("Id", sa.Integer(), nullable=False),
        sa.Column("Username", sa.String(length=50), nullable=False),
        sa.Column("PasswordHash", sa.String(length=200), nullable=False),
        sa.Column("FullName", sa.String(length=150), nullable=False),
        sa.Column("Role", sa.String(length=20), nullable=False),
        sa.Column("IsActive", sa.Boolean(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("Id"),
        sa.UniqueConstraint("Username", name="uq_users_username"),
        schema="dbo",
    )

    crear_tabla(
        "SunatConfig",
        sa.Column("Id", sa.Integer(), nullable=False, autoincrement=False),
        sa.Column("Mode", sa.String(length=20), nullable=False, server_default="simulacion"),
        sa.Column("Ruc", sa.String(length=11), nullable=True),
        sa.Column("BusinessName", sa.String(length=200), nullable=True),
        sa.Column("TradeName", sa.String(length=200), nullable=True),
        sa.Column("Address", sa.String(length=300), nullable=True),
        sa.Column("Ubigeo", sa.String(length=6), nullable=True),
        sa.Column("EstablishmentCode", sa.String(length=4), nullable=True),
        sa.Column("SolUser", sa.String(length=50), nullable=True),
        sa.Column("SolPasswordEnc", sa.LargeBinary(), nullable=True),
        sa.Column("CertificateEnc", sa.LargeBinary(), nullable=True),
        sa.Column("CertificatePasswordEnc", sa.LargeBinary(), nullable=True),
        sa.Column("UpdatedAt", sa.DateTime(), nullable=True),
        sa.Column("UpdatedBy", sa.String(length=50), nullable=True),
        sa.PrimaryKeyConstraint("Id"),
        schema="dbo",
    )

    crear_tabla(
        "InvoiceSunat",
        sa.Column("InvoiceId", sa.Integer(), nullable=False, autoincrement=False),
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
        sa.ForeignKeyConstraint(["InvoiceId"], ["dbo.Invoices.Id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("InvoiceId"),
        schema="dbo",
    )

    crear_tabla(
        "InvoiceAlmacen",
        sa.Column("InvoiceId", sa.Integer(), nullable=False, autoincrement=False),
        sa.Column("Status", sa.String(length=20), nullable=False),
        sa.Column("Message", sa.String(length=500), nullable=True),
        sa.Column("Attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("LastAttemptAt", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["InvoiceId"], ["dbo.Invoices.Id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("InvoiceId"),
        schema="dbo",
    )
    # ### fin comandos de Alembic ###


def downgrade() -> None:
    # ### comandos generados por Alembic - ajustar según sea necesario ###
    op.drop_table("InvoiceAlmacen", schema="dbo")
    op.drop_table("InvoiceSunat", schema="dbo")
    op.drop_table("SunatConfig", schema="dbo")
    op.drop_table("Users", schema="dbo")
    op.drop_index("ix_stockmovement_id", table_name="StockMovementLog", schema="dbo")
    op.drop_index("ix_stockmovement_invoice", table_name="StockMovementLog", schema="dbo")
    op.drop_index("ix_stockmovement_product", table_name="StockMovementLog", schema="dbo")
    op.drop_table("StockMovementLog", schema="dbo")
    op.drop_index("ix_invoiceitems_id", table_name="InvoiceItems", schema="dbo")
    op.drop_index("ix_invoiceitems_product", table_name="InvoiceItems", schema="dbo")
    op.drop_index("ix_invoiceitems_invoice", table_name="InvoiceItems", schema="dbo")
    op.drop_table("InvoiceItems", schema="dbo")
    op.drop_index("ix_invoices_id", table_name="Invoices", schema="dbo")
    op.drop_index("ix_invoices_customer", table_name="Invoices", schema="dbo")
    op.drop_table("Invoices", schema="dbo")
    op.drop_index("ix_products_sku", table_name="Products", schema="dbo")
    op.drop_table("Products", schema="dbo")
    op.drop_table("Customers", schema="dbo")
    # ### fin comandos de Alembic ###
