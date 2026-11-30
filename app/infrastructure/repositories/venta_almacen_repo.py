from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.domain.entities.almacen import RegistroVentaAlmacen
from app.domain.ports.almacen_port import VentaAlmacenRepository
from ..db.models import FacturaAlmacen


class SQLAlchemyVentaAlmacenRepo(VentaAlmacenRepository):
    def __init__(self, db: Session):
        self.db = db

    def obtener(self, factura_id: int):
        r = self.db.get(FacturaAlmacen, factura_id)
        return self._to_entity(r) if r else None

    def guardar(self, factura_id: int, estado: str, mensaje: str | None):
        r = self.db.get(FacturaAlmacen, factura_id)
        if r is None:
            r = FacturaAlmacen(factura_id=factura_id, intentos=0)
            self.db.add(r)
        r.estado = estado
        r.mensaje = (mensaje or "")[:500] or None
        r.intentos = (r.intentos or 0) + 1
        r.ultimo_intento = datetime.now(timezone.utc).replace(tzinfo=None)  # UTC, como el resto
        self.db.commit()
        self.db.refresh(r)
        return self._to_entity(r)

    @staticmethod
    def _to_entity(r: FacturaAlmacen) -> RegistroVentaAlmacen:
        return RegistroVentaAlmacen(
            factura_id=r.factura_id, estado=r.estado, mensaje=r.mensaje,
            intentos=r.intentos or 0, ultimo_intento=r.ultimo_intento,
        )
