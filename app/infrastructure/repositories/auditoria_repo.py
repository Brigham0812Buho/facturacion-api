"""Registro de auditoría (dbo.audit_log)."""
import json

from sqlalchemy.orm import Session

from app.domain.entities.usuario import Usuario
from ..db.models import Auditoria


def registrar(db: Session, *, tabla: str, registro_id: int, accion: str,
              usuario: Usuario | None = None, detalle: dict | str | None = None) -> None:
    if isinstance(detalle, (dict, list)):
        texto = json.dumps(detalle, ensure_ascii=False, default=str)[:4000]
    else:
        texto = (detalle or "")[:4000] or None
    db.add(Auditoria(
        tabla=tabla,
        registro_id=registro_id,
        accion=accion,
        usuario_id=usuario.id if usuario else None,
        detalle=texto,
    ))
    db.commit()
