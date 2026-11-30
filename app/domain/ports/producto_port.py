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
    def get_by_codigo(self, codigo: str) -> Optional[Producto]: ...

    @abstractmethod
    def get_by_almacen_ref(self, ref: str) -> Optional[Producto]: ...

    @abstractmethod
    def actualizar_desde_almacen(self, producto: Producto, motivo_stock: str) -> Producto:
        """
        Guarda ref, descripción, precio, stock y estado activo del producto.
        Si el stock cambia, registra el movimiento con `motivo_stock`.
        """
        ...

    @abstractmethod
    def ajustar_stock(self, producto_id: int, delta: int, motivo: str) -> Producto:
        """
        Ajuste manual de stock (ingreso/merma) mientras no exista el módulo de Almacenes.

        Lanza ProductoNotFoundError si no existe e InsufficientStockError si el
        stock quedaría negativo.
        """
        ...
