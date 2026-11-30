"""
Almacén SIMULADO en memoria (solo desarrollo y demos).

Implementa el mismo AlmacenPort que AlmacenHttp, con el catálogo demo que
usan almacen-api/almacen-web (mismos códigos), así que la app se ve igual
con o sin el servicio de Almacén:
- listar_productos: catálogo demo (incluye datos tributarios).
- verificar_stock / registrar_venta: stock del "almacén de ventas"; la venta
  es todo-o-nada e idempotente por referencia, igual que almacen-api.

El estado vive en la memoria del proceso: se reinicia al reiniciar la API.
"""
import threading
from decimal import Decimal

from app.domain.entities.almacen import DisponibilidadAlmacen, ProductoAlmacen, VerificacionStock
from app.domain.ports.almacen_port import AlmacenPort, AlmacenRechazoError

# (código, nombre, precio sin IGV, stock en el almacén de ventas)
# Mismos productos que almacen-web/src/mock/seed.ts; BEB-004, LIM-001 y SNK-001
# quedan bajo su stock mínimo, como en la demo del almacén.
CATALOGO_DEMO: tuple[tuple[str, str, str, int], ...] = (
    ("BEB-001", "Agua mineral 625 ml", "1.50", 120),
    ("BEB-002", "Gaseosa 1.5 L", "6.50", 90),
    ("BEB-003", "Jugo de durazno 1 L", "5.20", 60),
    ("BEB-004", "Café molido 250 g", "14.90", 1),
    ("ABA-001", "Arroz extra 5 kg", "24.90", 75),
    ("ABA-002", "Aceite vegetal 1 L", "10.50", 90),
    ("ABA-003", "Azúcar rubia 1 kg", "4.20", 123),
    ("ABA-004", "Fideos spaghetti 500 g", "3.80", 105),
    ("ABA-005", "Leche evaporada 400 g", "4.10", 144),
    ("LIM-001", "Detergente 2 kg", "22.50", 1),
    ("LIM-002", "Lejía 1 L", "3.90", 60),
    ("PER-001", "Jabón de tocador x3", "7.90", 45),
    ("PER-002", "Papel higiénico x4", "6.90", 72),
    ("SNK-001", "Papas fritas 150 g", "5.50", 1),
    ("SNK-002", "Galletas de soda x6", "3.50", 90),
)


class AlmacenMemoria(AlmacenPort):
    configurado = True
    simulado = True

    def __init__(self):
        self._lock = threading.Lock()
        self._stock = {codigo: stock for codigo, _, _, stock in CATALOGO_DEMO}
        self._ventas: dict[str, list[tuple[str, int]]] = {}

    def listar_productos(self):
        with self._lock:
            return [
                ProductoAlmacen(
                    ref=codigo, codigo=codigo, descripcion=nombre, precio=Decimal(precio),
                    stock=self._stock[codigo], activo=True, gravado_igv=True,
                    producto_igv_rate=None, isc_rate=Decimal("0"), icbper_unit=Decimal("0"),
                )
                for codigo, nombre, precio, _ in CATALOGO_DEMO
            ]

    def verificar_stock(self, lineas):
        with self._lock:
            return VerificacionStock([
                DisponibilidadAlmacen(ref=l.ref, solicitado=l.cantidad, disponible=self._stock.get(l.ref, 0))
                for l in lineas
            ])

    def registrar_venta(self, referencia, lineas):
        with self._lock:
            if referencia in self._ventas:  # idempotente
                return
            for l in lineas:
                if l.ref not in self._stock:
                    raise AlmacenRechazoError("NOT_FOUND", f"Producto {l.ref} no existe en el almacén simulado")
                if self._stock[l.ref] < l.cantidad:
                    raise AlmacenRechazoError(
                        "INSUFFICIENT_STOCK",
                        f"Stock insuficiente en el almacén simulado para {l.ref} "
                        f"(disponible {self._stock[l.ref]}, solicitado {l.cantidad})",
                    )
            for l in lineas:  # todo o nada: se descuenta solo si alcanzó para todas
                self._stock[l.ref] -= l.cantidad
            self._ventas[referencia] = [(l.ref, l.cantidad) for l in lineas]

    def anular_venta(self, referencia: str) -> None:
        """Reingresa el stock de una venta (idempotente). Aún no lo usa Facturación."""
        with self._lock:
            for ref, cantidad in self._ventas.pop(referencia, []):
                self._stock[ref] += cantidad


_INSTANCIA: AlmacenMemoria | None = None
_INSTANCIA_LOCK = threading.Lock()


def almacen_simulado() -> AlmacenMemoria:
    """Instancia única por proceso (el stock simulado se comparte entre peticiones)."""
    global _INSTANCIA
    with _INSTANCIA_LOCK:
        if _INSTANCIA is None:
            _INSTANCIA = AlmacenMemoria()
        return _INSTANCIA
