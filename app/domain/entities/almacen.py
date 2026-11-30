from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import List


@dataclass(frozen=True)
class ProductoAlmacen:
    """Producto tal como lo informa el servicio de Almacén (fuente de verdad del catálogo y stock)."""

    ref: str            # código del producto en Almacén -> Products.AlmacenProductoRef
    codigo: str         # SKU
    descripcion: str
    precio: Decimal
    stock: int          # stock vendible (almacén de ventas)
    activo: bool = True
    # Datos tributarios: None = Almacén no los envía; se conservan los locales.
    gravado_igv: bool | None = None
    producto_igv_rate: Decimal | None = None
    isc_rate: Decimal | None = None
    icbper_unit: Decimal | None = None


@dataclass(frozen=True)
class LineaAlmacen:
    ref: str
    cantidad: int


@dataclass(frozen=True)
class DisponibilidadAlmacen:
    ref: str
    solicitado: int
    disponible: int

    @property
    def alcanza(self) -> bool:
        return self.disponible >= self.solicitado


@dataclass(frozen=True)
class VerificacionStock:
    items: List[DisponibilidadAlmacen] = field(default_factory=list)

    @property
    def alcanza(self) -> bool:
        return all(i.alcanza for i in self.items)


class OrigenCatalogo:
    ALMACEN = "almacen"            # se leyó del servicio de Almacén y se sincronizó
    ALMACEN_MOCK = "almacen-mock"  # almacén simulado (ALMACEN_MODO=mock o respaldo mock)
    LOCAL = "local"                # Almacén no configurado o no respondió: tabla local


class EstadoVentaAlmacen:
    REGISTRADA = "REGISTRADA"    # Almacén descontó el stock de la venta
    PENDIENTE = "PENDIENTE"      # Almacén no respondió: reintentar (o lo importa su sincronización)
    RECHAZADA = "RECHAZADA"      # Almacén la rechazó (p. ej. sin stock): revisar
    NO_APLICA = "NO_APLICA"      # sin Almacén configurado o ningún producto enlazado


@dataclass(frozen=True)
class RegistroVentaAlmacen:
    """Estado guardado del registro de una venta en Almacén (dbo.InvoiceAlmacen)."""

    factura_id: int
    estado: str
    mensaje: str | None
    intentos: int
    ultimo_intento: datetime | None
