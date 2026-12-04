"""
Schemas Pydantic de entrada/salida.

Los montos se manejan como Decimal (nunca float) para no arrastrar errores
de redondeo; en el JSON de salida se serializan como número.
Los largos máximos coinciden con las columnas de SQL Server, para que un
texto demasiado largo dé 422 y no un error de truncado en la BD.
"""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, List, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, computed_field, field_validator

Money = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


def _como_utc(valor: datetime) -> datetime:
    # SQL Server guarda DATETIME2 en UTC (SYSUTCDATETIME) sin zona; se marca
    # como UTC para que los clientes no la interpreten como hora local.
    return valor.replace(tzinfo=timezone.utc) if valor.tzinfo is None else valor.astimezone(timezone.utc)


# Fecha/hora que en el JSON sale con zona UTC explícita: "2026-11-30T16:10:00Z".
FechaUtc = Annotated[datetime, AfterValidator(_como_utc)]

_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class _Entrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


# ---------- Cliente ----------
class ClienteCreate(_Entrada):
    nombre: str = Field(min_length=1, max_length=150)
    tipo_documento: str = Field(default="RUC", pattern="^(RUC|DNI)$")
    # DNI: 8 dígitos; RUC: 11 dígitos con dígito verificador válido.
    numero_documento: str = Field(min_length=8, max_length=11, pattern=r"^\d+$")
    direccion: Optional[str] = Field(default=None, max_length=300)
    telefono: Optional[str] = Field(default=None, max_length=50)
    email: Optional[str] = Field(default=None, max_length=150, pattern=_EMAIL_PATTERN)


class ClienteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    tipo_documento: str
    numero_documento: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None


# ---------- Producto ----------
class ProductoCreate(_Entrada):
    codigo: str = Field(min_length=1, max_length=50)
    descripcion: str = Field(min_length=1, max_length=150)
    precio: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
    stock: int = Field(default=0, ge=0)
    gravado_igv: int = Field(default=1, ge=0, le=1)
    producto_igv_rate: Optional[Annotated[Decimal, Field(ge=0, le=1, max_digits=5, decimal_places=4)]] = Field(
        default=None, description="Override de IGV como fracción (0.18 = 18%). Null = tasa global."
    )
    isc_rate: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)] = Field(
        default=Decimal("0"), description="ISC como porcentaje 0-100 (10 = 10%)."
    )
    icbper_unit: Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)] = Field(
        default=Decimal("0"), description="ICBPER: monto fijo por unidad."
    )
    icbper_gravado: int = Field(default=1, ge=0, le=1)
    almacen_producto_ref: Optional[str] = Field(default=None, max_length=100)


class ProductoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    codigo: Optional[str] = None
    descripcion: str
    precio: Money
    stock: int
    activo: int
    gravado_igv: int
    producto_igv_rate: Optional[Money] = None
    isc_rate: Money
    icbper_unit: Money
    icbper_gravado: int
    almacen_producto_ref: Optional[str] = None

    @computed_field(description="'almacen' si está enlazado al servicio de Almacén, si no 'local'")
    @property
    def origen(self) -> str:
        return "almacen" if self.almacen_producto_ref else "local"


class AjusteStock(_Entrada):
    delta: int = Field(description="Positivo = ingreso, negativo = salida/merma. No puede ser 0.")
    motivo: str = Field(default="AJUSTE", min_length=1, max_length=50)

    @field_validator("delta")
    @classmethod
    def _delta_distinto_de_cero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("delta no puede ser 0")
        return v


# ---------- Factura ----------
class FacturaItemIn(_Entrada):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0)


class FacturaCreate(_Entrada):
    cliente_id: int = Field(gt=0)
    tipo_comprobante: str = Field(default="FACTURA", pattern="^(FACTURA|BOLETA)$")
    items: List[FacturaItemIn] = Field(min_length=1, max_length=500)
    notas: Optional[str] = Field(default=None, max_length=500)


class FacturaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    producto_id: int
    cantidad: int
    precio_unitario: Money
    importe: Money
    igv: Money
    isc: Money
    icbper: Money


class SunatEstadoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    estado: str = Field(description="PENDIENTE | SIMULADO | ACEPTADO | OBSERVADO | RECHAZADO | ERROR")
    entorno: Optional[str] = None
    nombre_archivo: Optional[str] = None
    hash: Optional[str] = None
    codigo_respuesta: Optional[str] = None
    descripcion: Optional[str] = None
    observaciones: List[str] = []
    intentos: int = 0
    ultimo_envio: Optional[FechaUtc] = None
    tiene_xml: bool = False
    tiene_cdr: bool = False


class AlmacenVentaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    estado: str = Field(description="REGISTRADA | PENDIENTE | RECHAZADA | NO_APLICA")
    mensaje: Optional[str] = None
    intentos: int = 0
    ultimo_intento: Optional[FechaUtc] = None


class FacturaListItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    cliente_id: int
    cliente_nombre: Optional[str] = None
    fecha: Optional[FechaUtc] = None
    moneda: str
    tipo_comprobante: str
    serie: Optional[str] = None
    numero: Optional[str] = None
    numero_completo: Optional[str] = None
    estado: str
    subtotal: Money
    igv: Money
    isc: Money
    icbper: Money
    total: Money
    notas: Optional[str] = None


class FacturaListOut(BaseModel):
    items: List[FacturaListItemOut]
    total: int
    skip: int
    limit: int


class FacturaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    cliente_id: int
    fecha: Optional[FechaUtc] = None
    moneda: str
    tipo_comprobante: str
    serie: Optional[str] = None
    numero: Optional[str] = None
    numero_completo: Optional[str] = None
    estado: str
    subtotal: Money
    igv: Money
    isc: Money
    icbper: Money
    total: Money
    items: List[FacturaItemOut]
    notas: Optional[str] = None
    sunat: Optional[SunatEstadoOut] = None
    almacen: Optional[AlmacenVentaOut] = Field(
        default=None,
        description="Registro de la venta en Almacén; null en facturas emitidas antes de guardarlo",
    )


# ---------- Pagos ----------
class PagoCreate(_Entrada):
    monto: Optional[Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]] = Field(
        default=None, description="Monto a cobrar; null = saldo pendiente de la factura"
    )
    metodo: Literal["TARJETA", "YAPE", "PLIN", "EFECTIVO", "TRANSFERENCIA"] = "TARJETA"


class PagoTarjetaIn(_Entrada):
    numero: str = Field(min_length=13, max_length=23, description="Solo se usa en el simulador")
    vencimiento: str = Field(min_length=4, max_length=7, description="MM/AA")
    cvv: str = Field(min_length=3, max_length=4)
    titular: str = Field(min_length=1, max_length=150)
    cuotas: int = Field(default=1, ge=1, le=36)


class PagoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    factura_id: int
    monto: Money
    moneda: str
    metodo: str
    estado: str = Field(description="PENDIENTE | APROBADO | RECHAZADO | ANULADO | ERROR")
    proveedor: str
    modo: str
    referencia: Optional[str] = None
    external_id: Optional[str] = None
    autorizacion: Optional[str] = None
    marca: Optional[str] = None
    ultimos4: Optional[str] = None
    cuotas: int = 1
    error_codigo: Optional[str] = None
    error_mensaje: Optional[str] = None
    creado_en: Optional[FechaUtc] = None
    actualizado_en: Optional[FechaUtc] = None


class SesionPagoOut(BaseModel):
    pago: PagoOut
    simulado: bool
    form_token: Optional[str] = None
    public_key: Optional[str] = None
    js_url: Optional[str] = None
    mensaje: Optional[str] = None


class EstadoCuentaOut(BaseModel):
    factura_id: int
    numero: Optional[str] = None
    total: Money
    pagado: Money
    notas_credito: Money
    notas_debito: Money
    saldo: Money
    pagos: List[PagoOut] = []


class IzipayConfigOut(BaseModel):
    proveedor: str = "IZIPAY"
    modo: str
    simulado: bool
    public_key: Optional[str] = None
    js_url: Optional[str] = None
    tarjetas_prueba: List[dict] = []


# ---------- Notas de crédito / débito ----------
class NotaItemIn(_Entrada):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0)


class NotaCreate(_Entrada):
    tipo: Literal["CREDITO", "DEBITO"]
    motivo_codigo: str = Field(min_length=1, max_length=4)
    motivo_descripcion: Optional[str] = Field(default=None, max_length=300)
    items: Optional[List[NotaItemIn]] = Field(default=None, max_length=500)
    monto: Optional[Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]] = Field(
        default=None, description="Monto total (con IGV) para un ajuste sin ítems"
    )


class NotaLineaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    producto_id: Optional[int] = None
    codigo: Optional[str] = None
    descripcion: str
    cantidad: int
    valor_unitario: Money
    valor_venta: Money
    igv: Money
    isc: Money
    icbper: Money
    gravado_igv: bool


class DevolucionAlmacenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    estado: str = Field(description="REGISTRADA | PENDIENTE | RECHAZADA | NO_APLICA")
    mensaje: Optional[str] = None


class NotaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    factura_id: int
    tipo: str
    serie: str
    numero: str
    fecha: Optional[FechaUtc] = None
    moneda: str
    motivo_codigo: str
    motivo_descripcion: str
    subtotal: Money
    igv: Money
    isc: Money
    icbper: Money
    total: Money
    estado: str
    lineas: List[NotaLineaOut] = []
    numero_factura: Optional[str] = None
    cliente_nombre: Optional[str] = None
    creado_por: Optional[str] = None
    sunat: Optional[SunatEstadoOut] = None
    almacen: Optional[DevolucionAlmacenOut] = Field(
        default=None, description="Solo al emitir: devolución del stock en Almacén")

    @computed_field
    @property
    def numero_completo(self) -> str:
        return f"{self.serie}-{self.numero}"


class MotivoNotaOut(BaseModel):
    codigo: str
    descripcion: str


# ---------- Autenticación ----------
class LoginIn(_Entrada):
    usuario: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    usuario: str
    nombre: str
    rol: str
    permisos: List[str] = Field(default_factory=list, description="facturacion.pantalla:accion")

    @field_validator("permisos", mode="before")
    @classmethod
    def _ordenar(cls, v):
        return sorted(v or [])


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expira_en: int = Field(description="Segundos de validez del token")
    usuario: UsuarioOut


# ---------- Configuración SUNAT ----------
class EmisorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ruc: str
    razon_social: str
    nombre_comercial: str
    direccion: str
    ubigeo: str
    cod_establecimiento: str


class CertificadoOut(BaseModel):
    configurado: bool
    autofirmado: bool
    sujeto: Optional[str] = None
    vence: Optional[FechaUtc] = None


class SuscripcionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    activa: bool
    plan: str
    mensaje: Optional[str] = None


class ConfiguracionSunatOut(BaseModel):
    modo: str
    envia_a_sunat: bool
    endpoint: Optional[str] = None
    origen: str = Field(description="base_de_datos | env")
    emisor: EmisorOut
    usuario_sol: Optional[str] = None
    clave_sol_configurada: bool
    certificado: CertificadoOut
    suscripcion: SuscripcionOut
    advertencias: List[str]
    actualizado_en: Optional[FechaUtc] = None
    actualizado_por: Optional[str] = None


class ConfiguracionSunatIn(_Entrada):
    modo: str = Field(pattern="^(simulacion|beta|produccion)$")
    ruc: str = Field(pattern=r"^\d{11}$")
    razon_social: str = Field(min_length=1, max_length=200)
    nombre_comercial: Optional[str] = Field(default=None, max_length=200)
    direccion: str = Field(min_length=1, max_length=300)
    ubigeo: str = Field(pattern=r"^\d{6}$", description="Código INEI de 6 dígitos, p. ej. 080101 (Cusco)")
    cod_establecimiento: Optional[str] = Field(default=None, pattern=r"^\d{4}$")
    usuario_sol: Optional[str] = Field(default=None, max_length=50)
    clave_sol: Optional[str] = Field(
        default=None, max_length=100,
        description="Omitir o null = conservar la actual; cadena vacía = borrarla.",
    )


class CertificadoIn(BaseModel):
    archivo_base64: str = Field(min_length=1, max_length=2_000_000, description="Contenido del .pfx/.p12 en base64")
    password: Optional[str] = Field(default=None, max_length=200)
