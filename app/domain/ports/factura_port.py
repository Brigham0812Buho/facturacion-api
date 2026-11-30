from abc import ABC, abstractmethod
from typing import List, Optional

from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import LineaFactura


class FacturaRepository(ABC):
    @abstractmethod
    def create_factura(
        self,
        cliente_id: int,
        items: List[LineaFactura],
        tipo_comprobante: str = "FACTURA",
        notas: Optional[str] = None,
    ) -> Factura:
        """
        Crea la factura de forma transaccional: valida cliente y stock,
        calcula impuestos, genera el correlativo, descuenta stock y
        registra el movimiento — equivalente a sp_CrearFactura completo,
        no solo al INSERT final.
        """
        ...

    @abstractmethod
    def get(self, factura_id: int) -> Optional[Factura]: ...
