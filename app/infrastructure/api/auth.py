from fastapi import APIRouter, Depends

from app.domain.entities.usuario import Usuario
from app.domain.ports.usuario_port import UsuarioRepository
from app.domain.services.auth_service import autenticar
from app.infrastructure.security.tokens import crear_token
from .schemas import LoginIn, TokenOut, UsuarioOut
from .security import con_permisos_legacy, get_usuario_actual, get_usuario_repo

router = APIRouter()


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, repo: UsuarioRepository = Depends(get_usuario_repo)):
    """
    Usuarios por defecto (db/06_usuarios_y_sunat.sql): admin/admin123 y
    vendedor/vendedor123. 401 INVALID_CREDENTIALS si no coinciden.
    """
    usuario = con_permisos_legacy(autenticar(repo, payload.usuario, payload.password))
    token, segundos = crear_token(usuario.id, usuario.usuario, usuario.rol)
    return TokenOut(access_token=token, expira_en=segundos, usuario=UsuarioOut.model_validate(usuario))


@router.get("/me", response_model=UsuarioOut)
def yo(usuario: Usuario = Depends(get_usuario_actual)):
    return usuario
