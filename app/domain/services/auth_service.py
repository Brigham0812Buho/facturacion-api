from app.domain.entities.usuario import Usuario
from app.domain.exceptions import CredencialesInvalidasError
from app.domain.ports.usuario_port import UsuarioRepository


def autenticar(repo: UsuarioRepository, usuario: str, password: str) -> Usuario:
    encontrado = repo.verificar_credenciales(usuario.strip().lower(), password)
    if encontrado is None:
        # Mismo mensaje para usuario inexistente o contraseña errada.
        raise CredencialesInvalidasError("Usuario o contraseña incorrectos")
    return encontrado
