"""
Modelos SQLAlchemy — MIGRADO al esquema real de SQL Server.

Antes, estas clases definían su propio esquema en español
(clientes, productos, facturas...) que SQLAlchemy creaba solo con
Base.metadata.create_all(), totalmente desconectado de las tablas
dbo.Customers / dbo.Products / dbo.Invoices / dbo.InvoiceItems /
dbo.StockMovementLog que crean 01_tables_fixed.sql y
03_alter_missing_columns.sql.

Ahora cada clase mapea EXACTAMENTE esas tablas (nombre de tabla +
columna reales, con schema="dbo"). Los atributos Python siguen en
español para no tener que tocar el resto de la app (servicios,
schemas Pydantic, entidades de dominio) — solo cambia a qué columna
física apunta cada atributo, vía Column("NombreReal", ...).

IMPORTANTE: Base.metadata.create_all() YA NO debe usarse contra este
Base (ver main.py) — el esquema lo gestionan los scripts .sql, no
SQLAlchemy.
"""
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, ForeignKey, DateTime, func,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from .database import Base


class Cliente(Base):
    __tablename__ = "Customers"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    tipo_documento = Column("DocumentType", String(10), nullable=False, default="DNI")
    numero_documento = Column("DocumentNumber", String(20), nullable=False)
    nombre = Column("FullName", String(150), nullable=False)
    email = Column("Email", String(150), nullable=True)
    direccion = Column("Address", String(300), nullable=True)
    telefono = Column("Phone", String(50), nullable=True)


class Producto(Base):
    __tablename__ = "Products"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    codigo = Column("Sku", String(50), unique=True, index=True, nullable=False)
    descripcion = Column("Name", String(150), nullable=False)
    precio = Column("UnitPrice", Float, nullable=False, default=0.0)

    stock = Column("Stock", Integer, nullable=False, default=0)
    activo = Column("IsActive", Boolean, nullable=False, default=True)

    almacen_producto_ref = Column("AlmacenProductoRef", String(100), nullable=True, index=True)

    gravado_igv = Column("IsGravadoIGV", Boolean, default=True)
    producto_igv_rate = Column("ProductIGVRate", Float, nullable=True)
    isc_rate = Column("ISC_Rate", Float, default=0.0)
    icbper_unit = Column("ICBPER_Unit", Float, default=0.0)
    # Nota: dbo.Products no tiene una bandera "icbper_gravado" independiente;
    # el equivalente es ICBPER_Unit = 0 (ver conversión en producto_repo.py).


class Factura(Base):
    __tablename__ = "Invoices"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    cliente_id = Column("CustomerId", Integer, ForeignKey("dbo.Customers.Id"), nullable=False)
    fecha = Column("CreatedAt", DateTime(timezone=True), server_default=func.now())
    moneda = Column("Currency", String(3), default="PEN")

    tipo_comprobante = Column("InvoiceType", String(20), nullable=False, default="FACTURA")
    serie = Column("Series", String(10), nullable=True)
    numero_completo = Column("InvoiceNumber", String(20), nullable=True, unique=True)
    estado = Column("Status", String(20), nullable=False, default="ISSUED")

    subtotal = Column("Subtotal", Float, default=0.0)
    igv = Column("IGV", Float, default=0.0)
    isc = Column("ISC", Float, default=0.0)
    icbper = Column("ICBPER", Float, default=0.0)
    total = Column("Total", Float, default=0.0)

    cliente = relationship("Cliente")
    items = relationship("FacturaItem", cascade="all, delete-orphan")


class FacturaItem(Base):
    __tablename__ = "InvoiceItems"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), nullable=False, index=True)
    producto_id = Column("ProductId", Integer, ForeignKey("dbo.Products.Id"), nullable=False, index=True)
    cantidad = Column("Quantity", Integer, nullable=False, default=1)
    precio_unitario = Column("UnitPrice", Float, nullable=False, default=0.0)
    importe = Column("LineImporte", Float, nullable=False, default=0.0)
    igv = Column("LineIGV", Float, default=0.0)
    isc = Column("LineISC", Float, default=0.0)
    icbper = Column("LineICBPER", Float, default=0.0)

    producto = relationship("Producto")


class StockMovement(Base):
    __tablename__ = "StockMovementLog"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    producto_id = Column("ProductId", Integer, ForeignKey("dbo.Products.Id"), nullable=False, index=True)
    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), nullable=True, index=True)
    cantidad_cambio = Column("QuantityChange", Integer, nullable=False)
    motivo = Column("Reason", String(50), nullable=False, default="SALE_SIMULATED")
    creado_en = Column("CreatedAt", DateTime(timezone=True), server_default=func.now())
