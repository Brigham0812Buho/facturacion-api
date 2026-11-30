"""
Adaptador HTTP del servicio de Almacén.

Contrato provisional (el servicio aún no existe; ver README):
    GET {ALMACEN_URL}/productos      header X-API-Key: {ALMACEN_API_KEY} (opcional)
    200 -> [ {"id": "A-1", "sku": "SKU-001", "nombre": "Cuaderno", "precio": 8.5,
              "stock": 40, "activo": true}, ... ]
También acepta {"items": [...]} o {"data": [...]}, y los alias
ref/codigo/descripcion para id/sku/nombre.
"""
import logging
from decimal import Decimal, InvalidOperation

import httpx

from app.domain.entities.almacen import ProductoAlmacen
from app.domain.ports.almacen_port import AlmacenNoDisponibleError, AlmacenPort

logger = logging.getLogger(__name__)


def _primero(d: dict, *claves):
    for k in claves:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _a_producto(d: dict) -> ProductoAlmacen:
    ref = _primero(d, "id", "ref", "productoId", "producto_id")
    codigo = _primero(d, "sku", "codigo", "code")
    descripcion = _primero(d, "nombre", "descripcion", "name", "description")
    if ref is None or codigo is None or descripcion is None:
        raise ValueError("faltan id, sku o nombre")
    try:
        precio = Decimal(str(_primero(d, "precio", "price", "precioUnitario") or 0)).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError("precio inválido")
    stock = int(_primero(d, "stock", "cantidad", "existencias") or 0)
    activo = d.get("activo", d.get("active", True))
    return ProductoAlmacen(
        ref=str(ref)[:100],
        codigo=str(codigo).strip()[:50],
        descripcion=str(descripcion).strip()[:150],
        precio=precio,
        stock=max(stock, 0),
        activo=bool(activo),
    )


class AlmacenNoConfigurado(AlmacenPort):
    configurado = False

    def listar_productos(self):
        raise AlmacenNoDisponibleError("ALMACEN_URL no está configurada")


class AlmacenHttp(AlmacenPort):
    configurado = True

    def __init__(self, url: str, api_key: str | None = None, timeout: float = 3.0,
                 transport: httpx.BaseTransport | None = None):
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport  # para tests

    def listar_productos(self):
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as cliente:
                r = cliente.get(f"{self.url}/productos", headers=headers)
            r.raise_for_status()
            datos = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise AlmacenNoDisponibleError(f"Almacén no disponible: {type(e).__name__}: {e}") from e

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
