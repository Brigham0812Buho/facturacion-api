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


def _aplicar_tributos(p: Producto, a: ProductoAlmacen) -> Producto:
    """Almacén es la fuente de los datos tributarios cuando los envía (None = conservar)."""
    cambios = {}
    if a.gravado_igv is not None:
        cambios["gravado_igv"] = int(a.gravado_igv)
    if a.producto_igv_rate is not None or a.gravado_igv is not None:
        cambios["producto_igv_rate"] = a.producto_igv_rate  # None = tasa global
    if a.isc_rate is not None:
        cambios["isc_rate"] = a.isc_rate
    if a.icbper_unit is not None:
        cambios["icbper_unit"] = a.icbper_unit
        cambios["icbper_gravado"] = int(a.icbper_unit > 0)
    return replace(p, **cambios)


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
        # Producto nuevo: impuestos de Almacén si los envía; si no, gravado con IGV.
        return repo.create(_aplicar_tributos(Producto(
            id=None, codigo=a.codigo, descripcion=a.descripcion, precio=a.precio,
            stock=a.stock, activo=int(a.activo), almacen_producto_ref=a.ref,
        ), a))

    actualizado = _aplicar_tributos(replace(
        local, almacen_producto_ref=a.ref, descripcion=a.descripcion,
        precio=a.precio, stock=a.stock, activo=int(a.activo),
    ), a)
    if actualizado == local:
        return local
    return repo.actualizar_desde_almacen(actualizado, MOTIVO_SYNC)


def _desde(repo: ProductoRepository, almacen: AlmacenPort, origen: str) -> Catalogo:
    """Sincroniza el catálogo de `almacen` en dbo.Products (lanza AlmacenNoDisponibleError)."""
    externos = almacen.listar_productos()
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
    return Catalogo(productos, origen, aviso)


def _origen(almacen: AlmacenPort) -> str:
    return OrigenCatalogo.ALMACEN_MOCK if getattr(almacen, "simulado", False) else OrigenCatalogo.ALMACEN


def listar_catalogo(repo: ProductoRepository, almacen: AlmacenPort,
                    respaldo: AlmacenPort | None = None) -> Catalogo:
    """
    `respaldo`: catálogo alternativo (p. ej. el almacén simulado) si `almacen`
    no responde. Sin respaldo, se usa la tabla local.
    """
    if not almacen.configurado:
        return Catalogo(repo.list(), OrigenCatalogo.LOCAL, "Almacén no configurado: catálogo local")
    try:
        return _desde(repo, almacen, _origen(almacen))
    except AlmacenNoDisponibleError as e:
        logger.warning("Almacén no disponible: %s", e)

    if respaldo is not None:
        try:
            catalogo = _desde(repo, respaldo, _origen(respaldo))
            catalogo.aviso = "Almacén no respondió: catálogo del almacén simulado"
            return catalogo
        except AlmacenNoDisponibleError as e:
            logger.warning("Respaldo de Almacén no disponible: %s", e)
    return Catalogo(repo.list(), OrigenCatalogo.LOCAL, "Almacén no respondió: catálogo local")
