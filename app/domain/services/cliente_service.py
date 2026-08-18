from app.domain.entities.cliente import Cliente
from app.domain.ports.cliente_port import ClienteRepository
from app.domain.exceptions import DocumentoInvalidoError

LARGO_DOCUMENTO = {"DNI": 8, "RUC": 11}


def _validar_documento(tipo_documento: str, numero_documento: str | None) -> None:
    if numero_documento is None:
        return
    esperado = LARGO_DOCUMENTO.get(tipo_documento)
    if esperado and len(numero_documento) != esperado:
        raise DocumentoInvalidoError(
            f"{tipo_documento} debe tener {esperado} dígitos, recibido: {numero_documento}"
        )


def create_cliente(
    repo: ClienteRepository,
    nombre: str,
    tipo_documento: str = "RUC",
    numero_documento: str | None = None,
    direccion: str | None = None,
    telefono: str | None = None,
    email: str | None = None,
) -> Cliente:
    _validar_documento(tipo_documento, numero_documento)
    cliente = Cliente(
        id=None,
        nombre=nombre,
        tipo_documento=tipo_documento,
        numero_documento=numero_documento,
        direccion=direccion,
        telefono=telefono,
        email=email,
    )
    return repo.create(cliente)


def list_clientes(repo: ClienteRepository):
    return repo.list()


def get_cliente(repo: ClienteRepository, cliente_id: int):
    return repo.get(cliente_id)
