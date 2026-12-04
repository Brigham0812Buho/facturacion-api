"""
Modelos SQLAlchemy — MIGRADO al esquema real de SQL Server.

Antes, estas clases definían su propio esquema en español
(clientes, productos, facturas...) que SQLAlchemy creaba solo con
Base.metadata.create_all(), totalmente desconectado de las tablas
dbo.Customers / dbo.Products / dbo.Invoices / dbo.InvoiceItems /
dbo.StockMovementLog que crean 01_tables.sql y
04_alter_missing_columns.sql.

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
    Column, Integer, String, Numeric, Boolean, ForeignKey, DateTime, func,
    LargeBinary, Text, UniqueConstraint,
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
    precio = Column("UnitPrice", Numeric(10, 2), nullable=False, default=0)

    stock = Column("Stock", Integer, nullable=False, default=0)
    activo = Column("IsActive", Boolean, nullable=False, default=True)

    almacen_producto_ref = Column("AlmacenProductoRef", String(100), nullable=True, index=True)

    gravado_igv = Column("IsGravadoIGV", Boolean, default=True)
    producto_igv_rate = Column("ProductIGVRate", Numeric(5, 4), nullable=True)
    isc_rate = Column("ISC_Rate", Numeric(5, 2), default=0)
    icbper_unit = Column("ICBPER_Unit", Numeric(10, 2), default=0)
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

    subtotal = Column("Subtotal", Numeric(12, 2), default=0)
    igv = Column("IGV", Numeric(12, 2), default=0)
    isc = Column("ISC", Numeric(12, 2), default=0)
    icbper = Column("ICBPER", Numeric(12, 2), default=0)
    total = Column("Total", Numeric(12, 2), default=0)

    cliente = relationship("Cliente")
    items = relationship("FacturaItem", cascade="all, delete-orphan")


class FacturaItem(Base):
    __tablename__ = "InvoiceItems"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), nullable=False, index=True)
    producto_id = Column("ProductId", Integer, ForeignKey("dbo.Products.Id"), nullable=False, index=True)
    cantidad = Column("Quantity", Integer, nullable=False, default=1)
    precio_unitario = Column("UnitPrice", Numeric(10, 2), nullable=False, default=0)
    importe = Column("LineImporte", Numeric(12, 2), nullable=False, default=0)
    igv = Column("LineIGV", Numeric(12, 2), default=0)
    isc = Column("LineISC", Numeric(12, 2), default=0)
    icbper = Column("LineICBPER", Numeric(12, 2), default=0)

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


class Usuario(Base):
    __tablename__ = "Users"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True)
    usuario = Column("Username", String(50), nullable=False, unique=True)
    password_hash = Column("PasswordHash", String(200), nullable=False)
    nombre = Column("FullName", String(150), nullable=False)
    rol = Column("Role", String(20), nullable=False)
    activo = Column("IsActive", Boolean, nullable=False, default=True)


class UsuarioSeg(Base):
    """seg.Usuarios del gateway (erp-gateway): solo para validar sus tokens (activo y versión)."""
    __tablename__ = "Usuarios"
    __table_args__ = {"schema": "seg"}

    id = Column("Id", Integer, primary_key=True)
    usuario = Column("Usuario", String(50), nullable=False)
    nombre = Column("Nombre", String(150), nullable=False)
    activo = Column("Activo", Boolean, nullable=False, default=True)
    version_token = Column("VersionToken", Integer, nullable=False, default=1)


class SunatConfig(Base):
    """Fila única (Id = 1) con la configuración SUNAT editada desde la app."""

    __tablename__ = "SunatConfig"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, autoincrement=False)
    modo = Column("Mode", String(20), nullable=False, default="simulacion")
    ruc = Column("Ruc", String(11), nullable=True)
    razon_social = Column("BusinessName", String(200), nullable=True)
    nombre_comercial = Column("TradeName", String(200), nullable=True)
    direccion = Column("Address", String(300), nullable=True)
    ubigeo = Column("Ubigeo", String(6), nullable=True)
    cod_establecimiento = Column("EstablishmentCode", String(4), nullable=True)
    usuario_sol = Column("SolUser", String(50), nullable=True)
    # Secretos cifrados con Fernet (ver app/infrastructure/security/cifrado.py)
    clave_sol_enc = Column("SolPasswordEnc", LargeBinary, nullable=True)
    certificado_enc = Column("CertificateEnc", LargeBinary, nullable=True)
    certificado_password_enc = Column("CertificatePasswordEnc", LargeBinary, nullable=True)
    actualizado_en = Column("UpdatedAt", DateTime, nullable=True)
    actualizado_por = Column("UpdatedBy", String(50), nullable=True)


class FacturaSunat(Base):
    """Estado del comprobante ante SUNAT (una fila por factura)."""

    __tablename__ = "InvoiceSunat"
    __table_args__ = {"schema": "dbo"}

    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), primary_key=True, autoincrement=False)
    entorno = Column("Environment", String(20), nullable=True)
    estado = Column("Status", String(20), nullable=False, default="PENDIENTE")
    nombre_archivo = Column("FileName", String(100), nullable=True)
    hash = Column("HashCode", String(100), nullable=True)
    codigo_respuesta = Column("ResponseCode", String(10), nullable=True)
    descripcion = Column("ResponseDescription", String(1000), nullable=True)
    observaciones = Column("Observations", Text, nullable=True)  # una por línea
    xml_firmado = Column("SignedXml", LargeBinary, nullable=True)
    cdr_zip = Column("CdrZip", LargeBinary, nullable=True)
    intentos = Column("Attempts", Integer, nullable=False, default=0)
    ultimo_envio = Column("LastAttemptAt", DateTime, nullable=True)


class FacturaAlmacen(Base):
    """Estado del registro de la venta en el servicio de Almacén (una fila por factura)."""

    __tablename__ = "InvoiceAlmacen"
    __table_args__ = {"schema": "dbo"}

    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), primary_key=True, autoincrement=False)
    estado = Column("Status", String(20), nullable=False)
    mensaje = Column("Message", String(500), nullable=True)
    intentos = Column("Attempts", Integer, nullable=False, default=0)
    ultimo_intento = Column("LastAttemptAt", DateTime, nullable=True)


class Pago(Base):
    """Cobro (total o parcial) de una factura, con Izipay o en modo prueba."""

    __tablename__ = "Pagos"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), nullable=False, index=True)
    proveedor = Column("Provider", String(20), nullable=False, default="IZIPAY")
    modo = Column("Mode", String(20), nullable=False, default="sandbox")
    metodo = Column("Method", String(20), nullable=False, default="TARJETA")
    estado = Column("Status", String(20), nullable=False, default="PENDIENTE")
    monto = Column("Amount", Numeric(12, 2), nullable=False)
    moneda = Column("Currency", String(3), nullable=False, default="PEN")
    referencia = Column("Reference", String(64), nullable=True, index=True)
    external_id = Column("ExternalId", String(100), nullable=True, index=True)
    autorizacion = Column("AuthorizationCode", String(50), nullable=True)
    marca = Column("CardBrand", String(30), nullable=True)
    ultimos4 = Column("CardLast4", String(4), nullable=True)
    cuotas = Column("Installments", Integer, nullable=False, default=1)
    error_codigo = Column("ErrorCode", String(50), nullable=True)
    error_mensaje = Column("ErrorMessage", String(300), nullable=True)
    payload = Column("Payload", Text, nullable=True)  # JSON crudo de la pasarela
    creado_en = Column("CreatedAt", DateTime(timezone=True), server_default=func.now())
    actualizado_en = Column("UpdatedAt", DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class NotaCreditoDebito(Base):
    """Nota de crédito (07) o débito (08) asociada a una factura o boleta."""

    __tablename__ = "CreditDebitNotes"
    __table_args__ = (
        UniqueConstraint("Type", "Series", "Number", name="UQ_CreditDebitNotes_Numero"),
        {"schema": "dbo"},
    )

    id = Column("Id", Integer, primary_key=True, index=True)
    factura_id = Column("InvoiceId", Integer, ForeignKey("dbo.Invoices.Id"), nullable=False, index=True)
    tipo = Column("Type", String(10), nullable=False)  # CREDITO | DEBITO
    serie = Column("Series", String(10), nullable=False)
    numero = Column("Number", String(20), nullable=False)
    fecha = Column("IssueDate", DateTime(timezone=True), server_default=func.now())
    moneda = Column("Currency", String(3), nullable=False, default="PEN")
    motivo_codigo = Column("ReasonCode", String(4), nullable=False)
    motivo_descripcion = Column("ReasonDescription", String(300), nullable=False)
    subtotal = Column("Subtotal", Numeric(12, 2), nullable=False, default=0)
    igv = Column("IGV", Numeric(12, 2), nullable=False, default=0)
    isc = Column("ISC", Numeric(12, 2), nullable=False, default=0)
    icbper = Column("ICBPER", Numeric(12, 2), nullable=False, default=0)
    total = Column("Total", Numeric(12, 2), nullable=False, default=0)
    estado = Column("Status", String(20), nullable=False, default="EMITIDA")
    creado_por = Column("CreatedBy", String(50), nullable=True)

    items = relationship("NotaCreditoDebitoItem", cascade="all, delete-orphan")
    factura = relationship("Factura")


class NotaCreditoDebitoItem(Base):
    __tablename__ = "CreditDebitNoteItems"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    nota_id = Column("NoteId", Integer, ForeignKey("dbo.CreditDebitNotes.Id"), nullable=False, index=True)
    producto_id = Column("ProductId", Integer, ForeignKey("dbo.Products.Id"), nullable=True)
    codigo = Column("Sku", String(50), nullable=True)
    descripcion = Column("Description", String(150), nullable=False)
    cantidad = Column("Quantity", Integer, nullable=False, default=1)
    valor_unitario = Column("UnitValue", Numeric(12, 4), nullable=False, default=0)
    valor_venta = Column("LineValue", Numeric(12, 2), nullable=False, default=0)
    igv = Column("LineIGV", Numeric(12, 2), nullable=False, default=0)
    isc = Column("LineISC", Numeric(12, 2), nullable=False, default=0)
    icbper = Column("LineICBPER", Numeric(12, 2), nullable=False, default=0)
    gravado_igv = Column("IsGravadoIGV", Boolean, nullable=False, default=True)
    tasa_igv = Column("IGVRate", Numeric(5, 4), nullable=False, default=0)
    tasa_isc = Column("ISCRate", Numeric(5, 2), nullable=False, default=0)
    icbper_unitario = Column("ICBPERUnit", Numeric(10, 2), nullable=False, default=0)


class NotaSunat(Base):
    """Estado del envío de una nota de crédito/débito a SUNAT."""

    __tablename__ = "CreditDebitNoteSunat"
    __table_args__ = {"schema": "dbo"}

    nota_id = Column("NoteId", Integer, ForeignKey("dbo.CreditDebitNotes.Id"), primary_key=True, autoincrement=False)
    entorno = Column("Environment", String(20), nullable=True)
    estado = Column("Status", String(20), nullable=False, default="PENDIENTE")
    nombre_archivo = Column("FileName", String(100), nullable=True)
    hash = Column("HashCode", String(100), nullable=True)
    codigo_respuesta = Column("ResponseCode", String(10), nullable=True)
    descripcion = Column("ResponseDescription", String(1000), nullable=True)
    observaciones = Column("Observations", Text, nullable=True)
    xml_firmado = Column("SignedXml", LargeBinary, nullable=True)
    cdr_zip = Column("CdrZip", LargeBinary, nullable=True)
    intentos = Column("Attempts", Integer, nullable=False, default=0)
    ultimo_envio = Column("LastAttemptAt", DateTime, nullable=True)


class OutboxEvento(Base):
    """Eventos de dominio pendientes de publicar (patrón outbox).

    Se escriben en la misma base que el cambio de negocio; un publicador
    (erp-gateway) los lee por `PublishedAt IS NULL` y los entrega a los
    webhooks configurados. `Id` es el identificador de deduplicación.
    """

    __tablename__ = "OutboxEvents"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", String(36), primary_key=True)
    ocurrido_en = Column("OccurredAt", DateTime, nullable=False)
    agregado_tipo = Column("AggregateType", String(40), nullable=False)
    agregado_id = Column("AggregateId", String(60), nullable=False)
    tipo = Column("EventType", String(80), nullable=False)
    payload = Column("Payload", Text, nullable=False)
    correlation_id = Column("CorrelationId", String(64), nullable=True)
    publicado_en = Column("PublishedAt", DateTime, nullable=True)
    intentos = Column("Attempts", Integer, nullable=False, default=0)
    ultimo_error = Column("LastError", String(1000), nullable=True)
    proximo_intento = Column("NextAttemptAt", DateTime, nullable=True)


class Auditoria(Base):
    """Registro de acciones sensibles (dbo.audit_log)."""

    __tablename__ = "audit_log"
    __table_args__ = {"schema": "dbo"}

    id = Column("Id", Integer, primary_key=True, index=True)
    tabla = Column("Tabla", String(50), nullable=False)
    registro_id = Column("RegistroId", Integer, nullable=False)
    accion = Column("Accion", String(20), nullable=False)
    usuario_id = Column("UsuarioId", Integer, nullable=True)
    fecha = Column("Fecha", DateTime(timezone=True), server_default=func.now())
    detalle = Column("Detalle", Text, nullable=True)
