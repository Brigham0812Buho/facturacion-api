"""Entidades de facturación electrónica (SUNAT)."""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import List


class EstadoSunat:
    PENDIENTE = "PENDIENTE"    # creada, aún no enviada
    SIMULADO = "SIMULADO"      # XML generado en modo simulación, no se envió
    ACEPTADO = "ACEPTADO"      # CDR código 0
    OBSERVADO = "OBSERVADO"    # aceptado con observaciones (CDR código >= 4000)
    RECHAZADO = "RECHAZADO"    # CDR código 2000-3999: el número queda inutilizado
    ERROR = "ERROR"            # no llegó a SUNAT o SUNAT devolvió excepción: se puede reenviar

    # Estados definitivos ante SUNAT: no se vuelve a enviar el mismo número.
    FINALES = (ACEPTADO, OBSERVADO, RECHAZADO)


@dataclass(frozen=True)
class LineaComprobante:
    codigo: str
    descripcion: str
    cantidad: int
    valor_unitario: Decimal   # sin impuestos
    valor_venta: Decimal      # cantidad x valor_unitario
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    gravado_igv: bool
    tasa_igv: Decimal         # fracción, p. ej. 0.18
    tasa_isc: Decimal         # porcentaje 0-100
    icbper_unitario: Decimal


@dataclass(frozen=True)
class ComprobanteElectronico:
    factura_id: int
    tipo: str                 # FACTURA | BOLETA
    serie: str
    numero: int
    fecha_emision: datetime   # hora de Perú
    moneda: str
    cliente_tipo_documento: str   # RUC | DNI
    cliente_numero_documento: str
    cliente_nombre: str
    cliente_direccion: str | None
    subtotal: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    total: Decimal
    lineas: List[LineaComprobante]


@dataclass
class ResultadoSunat:
    estado: str
    entorno: str                       # simulacion | beta | produccion
    nombre_archivo: str | None = None
    hash: str | None = None            # DigestValue de la firma (va en la representación impresa)
    codigo_respuesta: str | None = None
    descripcion: str | None = None
    observaciones: List[str] = field(default_factory=list)
    xml_firmado: bytes | None = None
    cdr_zip: bytes | None = None


@dataclass
class EstadoComprobanteSunat:
    factura_id: int
    estado: str
    entorno: str | None
    nombre_archivo: str | None
    hash: str | None
    codigo_respuesta: str | None
    descripcion: str | None
    observaciones: List[str]
    intentos: int
    ultimo_envio: datetime | None
    tiene_xml: bool
    tiene_cdr: bool


@dataclass(frozen=True)
class EstadoSuscripcion:
    activa: bool
    plan: str
    mensaje: str | None = None
