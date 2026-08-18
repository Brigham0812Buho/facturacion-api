from abc import ABC, abstractmethod
from typing import List, Optional

from app.domain.entities.cliente import Cliente


class ClienteRepository(ABC):
    @abstractmethod
    def create(self, cliente: Cliente) -> Cliente: ...

    @abstractmethod
    def list(self) -> List[Cliente]: ...

    @abstractmethod
    def get(self, cliente_id: int) -> Optional[Cliente]: ...

    @abstractmethod
    def get_by_documento(self, tipo_documento: str, numero_documento: str) -> Optional[Cliente]: ...
