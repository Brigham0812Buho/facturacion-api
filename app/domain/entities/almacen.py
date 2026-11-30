from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ProductoAlmacen:
    """Producto tal como lo informa el servicio de Almacén (fuente de verdad del catálogo y stock)."""

    ref: str            # id del producto en Almacén -> Products.AlmacenProductoRef
    codigo: str         # SKU
    descripcion: str
    precio: Decimal
    stock: int
    activo: bool = True


class OrigenCatalogo:
    ALMACEN = "almacen"   # se leyó del servicio de Almacén y se sincronizó
    LOCAL = "local"       # Almacén no configurado o no respondió: tabla local
