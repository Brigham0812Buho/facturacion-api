from abc import ABC, abstractmethod
from typing import List

from app.domain.entities.almacen import ProductoAlmacen


class AlmacenNoDisponibleError(Exception):
    """El servicio de Almacén no está configurado, no respondió o respondió algo inválido."""


class AlmacenPort(ABC):
    @property
    @abstractmethod
    def configurado(self) -> bool: ...

    @abstractmethod
    def listar_productos(self) -> List[ProductoAlmacen]:
        """Lanza AlmacenNoDisponibleError si no se puede obtener el catálogo."""
        ...
