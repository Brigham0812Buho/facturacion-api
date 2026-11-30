from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import List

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

    @property
    def numero_completo(self) -> str | None:
        if self.serie and self.numero:
            return f"{self.serie}-{self.numero}"
        return None
