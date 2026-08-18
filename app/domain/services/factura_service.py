from typing import List, Optional

from app.domain.entities.factura import Factura
from app.domain.ports.factura_port import FacturaRepository


def create_factura(
    repo_factura: FacturaRepository,
    cliente_id: int,
    items: List[dict],
    tipo_comprobante: str = "FACTURA",
    notas: Optional[str] = None,
) -> Factura:
    """
    items: [{"producto_id": int, "cantidad": int}, ...]

    Toda la validación de stock, cálculo de impuestos, generación de
    correlativo y descuento de inventario ocurre dentro del repositorio,
    en una sola transacción (ver SQLAlchemyFacturaRepo.create_factura).
    """
    return repo_factura.create_factura(
        cliente_id=cliente_id,
        items=items,
        tipo_comprobante=tipo_comprobante,
        notas=notas,
    )


def get_factura(repo: FacturaRepository, factura_id: int) -> Optional[Factura]:
    return repo.get(factura_id)
