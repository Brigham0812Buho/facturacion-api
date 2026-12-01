"""
Autenticación y permisos de la API.

- Token del gateway (erp-gateway, emisor GATEWAY_JWT_ISSUER): trae los permisos
  `sistema.pantalla:accion` del usuario. Se comprueba que siga activo en
  seg.Usuarios con la misma VersionToken (`tv`), que tenga acceso al sistema
  `facturacion` y el permiso exacto del endpoint.
- Token propio (POST /auth/login, emisor `facturacion-api`), mientras dure la
  migración (TOKENS_LEGACY=true): se lee el usuario de dbo.Users y su rol se
  traduce a permisos con PERMISOS_LEGACY.
- Servicios (p. ej. Almacén): header `X-API-Key`, solo si API_KEY está
  configurada. Rol INTEGRACION: todo menos la configuración SUNAT.
"""
import secrets
from dataclasses import replace

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import config
from app.domain.entities.usuario import Rol, Usuario
from app.domain.ports.usuario_port import UsuarioRepository
from app.infrastructure.db.database import get_db
from app.infrastructure.db.models import UsuarioSeg
from app.infrastructure.repositories.usuario_repo import SQLAlchemyUsuarioRepo
from app.infrastructure.security.tokens import es_del_gateway, leer_token

SISTEMA = "facturacion"
COMPROBANTES_VER, COMPROBANTES_EMITIR, COMPROBANTES_ANULAR = (
    "facturacion.comprobantes:ver", "facturacion.comprobantes:emitir", "facturacion.comprobantes:anular")
CLIENTES_VER, CLIENTES_EDITAR = "facturacion.clientes:ver", "facturacion.clientes:editar"
PRODUCTOS_VER, PRODUCTOS_EDITAR = "facturacion.productos:ver", "facturacion.productos:editar"
SUNAT_CONFIGURAR = "facturacion.sunat:configurar"
REPORTES_VER = "facturacion.reportes:ver"
PERMISOS = (COMPROBANTES_VER, COMPROBANTES_EMITIR, COMPROBANTES_ANULAR, CLIENTES_VER, CLIENTES_EDITAR,
            PRODUCTOS_VER, PRODUCTOS_EDITAR, SUNAT_CONFIGURAR, REPORTES_VER)

# Rol de dbo.Users (token propio) -> permisos equivalentes a lo que podía hacer antes en facturación.
PERMISOS_LEGACY: dict[str, frozenset[str]] = {
    Rol.ADMIN: frozenset(PERMISOS),
    # VENDEDOR: clientes, productos y facturas (como antes); sin configurar SUNAT ni anular.
    Rol.VENDEDOR: frozenset({COMPROBANTES_VER, COMPROBANTES_EMITIR, CLIENTES_VER, CLIENTES_EDITAR,
                             PRODUCTOS_VER, PRODUCTOS_EDITAR, REPORTES_VER}),
    Rol.INTEGRACION: frozenset(PERMISOS) - {SUNAT_CONFIGURAR},
}

_bearer = HTTPBearer(auto_error=False, description="Token del gateway o de POST /auth/login")
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Solo integraciones entre servicios")

_USUARIO_INTEGRACION = Usuario(id=0, usuario="integracion", nombre="Integración (API key)", rol=Rol.INTEGRACION,
                               permisos=PERMISOS_LEGACY[Rol.INTEGRACION])


def get_usuario_repo(db: Session = Depends(get_db)) -> UsuarioRepository:
    return SQLAlchemyUsuarioRepo(db)


def con_permisos_legacy(usuario: Usuario) -> Usuario:
    return replace(usuario, permisos=PERMISOS_LEGACY.get(usuario.rol, frozenset()))


def _no_autorizado(mensaje: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "UNAUTHORIZED", "message": mensaje},
        headers={"WWW-Authenticate": "Bearer"},
    )


def _prohibido(code: str, mensaje: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": code, "message": mensaje})


def _usuario_gateway(payload: dict, db: Session) -> Usuario:
    try:
        usuario_id = int(payload["sub"])
        version = int(payload.get("tv", -1))
    except (KeyError, ValueError, TypeError):
        raise _no_autorizado("Token inválido")
    fila = db.get(UsuarioSeg, usuario_id)
    if fila is None or not fila.activo:
        raise _no_autorizado("El usuario no existe o está desactivado")
    if fila.version_token != version:
        raise _no_autorizado("Tus accesos cambiaron; vuelve a iniciar sesión")
    if SISTEMA not in (payload.get("sis") or []):
        raise _prohibido("NO_SYSTEM_ACCESS", f"No tienes acceso al sistema {SISTEMA}")
    permisos = frozenset(p for p in (payload.get("perms") or []) if p.startswith(SISTEMA + "."))
    return Usuario(id=fila.id, usuario=fila.usuario, nombre=fila.nombre,
                   rol=Rol.ADMIN if SUNAT_CONFIGURAR in permisos else Rol.VENDEDOR, permisos=permisos)


def get_usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Security(_bearer),
    api_key: str | None = Security(_api_key_header),
    repo: UsuarioRepository = Depends(get_usuario_repo),
    db: Session = Depends(get_db),
) -> Usuario:
    if credenciales is not None:
        payload = leer_token(credenciales.credentials)
        if payload is None:
            raise _no_autorizado("Sesión inválida o vencida; vuelve a iniciar sesión")
        if es_del_gateway(payload):
            return _usuario_gateway(payload, db)
        try:
            usuario_id = int(payload["sub"])
        except (KeyError, ValueError):
            raise _no_autorizado("Token inválido")
        usuario = repo.get(usuario_id)
        if usuario is None or not usuario.activo:
            raise _no_autorizado("El usuario no existe o está desactivado")
        return con_permisos_legacy(usuario)

    if api_key is not None and config.API_KEY and secrets.compare_digest(
        api_key.encode(), config.API_KEY.encode()
    ):
        return _USUARIO_INTEGRACION

    raise _no_autorizado("Falta iniciar sesión (header Authorization: Bearer <token>)")


def requiere_permiso(*permisos: str):
    """Exige al menos uno de los permisos indicados."""
    def _dep(usuario: Usuario = Depends(get_usuario_actual)) -> Usuario:
        if not usuario.permisos.intersection(permisos):
            raise _prohibido("FORBIDDEN", f"Requiere el permiso {' o '.join(permisos)}")
        return usuario
    return _dep


# Configurar SUNAT (antes: solo ADMIN).
require_admin = requiere_permiso(SUNAT_CONFIGURAR)
