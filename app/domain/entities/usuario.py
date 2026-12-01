from dataclasses import dataclass, field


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
    # Permisos `facturacion.pantalla:accion` (del token del gateway o traducidos del rol).
    permisos: frozenset[str] = field(default_factory=frozenset)
