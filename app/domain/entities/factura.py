from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from app.domain.entities.factura_item import FacturaItem


@dataclass
class Factura:
    id: int | None
    cliente_id: int
    fecha: datetime | None
    moneda: str
    tipo_comprobante: str  # "FACTURA" | "BOLETA"
    serie: str | None
    numero: str | None
    estado: str
    subtotal: Decimal
    igv: Decimal
    isc: Decimal
    icbper: Decimal
    total: Decimal
    items: List[FacturaItem] = field(default_factory=list)
    notas: str | None = None
    cliente_nombre: Optional[str] = None
    numero_completo: Optional[str] = None


