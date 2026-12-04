"""Persistencia de pagos (dbo.Pagos)."""
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.domain.entities.pago import Pago as PagoEntidad
from app.domain.ports.pago_port import PagoRepository
from ..db.models import NotaCreditoDebito as ORMNota, Pago as ORMPago

_CERO = Decimal("0")


class SQLAlchemyPagoRepo(PagoRepository):
    def __init__(self, db: Session):
        self.db = db

    def crear(self, pago: PagoEntidad) -> PagoEntidad:
        fila = ORMPago(
            factura_id=pago.factura_id,
            proveedor=pago.proveedor,
            modo=pago.modo,
            metodo=pago.metodo,
            estado=pago.estado,
            monto=pago.monto,
            moneda=pago.moneda,
            referencia=pago.referencia,
            external_id=pago.external_id,
            cuotas=pago.cuotas or 1,
        )
        self.db.add(fila)
        self.db.commit()
        self.db.refresh(fila)
        return self._to_entity(fila)

    def get(self, pago_id: int) -> Optional[PagoEntidad]:
        fila = self.db.get(ORMPago, pago_id)
        return self._to_entity(fila) if fila else None

    def get_por_referencia(self, referencia: str) -> Optional[PagoEntidad]:
        fila = self.db.query(ORMPago).filter(ORMPago.referencia == referencia).first()
        return self._to_entity(fila) if fila else None

    def listar_por_factura(self, factura_id: int) -> List[PagoEntidad]:
        filas = (
            self.db.query(ORMPago)
            .filter(ORMPago.factura_id == factura_id)
            .order_by(ORMPago.id.desc())
            .all()
        )
        return [self._to_entity(f) for f in filas]

    def actualizar(self, pago_id: int, **campos) -> PagoEntidad:
        fila = self.db.get(ORMPago, pago_id)
        if fila is None:
            return None
        permitidos = {
            "estado", "external_id", "autorizacion", "marca", "ultimos4", "cuotas",
            "error_codigo", "error_mensaje", "payload", "metodo",
        }
        for nombre, valor in campos.items():
            if nombre in permitidos:
                setattr(fila, nombre, valor)
        self.db.commit()
        self.db.refresh(fila)
        return self._to_entity(fila)

    def total_pagado(self, factura_id: int) -> Decimal:
        total = (
            self.db.query(func.coalesce(func.sum(ORMPago.monto), 0))
            .filter(ORMPago.factura_id == factura_id, ORMPago.estado == "APROBADO")
            .scalar()
        )
        return Decimal(total or 0)

    def total_notas(self, factura_id: int, tipo: str) -> Decimal:
        total = (
            self.db.query(func.coalesce(func.sum(ORMNota.total), 0))
            .filter(
                ORMNota.factura_id == factura_id,
                ORMNota.tipo == tipo,
                ORMNota.estado != "ANULADA",
            )
            .scalar()
        )
        return Decimal(total or 0)

    @staticmethod
    def _to_entity(f: ORMPago) -> PagoEntidad:
        return PagoEntidad(
            id=f.id,
            factura_id=f.factura_id,
            monto=f.monto,
            moneda=f.moneda,
            metodo=f.metodo,
            estado=f.estado,
            proveedor=f.proveedor,
            modo=f.modo,
            referencia=f.referencia,
            external_id=f.external_id,
            autorizacion=f.autorizacion,
            marca=f.marca,
            ultimos4=f.ultimos4,
            cuotas=f.cuotas or 1,
            error_codigo=f.error_codigo,
            error_mensaje=f.error_mensaje,
            creado_en=f.creado_en,
            actualizado_en=f.actualizado_en,
        )
