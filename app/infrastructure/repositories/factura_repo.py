"""
MIGRADO: antes este repositorio reimplementaba en Python toda la lógica
que ya vive en dbo.sp_CrearFactura (validar stock, calcular impuestos,
generar serie/correlativo, descontar stock, registrar movimiento) contra
un esquema en español que ni siquiera es el que existe en SQL Server.

Ahora el repositorio solo arma el Table-Valued Parameter (dbo.InvoiceItemType)
y llama al SP real. Toda la lógica de negocio vuelve a vivir en un único
lugar: el stored procedure.

Cómo se leen los OUTPUT del SP:
pyodbc no expone bien los parámetros OUTPUT de un `{CALL ...}` cuando se
mezclan con un Table-Valued Parameter, así que en vez de eso declaramos
variables locales en el mismo batch y las devolvemos con un SELECT final.
Esto no requiere modificar sp_CrearFactura_fixed.sql.
"""
from typing import List, Optional

from sqlalchemy.orm import Session

from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import FacturaItem
from app.domain.exceptions import (
    EmptyItemsError,
    ClienteNotFoundError,
    ProductoNotFoundError,
    InsufficientStockError,
    DomainError,
)
from app.domain.ports.factura_port import FacturaRepository
from ..db.models import Factura as ORMFactura

_ERROR_POR_CODE = {
    "EMPTY_ITEMS": EmptyItemsError,
    "CUSTOMER_NOT_FOUND": ClienteNotFoundError,
    "INSUFFICIENT_STOCK": InsufficientStockError,
}

_SP_CALL_SQL = """
DECLARE @OutInvoiceId INT, @OutResultCode VARCHAR(20), @OutResultMessage VARCHAR(200);

EXEC dbo.sp_CrearFactura
    @CustomerId = ?,
    @Items = ?,
    @InvoiceId = @OutInvoiceId OUTPUT,
    @ResultCode = @OutResultCode OUTPUT,
    @ResultMessage = @OutResultMessage OUTPUT;

SELECT @OutInvoiceId AS InvoiceId, @OutResultCode AS ResultCode, @OutResultMessage AS ResultMessage;
"""


class SQLAlchemyFacturaRepo(FacturaRepository):
    def __init__(self, db: Session):
        self.db = db

    def create_factura(
        self,
        cliente_id: int,
        items: List[dict],
        tipo_comprobante: str = "FACTURA",
        notas: Optional[str] = None,
    ) -> Factura:
        # notas: sp_CrearFactura no tiene un parámetro para esto todavía.
        # dbo.Invoices tampoco tiene columna "Notas". Se ignora por ahora;
        # si lo necesitas, hay que agregar la columna + el parámetro al SP.
        if not items:
            raise EmptyItemsError("La factura debe tener al menos un producto")

        # TVP dbo.InvoiceItemType(ProductId INT, Quantity INT) — el orden
        # de la tupla debe respetar exactamente el orden de columnas del TYPE.
        tvp_rows = [(it["producto_id"], it["cantidad"]) for it in items]

        raw_conn = self.db.connection().connection  # conexión pyodbc cruda
        cursor = raw_conn.cursor()
        try:
            cursor.execute(_SP_CALL_SQL, cliente_id, tvp_rows)
            row = cursor.fetchone()
            raw_conn.commit()
        except Exception:
            raw_conn.rollback()
            raise

        invoice_id, result_code, result_message = row.InvoiceId, row.ResultCode, row.ResultMessage

        if result_code != "OK":
            error_cls = _ERROR_POR_CODE.get(result_code, DomainError)
            if error_cls is InsufficientStockError:
                # el SP ya arma "Stock insuficiente para: X" en result_message
                nombre_producto = result_message.split(":", 1)[-1].strip()
                raise InsufficientStockError(nombre_producto)
            raise error_cls(result_message)

        return self.get(invoice_id)

    def get(self, factura_id: int) -> Optional[Factura]:
        o = self.db.query(ORMFactura).filter(ORMFactura.id == factura_id).first()
        return self._to_entity(o) if o else None

    @staticmethod
    def _to_entity(o: ORMFactura) -> Factura:
        # dbo.Invoices solo guarda el número completo (p.ej. "F001-00000008")
        # en InvoiceNumber; el dominio separa serie + numero, así que
        # reconstruimos "numero" quitando el prefijo "<Serie>-".
        numero_completo = o.numero_completo  # columna InvoiceNumber
        numero = numero_completo
        if o.serie and numero_completo and numero_completo.startswith(f"{o.serie}-"):
            numero = numero_completo[len(o.serie) + 1:]

        items = [
            FacturaItem(
                producto_id=i.producto_id,
                cantidad=i.cantidad,
                precio_unitario=i.precio_unitario,
                importe=i.importe,
                igv=i.igv,
                isc=i.isc,
                icbper=i.icbper,
            )
            for i in o.items
        ]
        return Factura(
            id=o.id,
            cliente_id=o.cliente_id,
            fecha=o.fecha,
            moneda=o.moneda,
            tipo_comprobante=o.tipo_comprobante,
            serie=o.serie,
            numero=numero,
            estado=o.estado,
            subtotal=o.subtotal,
            igv=o.igv,
            isc=o.isc,
            icbper=o.icbper,
            total=o.total,
            items=items,
            notas=None,
        )
