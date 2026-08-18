from dataclasses import dataclass


@dataclass
class Cliente:
    id: int | None
    nombre: str
    # "RUC" (persona jurídica, habilita Factura) o "DNI" (persona natural, Boleta)
    tipo_documento: str = "RUC"
    numero_documento: str | None = None
    direccion: str | None = None
    telefono: str | None = None
    email: str | None = None
