from decimal import Decimal

from app.domain.entities.producto import Producto
from app.domain.exceptions import ProductoDuplicadoError
from app.domain.ports.producto_port import ProductoRepository


def create_producto(
    repo: ProductoRepository,
    codigo: str,
    descripcion: str,
    precio: Decimal,
    stock: int = 0,
    gravado_igv: int = 1,
    producto_igv_rate: Decimal | None = None,
    isc_rate: Decimal = Decimal("0"),
    icbper_unit: Decimal = Decimal("0"),
    icbper_gravado: int = 1,
    almacen_producto_ref: str | None = None,
) -> Producto:
    if repo.get_by_codigo(codigo):
        raise ProductoDuplicadoError(f"Ya existe un producto con código {codigo}")
    p = Producto(
        id=None,
        codigo=codigo,
        descripcion=descripcion,
        precio=precio,
        stock=stock,
        gravado_igv=gravado_igv,
        producto_igv_rate=producto_igv_rate,
        isc_rate=isc_rate,
        icbper_unit=icbper_unit,
        icbper_gravado=icbper_gravado,
        almacen_producto_ref=almacen_producto_ref,
    )
    return repo.create(p)


def list_productos(repo: ProductoRepository):
    return repo.list()


def get_producto(repo: ProductoRepository, producto_id: int):
    return repo.get(producto_id)


def ajustar_stock(repo: ProductoRepository, producto_id: int, delta: int, motivo: str = "AJUSTE"):
    return repo.ajustar_stock(producto_id, delta, motivo)
