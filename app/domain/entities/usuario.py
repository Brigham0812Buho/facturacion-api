from dataclasses import dataclass


class Rol:
    ADMIN = "ADMIN"          # todo, incluida la configuración SUNAT
    VENDEDOR = "VENDEDOR"    # clientes, productos y facturas
    INTEGRACION = "INTEGRACION"  # otro servicio vía X-API-Key (no es una persona)


@dataclass(frozen=True)
class Usuario:
    id: int
    usuario: str
    nombre: str
    rol: str
    activo: bool = True
