from dataclasses import dataclass
from decimal import Decimal


@dataclass
class Producto:
    id: int | None
    codigo: str
    descripcion: str
    precio: Decimal
    # Stock LOCAL, solo para poder facturar hoy. Cuando exista el sistema
    # de almacenes en Java, este campo dejará de ser la fuente de verdad:
    # se sincronizará (o se consultará en vivo) contra `almacen_producto_ref`.
    stock: int = 0
    activo: int = 1  # 1 = sí, 0 = no (equivalente a p.IsActive del SP)

    # Referencia externa al producto en el futuro módulo de Almacenes.
    # Por ahora queda vacía; sirve como "gancho" de integración: cuando el
    # producto se cree jalando datos de Almacenes, aquí se guarda su
    # id/código allá, para poder sincronizar stock/precio sin duplicar
    # el catálogo.
    almacen_producto_ref: str | None = None

    # --- Tributario (SUNAT) ---
    gravado_igv: int = 1
    # Override de IGV por producto, como FRACCIÓN (0.18 = 18%); None usa la tasa global.
    producto_igv_rate: Decimal | None = None
    isc_rate: Decimal = Decimal("0")  # PORCENTAJE 0-100 (10 = 10%)
    icbper_unit: Decimal = Decimal("0")  # monto fijo por unidad (bolsas plásticas)
    icbper_gravado: int = 1  # igual que gravado_igv pero para ICBPER
