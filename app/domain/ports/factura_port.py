from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional, Tuple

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

    @abstractmethod
    def list(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        cliente_id: Optional[int] = None,
        tipo_comprobante: Optional[str] = None,
        estado: Optional[str] = None,
        fecha_desde: Optional[datetime] = None,
        fecha_hasta: Optional[datetime] = None,
        q: Optional[str] = None,
    ) -> Tuple[List[Factura], int]:
        """
        Devuelve (items, total) de facturas con paginación y filtros.
        `q` busca por número de comprobante (serie-numero) o nombre del cliente.
        """
        ...
