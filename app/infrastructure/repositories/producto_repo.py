from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.entities.producto import Producto
from app.domain.exceptions import (
    InsufficientStockError,
    ProductoDuplicadoError,
    ProductoNotFoundError,
)
from app.domain.ports.producto_port import ProductoRepository
from ..db.models import Producto as ORMProducto, StockMovement

_CERO = Decimal("0")


class SQLAlchemyProductoRepo(ProductoRepository):
    def __init__(self, db: Session):
        self.db = db

    def create(self, producto: Producto) -> Producto:
        # dbo.Products no tiene una columna "icbper_gravado" separada; el
        # equivalente en el esquema real es icbper_unit = 0 cuando no aplica.
        icbper_unit = producto.icbper_unit if producto.icbper_gravado else _CERO

        o = ORMProducto(
            codigo=producto.codigo,
            descripcion=producto.descripcion,
            precio=producto.precio,
            stock=producto.stock,
            activo=bool(producto.activo),
            almacen_producto_ref=producto.almacen_producto_ref,
            gravado_igv=bool(producto.gravado_igv),
            producto_igv_rate=producto.producto_igv_rate,
            isc_rate=producto.isc_rate,
            icbper_unit=icbper_unit,
        )
        self.db.add(o)
        try:
            self.db.commit()
        except IntegrityError as e:
            # Alta concurrente con el mismo Sku (UNIQUE en dbo.Products).
            self.db.rollback()
            raise ProductoDuplicadoError(f"Ya existe un producto con código {producto.codigo}") from e
        self.db.refresh(o)
        return self._to_entity(o)

    def list(self):
        rows = self.db.query(ORMProducto).all()
        return [self._to_entity(r) for r in rows]

    def get(self, producto_id: int):
        r = self.db.query(ORMProducto).filter(ORMProducto.id == producto_id).first()
        return self._to_entity(r) if r else None

    def get_by_codigo(self, codigo: str):
        r = self.db.query(ORMProducto).filter(ORMProducto.codigo == codigo).first()
        return self._to_entity(r) if r else None

    def get_by_almacen_ref(self, ref: str):
        r = self.db.query(ORMProducto).filter(ORMProducto.almacen_producto_ref == ref).first()
        return self._to_entity(r) if r else None

    def actualizar_desde_almacen(self, producto: Producto, motivo_stock: str) -> Producto:
        r = self.db.query(ORMProducto).filter(ORMProducto.id == producto.id).with_for_update().first()
        if r is None:
            raise ProductoNotFoundError(f"Producto {producto.id} no encontrado")
        delta = producto.stock - r.stock
        r.almacen_producto_ref = producto.almacen_producto_ref
        r.descripcion = producto.descripcion
        r.precio = producto.precio
        r.stock = producto.stock
        r.activo = bool(producto.activo)
        r.gravado_igv = bool(producto.gravado_igv)
        r.producto_igv_rate = producto.producto_igv_rate
        r.isc_rate = producto.isc_rate
        r.icbper_unit = producto.icbper_unit if producto.icbper_gravado else _CERO
        if delta:
            self.db.add(StockMovement(producto_id=r.id, factura_id=None, cantidad_cambio=delta, motivo=motivo_stock))
        self.db.commit()
        self.db.refresh(r)
        return self._to_entity(r)

    def ajustar_stock(self, producto_id: int, delta: int, motivo: str) -> Producto:
        """
        Ajuste manual (ingreso de mercadería, merma, corrección) mientras no
        exista el módulo de Almacenes en Java. Cuando ese módulo exista, este
        método probablemente se reemplace por una sincronización desde allá
        en vez de un ajuste manual local.
        """
        r = (
            self.db.query(ORMProducto)
            .filter(ORMProducto.id == producto_id)
            .with_for_update()
            .first()
        )
        if not r:
            raise ProductoNotFoundError(f"Producto {producto_id} no encontrado")

        if r.stock + delta < 0:
            stock_actual, nombre = r.stock, r.descripcion
            self.db.rollback()  # libera el bloqueo de la fila
            raise InsufficientStockError(
                nombre,
                f"Stock insuficiente para: {nombre} (stock actual {stock_actual}, ajuste {delta})",
            )

        r.stock += delta
        self.db.add(StockMovement(
            producto_id=producto_id,
            factura_id=None,
            cantidad_cambio=delta,
            motivo=motivo,
        ))
        self.db.commit()
        self.db.refresh(r)
        return self._to_entity(r)

    @staticmethod
    def _to_entity(r: ORMProducto) -> Producto:
        return Producto(
            id=r.id,
            codigo=r.codigo,
            descripcion=r.descripcion,
            precio=r.precio,
            stock=r.stock,
            activo=int(bool(r.activo)),
            almacen_producto_ref=r.almacen_producto_ref,
            gravado_igv=int(bool(r.gravado_igv)),
            producto_igv_rate=r.producto_igv_rate,
            isc_rate=r.isc_rate if r.isc_rate is not None else _CERO,
            icbper_unit=r.icbper_unit if r.icbper_unit is not None else _CERO,
            icbper_gravado=int(bool(r.icbper_unit)),
        )
