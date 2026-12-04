"""Entidades de notas de crédito (07) y débito (08)."""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import List

TIPO_CREDITO = "CREDITO"
TIPO_DEBITO = "DEBITO"

# Catálogo 09 de SUNAT (motivos de nota). El mismo código significa cosas
# distintas según el tipo de nota, por eso hay dos mapas.
MOTIVOS_CREDITO: dict[str, str] = {
    "01": "Anulación de la operación",
    "02": "Anulación por error en el RUC",
    "03": "Corrección por error en la descripción",
    "04": "Descuento global",
    "05": "Descuento por ítem",
    "06": "Devolución total",
    "07": "Devolución por ítem",
    "08": "Bonificación",
    "09": "Disminución en el valor",
    "10": "Otros conceptos",
    "11": "Ajustes de operaciones de exportación",
    "12": "Ajustes afectos al IVAP",
    "13": "Ajustes – montos y/o fechas de pago",
}

MOTIVOS_DEBITO: dict[str, str] = {
    "01": "Intereses por mora",
    "02": "Aumento en el valor",
    "03": "Penalidades / otros conceptos",
    "10": "Otros conceptos",
    "11": "Ajustes de operaciones de exportación",
    "12": "Ajustes afectos al IVAP",
}


# Motivos de crédito que devuelven la mercadería al stock (local y Almacén).
MOTIVOS_CREDITO_DEVOLUCION = frozenset({"01", "02", "06", "07"})
# Motivos que anulan la operación completa: la nota cubre toda la factura y la
# deja ANULADA (ya no admite más notas).
MOTIVOS_CREDITO_TOTAL = frozenset({"01", "02", "06"})
MOTIVO_DEVOLUCION_POR_ITEM = "07"
FACTURA_ANULADA = "ANULADA"


def motivos(tipo: str) -> dict[str, str]:
    return MOTIVOS_CREDITO if tipo == TIPO_CREDITO else MOTIVOS_DEBITO


@dataclass(frozen=True)
class LineaNota:
    producto_id: int | None
    codigo: str | None
    descripcion: str
    cantidad: int
    valor_unitario: Decimal
    valor_venta: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    gravado_igv: bool
    tasa_igv: Decimal
    tasa_isc: Decimal
    icbper_unitario: Decimal


@dataclass(frozen=True)
class Nota:
    id: int | None
    factura_id: int
    tipo: str
    serie: str
    numero: str
    fecha: datetime | None
    moneda: str
    motivo_codigo: str
    motivo_descripcion: str
    subtotal: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    total: Decimal
    estado: str
    lineas: List[LineaNota] = field(default_factory=list)
    numero_factura: str | None = None
    cliente_nombre: str | None = None
    creado_por: str | None = None


@dataclass(frozen=True)
class LineaFacturaParaNota:
    producto_id: int
    codigo: str
    descripcion: str
    cantidad: int
    valor_unitario: Decimal
    importe: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    gravado_igv: bool
    tasa_igv: Decimal
    tasa_isc: Decimal
    icbper_unitario: Decimal


@dataclass
class FacturaParaNota:
    id: int
    tipo_comprobante: str
    serie: str
    numero: str
    moneda: str
    total: Decimal
    lineas: List[LineaFacturaParaNota]
    estado: str = "ISSUED"


@dataclass(frozen=True)
class NotaElectronica:
    nota_id: int
    tipo: str
    serie: str
    numero: str
    fecha_emision: datetime
    moneda: str
    motivo_codigo: str
    motivo_descripcion: str
    factura_tipo: str
    factura_serie: str
    factura_numero: str
    cliente_tipo_documento: str
    cliente_numero_documento: str
    cliente_nombre: str
    cliente_direccion: str | None
    subtotal: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    total: Decimal
    lineas: List[LineaNota]
