from sqlalchemy.orm import Session

from app.domain.entities.usuario import Usuario
from app.domain.ports.usuario_port import UsuarioRepository
from app.infrastructure.security.passwords import hash_password, verificar_password
from ..db.models import Usuario as ORMUsuario

# Hash de relleno: si el usuario no existe se verifica igual contra esto, para
# que la respuesta tarde lo mismo y no revele qué usuarios existen.
_HASH_FICTICIO = hash_password("usuario-inexistente")


class SQLAlchemyUsuarioRepo(UsuarioRepository):
    def __init__(self, db: Session):
        self.db = db

    def get(self, usuario_id: int):
        r = self.db.get(ORMUsuario, usuario_id)
        return self._to_entity(r) if r else None

    def verificar_credenciales(self, usuario: str, password: str):
        r = self.db.query(ORMUsuario).filter(ORMUsuario.usuario == usuario).first()
        ok = verificar_password(password, r.password_hash if r else _HASH_FICTICIO)
        if r is None or not ok or not r.activo:
            return None
        return self._to_entity(r)

    @staticmethod
    def _to_entity(r: ORMUsuario) -> Usuario:
        return Usuario(id=r.id, usuario=r.usuario, nombre=r.nombre, rol=r.rol, activo=bool(r.activo))
