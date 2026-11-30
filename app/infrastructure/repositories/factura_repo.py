"""
El repositorio solo arma el Table-Valued Parameter (dbo.InvoiceItemType)
y llama a dbo.sp_CrearFactura. Toda la lógica de negocio (validar stock,
calcular impuestos, generar serie/correlativo, descontar stock, registrar
movimiento) vive en un único lugar: el stored procedure.

Cómo se leen los OUTPUT del SP:
pyodbc no expone bien los parámetros OUTPUT de un `{CALL ...}` cuando se
mezclan con un Table-Valued Parameter, así que declaramos variables
locales en el mismo batch y las devolvemos con un SELECT final.

Transacciones:
el SP abre, confirma y revierte su propia transacción. Por eso se ejecuta
en una conexión en AUTOCOMMIT: con autocommit apagado (lo normal en
SQLAlchemy/pyodbc) el driver ya tiene una transacción implícita abierta,
la del SP queda anidada, y un ROLLBACK interno (stock insuficiente, etc.)
deja @@TRANCOUNT desbalanceado (error 266) en lugar de devolver el código.
"""
import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import FacturaItem, LineaFactura
from app.domain.exceptions import (
    CantidadInvalidaError,
    ClienteNotFoundError,
    ComprobanteNoPermitidoError,
    DomainError,
    EmptyItemsError,
    InsufficientStockError,
    ProductoInactivoError,
    ProductoNotFoundError,
    TipoComprobanteInvalidoError,
)
from app.domain.ports.factura_port import FacturaRepository
from ..db.models import Factura as ORMFactura

logger = logging.getLogger(__name__)

_ERROR_POR_CODE: dict[str, type[DomainError]] = {
    cls.code: cls
    for cls in (
        EmptyItemsError,
        CantidadInvalidaError,
        TipoComprobanteInvalidoError,
        ComprobanteNoPermitidoError,
        ClienteNotFoundError,
        ProductoNotFoundError,
        ProductoInactivoError,
        InsufficientStockError,
    )
}

_SP_CALL_SQL = """
SET NOCOUNT ON;
DECLARE @OutInvoiceId INT, @OutResultCode VARCHAR(30), @OutResultMessage VARCHAR(400);

EXEC dbo.sp_CrearFactura
    @CustomerId = ?,
    @Items = ?,
    @InvoiceType = ?,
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
        items: List[LineaFactura],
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
        tvp_rows = [(it.producto_id, it.cantidad) for it in items]

        engine = self.db.get_bind()
        with engine.connect() as conn:
            conn.execution_options(isolation_level="AUTOCOMMIT")
            cursor = conn.connection.cursor()  # cursor pyodbc crudo (TVP)
            try:
                cursor.execute(_SP_CALL_SQL, cliente_id, tvp_rows, tipo_comprobante)
                row = cursor.fetchone()
            finally:
                cursor.close()

        if row is None:
            raise DomainError("sp_CrearFactura no devolvió resultado")

        invoice_id, result_code, result_message = row.InvoiceId, row.ResultCode, row.ResultMessage

        if result_code != "OK":
            error_cls = _ERROR_POR_CODE.get(result_code)
            if error_cls is None:
                # 'ERROR' u otro código inesperado: el detalle va al log, no al cliente.
                logger.error("sp_CrearFactura falló (%s): %s", result_code, result_message)
                raise DomainError(result_message or "Error interno al crear la factura")
            if error_cls is InsufficientStockError:
                # el SP arma "Stock insuficiente para: X" en result_message
                nombre_producto = (result_message or "").split(":", 1)[-1].strip()
                raise InsufficientStockError(nombre_producto)
            raise error_cls(result_message)

        factura = self.get(invoice_id)
        if factura is None:
            raise DomainError(f"La factura {invoice_id} se creó pero no se pudo leer")
        return factura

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
