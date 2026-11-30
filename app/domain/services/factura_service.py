from typing import Iterable, List, Optional

from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import LineaFactura
from app.domain.exceptions import CantidadInvalidaError, EmptyItemsError
from app.domain.ports.factura_port import FacturaRepository


def agrupar_lineas(items: Iterable[LineaFactura]) -> List[LineaFactura]:
    """
    Suma las cantidades de un mismo producto en una sola línea, respetando
    el orden de primera aparición. Así la validación de stock se hace sobre
    la cantidad total pedida por producto (sp_CrearFactura también agrupa,
    esto es la misma regla del lado de Python).
    """
    cantidades: dict[int, int] = {}
    for item in items:
        if item.cantidad <= 0:
            raise CantidadInvalidaError(
                f"La cantidad del producto {item.producto_id} debe ser mayor a cero"
            )
        cantidades[item.producto_id] = cantidades.get(item.producto_id, 0) + item.cantidad
    return [LineaFactura(producto_id=pid, cantidad=qty) for pid, qty in cantidades.items()]


def create_factura(
    repo_factura: FacturaRepository,
    cliente_id: int,
    items: Iterable[LineaFactura],
    tipo_comprobante: str = "FACTURA",
    notas: Optional[str] = None,
) -> Factura:
    """
    La validación de cliente/stock, el cálculo de impuestos, la generación
    del correlativo y el descuento de inventario ocurren dentro de
    sp_CrearFactura, en una sola transacción.
    """
    lineas = agrupar_lineas(items)
    if not lineas:
        raise EmptyItemsError("La factura debe tener al menos un producto")

    return repo_factura.create_factura(
        cliente_id=cliente_id,
        items=lineas,
        tipo_comprobante=tipo_comprobante,
        notas=notas,
    )


def get_factura(repo: FacturaRepository, factura_id: int) -> Optional[Factura]:
    return repo.get(factura_id)
