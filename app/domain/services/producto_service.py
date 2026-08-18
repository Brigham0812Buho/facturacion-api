from app.domain.entities.producto import Producto
from app.domain.ports.producto_port import ProductoRepository


def create_producto(
    repo: ProductoRepository,
    codigo: str | None,
    descripcion: str,
    precio: float,
    stock: int = 0,
    gravado_igv: int = 1,
    producto_igv_rate: float | None = None,
    isc_rate: float = 0.0,
    icbper_unit: float = 0.0,
    icbper_gravado: int = 1,
    almacen_producto_ref: str | None = None,
) -> Producto:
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
