from abc import ABC, abstractmethod
from typing import Optional

from app.domain.entities.usuario import Usuario


class UsuarioRepository(ABC):
    @abstractmethod
    def get(self, usuario_id: int) -> Optional[Usuario]: ...

    @abstractmethod
    def verificar_credenciales(self, usuario: str, password: str) -> Optional[Usuario]:
        """El usuario si existe, está activo y la contraseña coincide; si no, None."""
        ...
