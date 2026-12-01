"""
Reportes de ventas para el dashboard del gateway (erp-gateway, VENTAS_FUENTE=http).

"Hoy" y "mes" se cuentan en hora local (ZONA_UTC_OFFSET, por defecto Perú
UTC-5); dbo.Invoices.CreatedAt se guarda en UTC.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.infrastructure.db.database import get_db
from app.infrastructure.db.models import Factura
from .security import REPORTES_VER, requiere_permiso

router = APIRouter(prefix="/reportes", tags=["Reportes"])

# Estados que no cuentan como venta.
ESTADOS_EXCLUIDOS = ("VOID", "VOIDED", "CANCELLED", "CANCELED", "ANULADA", "ANULADO", "REJECTED", "DRAFT")


def _utc_naive(d: datetime) -> datetime:
    return d.astimezone(timezone.utc).replace(tzinfo=None)


def resumen_ventas(db: Session, ahora: datetime | None = None) -> dict:
    zona = timezone(timedelta(hours=config.ZONA_UTC_OFFSET))
    local = (ahora or datetime.now(timezone.utc)).astimezone(zona)
    dia = local.replace(hour=0, minute=0, second=0, microsecond=0)
    vigentes = Factura.estado.not_in(ESTADOS_EXCLUIDOS)

    def _agregado(desde: datetime) -> tuple[int, float]:
        n, total = db.execute(
            select(func.count(Factura.id), func.coalesce(func.sum(Factura.total), 0))
            .where(vigentes, Factura.fecha >= _utc_naive(desde))
        ).one()
        return int(n or 0), float(Decimal(str(total or 0)).quantize(Decimal("0.01")))

    hoy_n, hoy_total = _agregado(dia)
    mes_n, mes_total = _agregado(dia.replace(day=1))
    ultimos = db.scalars(select(Factura).order_by(Factura.id.desc()).limit(5))
    return {
        "hoy_comprobantes": hoy_n, "hoy_total": hoy_total, "mes_comprobantes": mes_n, "mes_total": mes_total,
        "ultimos": [{
            "id": f.id, "numero": f.numero_completo, "tipo": f.tipo_comprobante, "estado": f.estado,
            "moneda": f.moneda, "total": float(f.total or 0),
            "fecha": _utc_naive(f.fecha.replace(tzinfo=f.fecha.tzinfo or timezone.utc)).isoformat(timespec="seconds") + "Z"
            if f.fecha else None,
        } for f in ultimos],
    }


@router.get("/ventas-resumen")
def ventas_resumen(db: Session = Depends(get_db), _=Depends(requiere_permiso(REPORTES_VER))):
    """Comprobantes y total vendido hoy y en el mes (sin anulados) y los 5 últimos."""
    return resumen_ventas(db)
