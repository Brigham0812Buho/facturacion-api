from abc import ABC, abstractmethod
from typing import List, Optional

from app.domain.entities.almacen import (
    LineaAlmacen,
    ProductoAlmacen,
    RegistroVentaAlmacen,
    VerificacionStock,
)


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

    @abstractmethod
    def anular_venta(self, referencia: str) -> None:
        """
        Reingresa el stock de una venta previamente registrada. Idempotente por
        `referencia`. Se usa para compensar si la factura local falla después
        de reservar en Almacén. Lanza AlmacenNoDisponibleError o AlmacenRechazoError.
        """
        ...

    @abstractmethod
    def devolver_venta(self, referencia: str, nota: str, lineas: List[LineaAlmacen]) -> None:
        """
        Reingresa parte (o todo) de una venta registrada por una nota de crédito.
        Idempotente por (`referencia`, `nota`); Almacén rechaza devolver más de lo
        vendido. Lanza AlmacenNoDisponibleError o AlmacenRechazoError.
        """
        ...


class VentaAlmacenRepository(ABC):
    @abstractmethod
    def obtener(self, factura_id: int) -> Optional[RegistroVentaAlmacen]: ...

    @abstractmethod
    def guardar(self, factura_id: int, estado: str, mensaje: str | None) -> RegistroVentaAlmacen:
        """Crea o actualiza el estado y suma un intento."""
        ...
