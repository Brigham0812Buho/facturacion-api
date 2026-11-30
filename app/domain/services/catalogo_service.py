"""
Catálogo de productos para facturar.

Fuente principal: el servicio de Almacén. Cada producto de Almacén se
enlaza con su fila local (dbo.Products) por `almacen_producto_ref` (o por
SKU la primera vez), o se crea si no existe, porque sp_CrearFactura
trabaja con el id local, los impuestos locales y el stock local.

Si Almacén no está configurado o no responde, se usa la tabla local tal cual.
"""
import logging
from dataclasses import dataclass, replace
from typing import List

from app.domain.entities.almacen import OrigenCatalogo, ProductoAlmacen
from app.domain.entities.producto import Producto
from app.domain.exceptions import ProductoDuplicadoError
from app.domain.ports.almacen_port import AlmacenNoDisponibleError, AlmacenPort
from app.domain.ports.producto_port import ProductoRepository

logger = logging.getLogger(__name__)

MOTIVO_SYNC = "SYNC_ALMACEN"


@dataclass
class Catalogo:
    productos: List[Producto]
    origen: str                 # OrigenCatalogo.ALMACEN | OrigenCatalogo.LOCAL
    aviso: str | None = None    # por qué se usó la tabla local, o conflictos


def _sincronizar_uno(repo: ProductoRepository, a: ProductoAlmacen) -> Producto:
    local = repo.get_by_almacen_ref(a.ref)
    if local is None:
        por_sku = repo.get_by_codigo(a.codigo)
        if por_sku is not None:
            if por_sku.almacen_producto_ref and por_sku.almacen_producto_ref != a.ref:
                raise ProductoDuplicadoError(
                    f"SKU {a.codigo} ya está enlazado al producto de Almacén {por_sku.almacen_producto_ref}"
                )
            local = por_sku  # primera vez: se enlaza el producto local existente
    if local is None:
        # Producto nuevo: impuestos por defecto (gravado con IGV); se pueden
        # ajustar luego en Facturación, Almacén no maneja datos tributarios.
        return repo.create(Producto(
            id=None, codigo=a.codigo, descripcion=a.descripcion, precio=a.precio,
            stock=a.stock, activo=int(a.activo), almacen_producto_ref=a.ref,
        ))

    actualizado = replace(
        local, almacen_producto_ref=a.ref, descripcion=a.descripcion,
        precio=a.precio, stock=a.stock, activo=int(a.activo),
    )
    if actualizado == local:
        return local
    return repo.actualizar_desde_almacen(actualizado, MOTIVO_SYNC)


def listar_catalogo(repo: ProductoRepository, almacen: AlmacenPort) -> Catalogo:
    if not almacen.configurado:
        return Catalogo(repo.list(), OrigenCatalogo.LOCAL, "Almacén no configurado: catálogo local")
    try:
        externos = almacen.listar_productos()
    except AlmacenNoDisponibleError as e:
        logger.warning("Usando catálogo local: %s", e)
        return Catalogo(repo.list(), OrigenCatalogo.LOCAL, "Almacén no respondió: catálogo local")

    conflictos = []
    for a in externos:
        try:
            _sincronizar_uno(repo, a)
        except ProductoDuplicadoError as e:
            conflictos.append(str(e))
            logger.warning("Conflicto al sincronizar %s: %s", a.ref, e)

    refs = {a.ref for a in externos}
    productos = [p for p in repo.list() if p.almacen_producto_ref in refs]
    aviso = f"{len(conflictos)} producto(s) de Almacén con conflicto de SKU" if conflictos else None
    return Catalogo(productos, OrigenCatalogo.ALMACEN, aviso)
