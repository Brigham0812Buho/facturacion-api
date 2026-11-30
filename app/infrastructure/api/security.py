"""
Autenticación de la API.

- Personas (app móvil/web): POST /auth/login devuelve un JWT, que luego se
  envía como `Authorization: Bearer <token>`.
- Servicios (p. ej. Almacenes): header `X-API-Key`, solo si API_KEY está
  configurada. Tiene rol INTEGRACION: no puede tocar la configuración SUNAT.
"""
import secrets

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import config
from app.domain.entities.usuario import Rol, Usuario
from app.domain.ports.usuario_port import UsuarioRepository
from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.usuario_repo import SQLAlchemyUsuarioRepo
from app.infrastructure.security.tokens import leer_token

_bearer = HTTPBearer(auto_error=False, description="Token obtenido en POST /auth/login")
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Solo integraciones entre servicios")

_USUARIO_INTEGRACION = Usuario(id=0, usuario="integracion", nombre="Integración (API key)", rol=Rol.INTEGRACION)


def get_usuario_repo(db: Session = Depends(get_db)) -> UsuarioRepository:
    return SQLAlchemyUsuarioRepo(db)


def _no_autorizado(mensaje: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "UNAUTHORIZED", "message": mensaje},
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Security(_bearer),
    api_key: str | None = Security(_api_key_header),
    repo: UsuarioRepository = Depends(get_usuario_repo),
) -> Usuario:
    if credenciales is not None:
        payload = leer_token(credenciales.credentials)
        if payload is None:
            raise _no_autorizado("Sesión inválida o vencida; vuelve a iniciar sesión")
        try:
            usuario_id = int(payload["sub"])
        except (KeyError, ValueError):
            raise _no_autorizado("Token inválido")
        usuario = repo.get(usuario_id)
        if usuario is None or not usuario.activo:
            raise _no_autorizado("El usuario no existe o está desactivado")
        return usuario

    if api_key is not None and config.API_KEY and secrets.compare_digest(
        api_key.encode(), config.API_KEY.encode()
    ):
        return _USUARIO_INTEGRACION

    raise _no_autorizado("Falta iniciar sesión (header Authorization: Bearer <token>)")


def require_admin(usuario: Usuario = Depends(get_usuario_actual)) -> Usuario:
    if usuario.rol != Rol.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Solo un administrador puede hacer esto"},
        )
    return usuario
