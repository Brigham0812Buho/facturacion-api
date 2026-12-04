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
from app.domain.entities.nota import MOTIVOS_CREDITO_DEVOLUCION, TIPO_CREDITO, Nota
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
                               factura: Factura, *, verificar_antes: bool = True) -> ResultadoVentaAlmacen:
    """
    `verificar_antes` solo en el primer intento. En un reintento (venta PENDIENTE)
    Almacén pudo haber registrado ya la venta aunque la respuesta no llegara: la
    verificación vería su propio descuento, daría «no alcanza» y revertiría el stock
    local de una venta hecha. Se llama directo a registrar, que es idempotente por
    referencia en Almacén.
    """
    if not almacen.configurado:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "Almacén no configurado")
    lineas = [LineaFactura(i.producto_id, i.cantidad) for i in factura.items]
    enlazadas = _enlazadas(repo, lineas)
    if not enlazadas:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "Ningún producto está enlazado a Almacén")

    # --- Doble verificación justo antes de descuento en Almacén ---
    if verificar_antes:
        try:
            verificar_stock_en_almacen(repo, almacen, lineas)
        except InsufficientStockError:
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
    Registra la venta en Almacén y guarda el resultado. Seguro de repetir:

    - REGISTRADA o RECHAZADA son finales: se devuelven sin llamar a Almacén. En
      RECHAZADA el stock local ya se revirtió una vez; reintentar lo revertiría otra.
    - PENDIENTE se reintenta sin la verificación previa (ver registrar_venta_en_almacen).
    - Si Almacén rechaza por stock, se revierte el stock local, se guarda RECHAZADA
      y se devuelve ese registro. No se lanza error: la factura ya existe y está
      numerada; un 409 haría creer al cliente que no se emitió y la repetiría.
    """
    actual = ventas.obtener(factura.id)
    if actual is not None and actual.estado in (EstadoVentaAlmacen.REGISTRADA, EstadoVentaAlmacen.RECHAZADA):
        return actual
    try:
        resultado = registrar_venta_en_almacen(productos, almacen, factura, verificar_antes=actual is None)
    except InsufficientStockError as e:
        # El stock local ya se revirtió dentro de registrar_venta_en_almacen.
        return ventas.guardar(factura.id, EstadoVentaAlmacen.RECHAZADA,
                              f"{e}; stock local revertido")
    return ventas.guardar(factura.id, resultado.estado, resultado.mensaje)


# ---------------------------------------------------------------- notas de crédito
def devolver_en_almacen(productos: ProductoRepository, almacen: AlmacenPort,
                        ventas: VentaAlmacenRepository, factura: Factura, nota: Nota) -> ResultadoVentaAlmacen:
    """
    Reingresa en Almacén lo que devuelve una nota de crédito. Solo si la venta quedó
    REGISTRADA allá; es idempotente por nota (Almacén no reingresa dos veces la misma),
    así que se puede reintentar con POST /notas/{id}/devolver-almacen.
    """
    if not almacen.configurado:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "Almacén no configurado")
    registro = ventas.obtener(factura.id)
    if registro is None or registro.estado in (EstadoVentaAlmacen.NO_APLICA, EstadoVentaAlmacen.RECHAZADA):
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "La venta no descontó stock en Almacén")
    if registro.estado != EstadoVentaAlmacen.REGISTRADA:
        return ResultadoVentaAlmacen(
            EstadoVentaAlmacen.PENDIENTE,
            "La venta aún no se registró en Almacén; regístrala y luego reintenta la devolución",
        )
    enlazadas = _enlazadas(productos, _lineas_devueltas(nota))
    if not enlazadas:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "Ningún producto devuelto está enlazado a Almacén")
    referencia = factura.numero_completo or f"FACT-{factura.id}"
    numero_nota = f"{nota.serie}-{nota.numero}"
    try:
        almacen.devolver_venta(referencia, numero_nota, [l for l, _ in enlazadas])
    except AlmacenNoDisponibleError as e:
        logger.warning("Devolución %s no registrada en Almacén (pendiente): %s", numero_nota, e)
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.PENDIENTE, "Almacén no respondió; reintenta la devolución")
    except AlmacenRechazoError as e:
        logger.error("Almacén rechazó la devolución %s (%s): %s", numero_nota, e.codigo, e)
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.RECHAZADA, f"{e.codigo}: {e}")
    return ResultadoVentaAlmacen(EstadoVentaAlmacen.REGISTRADA, f"Stock reingresado en Almacén ({numero_nota})")


def devolver_stock_por_nota(productos: ProductoRepository, almacen: AlmacenPort,
                            ventas: VentaAlmacenRepository, factura: Factura, nota: Nota) -> ResultadoVentaAlmacen:
    """
    Devuelve al stock lo que acredita una nota de crédito por anulación o devolución
    (motivos 01, 02, 06 y 07): primero el stock local, luego Almacén. Las notas por
    monto (descuentos, ajustes) no mueven stock. Si la venta quedó RECHAZADA en
    Almacén el stock local ya se había revertido entonces, y no se vuelve a sumar.
    """
    if nota.tipo != TIPO_CREDITO or nota.motivo_codigo not in MOTIVOS_CREDITO_DEVOLUCION:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "La nota no devuelve mercadería")
    lineas = _lineas_devueltas(nota)
    if not lineas:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA, "La nota no tiene productos")
    registro = ventas.obtener(factura.id)
    if registro is not None and registro.estado == EstadoVentaAlmacen.RECHAZADA:
        return ResultadoVentaAlmacen(EstadoVentaAlmacen.NO_APLICA,
                                     "La venta no descontó stock (Almacén la rechazó); no hay nada que devolver")
    numero_nota = f"{nota.serie}-{nota.numero}"
    for linea in agrupar_lineas(lineas):
        productos.ajustar_stock(linea.producto_id, linea.cantidad, f"NOTA_CREDITO {numero_nota}")
    return devolver_en_almacen(productos, almacen, ventas, factura, nota)


def _lineas_devueltas(nota: Nota) -> List[LineaFactura]:
    return [LineaFactura(l.producto_id, l.cantidad) for l in nota.lineas if l.producto_id is not None]