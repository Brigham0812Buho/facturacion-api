from dataclasses import dataclass


@dataclass
class Producto:
    id: int | None
    codigo: str | None
    descripcion: str
    precio: float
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
    producto_igv_rate: float | None = None  # override de IGV por producto; si es None usa la tasa global
    isc_rate: float = 0.0  # porcentaje 0-100
    icbper_unit: float = 0.0  # monto fijo por unidad (bolsas plásticas)
    icbper_gravado: int = 1  # igual que gravado_igv pero para ICBPER
