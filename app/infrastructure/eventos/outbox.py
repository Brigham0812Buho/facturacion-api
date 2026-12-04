"""Registro de eventos de dominio en dbo.OutboxEvents.

`registrar` solo agrega la fila a la sesión: el llamador decide cuándo hacer
`commit`, de modo que el evento y el cambio de negocio viajen juntos.
"""
import json
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.infrastructure.db.models import OutboxEvento


def _ahora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def registrar(
    db: Session,
    *,
    tipo: str,
    agregado_tipo: str,
    agregado_id: int | str,
    datos: dict,
    correlation_id: str | None = None,
) -> OutboxEvento:
    if correlation_id is None:
        try:
            from app.observabilidad import get_correlation_id

            correlation_id = get_correlation_id() or None
        except Exception:  # noqa: BLE001 (observabilidad opcional)
            correlation_id = None

    evento = OutboxEvento(
        id=str(uuid4()),
        ocurrido_en=_ahora(),
        agregado_tipo=agregado_tipo,
        agregado_id=str(agregado_id),
        tipo=tipo,
        payload=json.dumps(datos, ensure_ascii=False, default=str),
        correlation_id=correlation_id,
    )
    db.add(evento)
    return evento
