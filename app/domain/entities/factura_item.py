from dataclasses import dataclass


@dataclass
class FacturaItem:
    producto_id: int
    cantidad: int
    precio_unitario: float
    importe: float
    igv: float
    isc: float
    icbper: float
