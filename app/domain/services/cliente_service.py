from app.domain.entities.cliente import Cliente
from app.domain.exceptions import ClienteDuplicadoError, DocumentoInvalidoError
from app.domain.ports.cliente_port import ClienteRepository

LARGO_DOCUMENTO = {"DNI": 8, "RUC": 11}

# Prefijos válidos de RUC: 10 (persona natural), 15/16/17 (casos especiales),
# 20 (persona jurídica).
_PREFIJOS_RUC = ("10", "15", "16", "17", "20")
_PESOS_RUC = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def ruc_es_valido(ruc: str) -> bool:
    """Valida prefijo y dígito verificador (módulo 11) de un RUC peruano."""
    if len(ruc) != 11 or not ruc.isdigit() or not ruc.startswith(_PREFIJOS_RUC):
        return False
    suma = sum(int(d) * p for d, p in zip(ruc[:10], _PESOS_RUC))
    verificador = 11 - (suma % 11)
    if verificador == 10:
        verificador = 0
    elif verificador == 11:
        verificador = 1
    return verificador == int(ruc[10])


def _validar_documento(tipo_documento: str, numero_documento: str) -> None:
    esperado = LARGO_DOCUMENTO.get(tipo_documento)
    if esperado is None:
        raise DocumentoInvalidoError(f"Tipo de documento no soportado: {tipo_documento}")
    if not numero_documento.isdigit():
        raise DocumentoInvalidoError(f"{tipo_documento} debe contener solo dígitos")
    if len(numero_documento) != esperado:
        raise DocumentoInvalidoError(
            f"{tipo_documento} debe tener {esperado} dígitos, recibido: {numero_documento}"
        )
    if tipo_documento == "RUC" and not ruc_es_valido(numero_documento):
        raise DocumentoInvalidoError(f"RUC inválido (prefijo o dígito verificador): {numero_documento}")


def create_cliente(
    repo: ClienteRepository,
    nombre: str,
    tipo_documento: str,
    numero_documento: str,
    direccion: str | None = None,
    telefono: str | None = None,
    email: str | None = None,
) -> Cliente:
    _validar_documento(tipo_documento, numero_documento)
    if repo.get_by_documento(tipo_documento, numero_documento):
        raise ClienteDuplicadoError(
            f"Ya existe un cliente con {tipo_documento} {numero_documento}"
        )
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
