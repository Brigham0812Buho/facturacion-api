from abc import ABC, abstractmethod
from typing import List

from app.domain.entities.almacen import LineaAlmacen, ProductoAlmacen, VerificacionStock


class AlmacenNoDisponibleError(Exception):
    """El servicio de Almacén no está configurado, no respondió o respondió algo inválido."""


class AlmacenRechazoError(Exception):
    """Almacén respondió y rechazó la operación (p. ej. 409 sin stock, 404 producto)."""

    def __init__(self, codigo: str, mensaje: str):
        self.codigo = codigo
        super().__init__(mensaje)


class AlmacenPort(ABC):
    @property
    @abstractmethod
    def configurado(self) -> bool: ...

    @abstractmethod
    def listar_productos(self) -> List[ProductoAlmacen]:
        """Incluye inactivos. Lanza AlmacenNoDisponibleError si no se puede obtener."""
        ...

    @abstractmethod
    def verificar_stock(self, lineas: List[LineaAlmacen]) -> VerificacionStock:
        """Stock del almacén de ventas. Lanza AlmacenNoDisponibleError o AlmacenRechazoError."""
        ...

    @abstractmethod
    def registrar_venta(self, referencia: str, lineas: List[LineaAlmacen]) -> None:
        """
        Descuenta el stock de un comprobante. Idempotente por `referencia` en
        Almacén. Lanza AlmacenNoDisponibleError o AlmacenRechazoError.
        """
        ...
