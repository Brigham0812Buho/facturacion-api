"""
Ventas de Facturación hacia el servicio de Almacén.

Flujo con doble verificación y reversión:

1. Antes de emitir: `verificar_stock_en_almacen` verifica que alcance el stock
   del almacén de ventas. Si no alcanza, NO se emite (409). Si Almacén no
   responde, se emite igual con el stock local (sp_CrearFactura lo valida).

2. Después de crear la factura local (sp_CrearFactura ya descontó stock local):
   `registrar_venta_en_almacen` hace una **doble verificación** de stock en
   Almacén justo antes de registrar, y si Almacén rechaza por stock
   insuficiente, **revierte el stock local** para no dejar inconsistencia.

3. Cada intento se guarda en dbo.InvoiceAlmacen, así GET /facturas/{id}
   muestra el estado desde cualquier dispositivo.

Solo se envían los productos enlazados (AlmacenProductoRef); los locales se omiten.
"""
import logging
from dataclasses import dataclass
from typing import Iterable, List

from app.domain.entities.almacen import EstadoVentaAlmacen, LineaAlmacen, RegistroVentaAlmacen
from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import LineaFactura
from app.domain.exceptions import InsufficientStockError
from app.domain.ports.almacen_port import (
    AlmacenNoDisponibleError,
    AlmacenPort,
    AlmacenRechazoError,
    VentaAlmacenRepository,
)
from app.domain.ports.producto_port import ProductoRepository
from app.domain.services.factura_service import agrupar_lineas

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResultadoVentaAlmacen:
    estado: str
    mensaje: str | None = None


def _enlazadas(repo: ProductoRepository, lineas: Iterable[LineaFactura]) -> List[tuple[LineaAlmacen, str]]:
    """(línea para Almacén, nombre del producto) de los productos enlazados."""
    resultado = []
    for linea in lineas:
        producto = repo.get(linea.producto_id)
        if producto is not None and producto.almacen_producto_ref:
            resultado.append((LineaAlmacen(producto.almacen_producto_ref, linea.cantidad), producto.descripcion))
    return resultado


def verificar_stock_en_almacen(repo: ProductoRepository, almacen: AlmacenPort,
                               lineas: Iterable[LineaFactura]) -> None:
    if not almacen.configurado:
        return
    enlazadas = _enlazadas(repo, agrupar_lineas(lineas))
    if not enlazadas:
        return
    try:
        verificacion = almacen.verificar_stock([l for l, _ in enlazadas])
    except AlmacenNoDisponibleError as e:
        logger.warning("No se pudo verificar stock en Almacén; se usa el stock local: %s", e)
        return
    except AlmacenRechazoError as e:
        logger.warning("Almacén rechazó la verificación de stock (%s): %s", e.codigo, e)
        return  # p. ej. producto desconocido allá: decide el stock local
    nombres = {l.ref: nombre for l, nombre in enlazadas}
    for item in verificacion.items:
        if not item.alcanza:
            nombre = nombres.get(item.ref, item.ref)
            raise InsufficientStockError(
                nombre,
                f"Stock insuficiente en Almacén para: {nombre} "
                f"(disponible {item.disponible}, solicitado {item.solicitado})",
            )


def _revertir_stock_local(repo: ProductoRepository, lineas: Iterable[LineaFactura]) -> None:
    """
    Reingresa el stock local de cada producto de la factura (compensación).
    Se usa cuando Almacén rechaza la venta después de que sp_CrearFactura
    ya descontó el stock local, para no dejar inconsistencia entre ambos lados.
    """
    for linea in agrupar_lineas(lineas):
        try:
            repo.ajustar_stock(linea.producto_id, linea.cantidad, "REVERSION_ALMACEN_STOCK")
        except Exception as e:  # noqa: BLE001
            logger.error("No se pudo revertir el stock local del producto %d: %s", linea.producto_id, e)


def registrar_venta_en_almacen(repo: ProductoRepository, almacen: AlmacenPort,
                               factura: Factura) -> ResultadoVentaAlmacen:
    if not almacen.configurado:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "Almacén no configurado")
    lineas = [LineaFactura(i.producto_id, i.cantidad) for i in factura.items]
    enlazadas = _enlazadas(repo, lineas)
    if not enlazadas:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "Ningún producto está enlazado a Almacén")

    # --- Doble verificación justo antes de descuento en Almacén ---
    try:
        verificar_stock_en_almacen(repo, almacen, lineas)
    except InsufficientStockError as e:
        # Ya no alcanza en Almacén: revertir stock local y abortar.
        _revertir_stock_local(repo, lineas)
        raise

    referencia = factura.numero_completo or f"FACT-{factura.id}"
    try:
        almacen.registrar_venta(referencia, [l for l, _ in enlazadas])
    except AlmacenNoDisponibleError as e:
        logger.warning("Venta %s no registrada en Almacén (pendiente): %s", referencia, e)
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.PENDIENTE, "Almacén no respondió; reintenta más tarde")
    except AlmacenRechazoError as e:
        # Almacén rechazó (p. ej. se agotó entre la verificación y el registro).
        # Revertir stock local para mantener consistencia.
        logger.error("Almacén rechazó la venta %s (%s): %s", referencia, e.codigo, e)
        _revertir_stock_local(repo, lineas)
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.RECHAZADA, f"{e.codigo}: {e}")
    donde = "el almacén simulado" if getattr(almacen, "simulado", False) else "Almacén"
    return ResultadoVentaAlmacen(EstadoVentaAlmacen.REGISTRADA, f"Stock descontado en {donde} ({referencia})")


def registrar_y_guardar(productos: ProductoRepository, almacen: AlmacenPort,
                        ventas: VentaAlmacenRepository, factura: Factura) -> RegistroVentaAlmacen:
    """
    Registra la venta en Almacén y guarda el resultado. Si ya estaba
    REGISTRADA no vuelve a llamar a Almacén (aunque allá también es idempotente).
    Si Almacén rechaza por stock insuficiente, se revierte el stock local,
    se guarda RECHAZADA en InvoiceAlmacen y se propaga InsufficientStockError
    para que el router devuelva 409.
    """
    actual = ventas.obtener(factura.id)
    if actual is not None and actual.estado == EstadoVentaAlmacen.REGISTRADA:
        return actual
    try:
        resultado = registrar_venta_en_almacen(productos, almacen, factura)
    except InsufficientStockError:
        # Almacén rechazó por stock insuficiente: el stock local ya se revirtió
        # dentro de registrar_venta_en_almacen. Guardamos RECHAZADA para
        # trazabilidad y propagamos para que el router devuelva 409.
        ventas.guardar(factura.id, EstadoVentaAlmacen.RECHAZADA,
                       "Stock insuficiente en Almacén; stock local revertido")
        raise
    return ventas.guardar(factura.id, resultado.estado, resultado.mensaje)