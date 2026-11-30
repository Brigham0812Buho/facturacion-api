from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class LineaFactura:
    """Línea solicitada al emitir un comprobante (antes de calcular impuestos)."""

    producto_id: int
    cantidad: int


@dataclass
class FacturaItem:
    producto_id: int
    cantidad: int
    precio_unitario: Decimal
    importe: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
