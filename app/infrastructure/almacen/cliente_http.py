"""
Adaptador HTTP del servicio de Almacén (D:\\Proyectos\\almacen-api).

Con ALMACEN_URL = {base}/integracion (p. ej. http://localhost:8001/integracion):
    GET  /productos?solo_activos=false  -> [{ref|id, sku, descripcion|nombre, precio,
                                            gravado_igv, producto_igv_rate, isc_rate,
                                            icbper_unit, activo, stock, stock_ventas}]
    POST /stock/verificar  {items:[{ref,cantidad}]} -> {alcanza, items:[{ref, solicitado, disponible, alcanza}]}
    POST /ventas           {referencia, items:[{ref,cantidad}]} -> 201 (idempotente por referencia)
    POST /ventas/{ref}/devoluciones {nota, items:[{ref,cantidad}]} -> 201 (idempotente por nota)
Autenticación: header X-API-Key = ALMACEN_API_KEY.
Errores: {"detail": {"code", "message"}}.
"""
import logging
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import httpx

from app.domain.entities.almacen import (
    DisponibilidadAlmacen,
    LineaAlmacen,
    ProductoAlmacen,
    VerificacionStock,
)
from app.domain.ports.almacen_port import AlmacenNoDisponibleError, AlmacenPort, AlmacenRechazoError

logger = logging.getLogger(__name__)


def _primero(d: dict, *claves):
    for k in claves:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _decimal(valor, nombre: str) -> Decimal | None:
    if valor in (None, ""):
        return None
    try:
        return Decimal(str(valor))
    except InvalidOperation:
        raise ValueError(f"{nombre} inválido")


def _a_producto(d: dict) -> ProductoAlmacen:
    ref = _primero(d, "ref", "id", "codigo_almacen")
    codigo = _primero(d, "sku", "codigo")
    descripcion = _primero(d, "descripcion", "nombre", "name")
    if ref is None or codigo is None or descripcion is None:
        raise ValueError("faltan ref, sku o descripcion")
    precio = _decimal(_primero(d, "precio", "price"), "precio") or Decimal("0")
    # Lo vendible es el stock del almacén de ventas; si no viene, el total.
    stock = int(_primero(d, "stock_ventas", "stock") or 0)
    gravado = d.get("gravado_igv")
    return ProductoAlmacen(
        ref=str(ref)[:100],
        codigo=str(codigo).strip()[:50],
        descripcion=str(descripcion).strip()[:150],
        precio=precio.quantize(Decimal("0.01")),
        stock=max(stock, 0),
        activo=bool(d.get("activo", True)),
        gravado_igv=None if gravado is None else bool(gravado),
        producto_igv_rate=_decimal(d.get("producto_igv_rate"), "producto_igv_rate"),
        isc_rate=_decimal(d.get("isc_rate"), "isc_rate"),
        icbper_unit=_decimal(d.get("icbper_unit"), "icbper_unit"),
    )


def _error(r: httpx.Response) -> tuple[str, str]:
    try:
        detalle = r.json().get("detail")
    except ValueError:
        detalle = None
    if isinstance(detalle, dict):
        return str(detalle.get("code", r.status_code)), str(detalle.get("message", ""))
    return str(r.status_code), r.text[:300]


class AlmacenNoConfigurado(AlmacenPort):
    configurado = False

    def listar_productos(self):
        raise AlmacenNoDisponibleError("ALMACEN_URL no está configurada")

    def verificar_stock(self, lineas):
        raise AlmacenNoDisponibleError("ALMACEN_URL no está configurada")

    def registrar_venta(self, referencia, lineas):
        raise AlmacenNoDisponibleError("ALMACEN_URL no está configurada")

    def anular_venta(self, referencia):
        raise AlmacenNoDisponibleError("ALMACEN_URL no está configurada")

    def devolver_venta(self, referencia, nota, lineas):
        raise AlmacenNoDisponibleError("ALMACEN_URL no está configurada")


class AlmacenHttp(AlmacenPort):
    configurado = True

    def __init__(self, url: str, api_key: str | None = None, timeout: float = 3.0,
                 transport: httpx.BaseTransport | None = None):
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport  # para tests

    def _pedir(self, metodo: str, ruta: str, **kwargs) -> httpx.Response:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as cliente:
                r = cliente.request(metodo, f"{self.url}{ruta}", headers=headers, **kwargs)
        except httpx.HTTPError as e:
            raise AlmacenNoDisponibleError(f"Almacén no disponible: {type(e).__name__}: {e}") from e
        if r.status_code >= 500 or r.status_code in (401, 403):
            # Caída o credenciales mal configuradas: no es culpa del comprobante.
            codigo, mensaje = _error(r)
            raise AlmacenNoDisponibleError(f"Almacén respondió {r.status_code} ({codigo}): {mensaje}")
        if r.status_code >= 400:
            codigo, mensaje = _error(r)
            raise AlmacenRechazoError(codigo, mensaje or f"Almacén respondió {r.status_code}")
        return r

    def listar_productos(self):
        r = self._pedir("GET", "/productos", params={"solo_activos": "false"})
        try:
            datos = r.json()
        except ValueError as e:
            raise AlmacenNoDisponibleError("Almacén respondió algo que no es JSON") from e
        if isinstance(datos, dict):
            datos = datos.get("items", datos.get("data"))
        if not isinstance(datos, list):
            raise AlmacenNoDisponibleError("Respuesta de Almacén con formato inesperado (se esperaba una lista)")

        productos, descartados = [], 0
        for item in datos:
            try:
                productos.append(_a_producto(item))
            except (ValueError, TypeError, AttributeError) as e:
                descartados += 1
                logger.warning("Producto de Almacén descartado (%s): %r", e, item)
        if descartados:
            logger.warning("Se descartaron %d productos inválidos de Almacén", descartados)
        return productos

    def verificar_stock(self, lineas):
        r = self._pedir("POST", "/stock/verificar",
                        json={"items": [{"ref": l.ref, "cantidad": l.cantidad} for l in lineas]})
        try:
            items = r.json()["items"]
            return VerificacionStock([
                DisponibilidadAlmacen(ref=str(i["ref"]), solicitado=int(i["solicitado"]), disponible=int(i["disponible"]))
                for i in items
            ])
        except (ValueError, KeyError, TypeError) as e:
            raise AlmacenNoDisponibleError("Respuesta de verificación de stock inválida") from e

    def registrar_venta(self, referencia, lineas):
        self._pedir("POST", "/ventas", json={
            "referencia": referencia,
            "items": [{"ref": l.ref, "cantidad": l.cantidad} for l in lineas],
        })

    def anular_venta(self, referencia):
        self._pedir("POST", f"/ventas/{quote(referencia, safe='')}/anular")

    def devolver_venta(self, referencia, nota, lineas):
        self._pedir("POST", f"/ventas/{quote(referencia, safe='')}/devoluciones", json={
            "nota": nota,
            "items": [{"ref": l.ref, "cantidad": l.cantidad} for l in lineas],
        })
