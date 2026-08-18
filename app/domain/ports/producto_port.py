from abc import ABC, abstractmethod
from typing import List, Optional

from app.domain.entities.producto import Producto


class ProductoRepository(ABC):
    @abstractmethod
    def create(self, producto: Producto) -> Producto: ...

    @abstractmethod
    def list(self) -> List[Producto]: ...

    @abstractmethod
    def get(self, producto_id: int) -> Optional[Producto]: ...

    @abstractmethod
    def ajustar_stock(self, producto_id: int, delta: int, motivo: str) -> Producto:
        """Ajuste manual de stock (ingreso/merma) mientras no exista el módulo de Almacenes."""
        ...
