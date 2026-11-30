from typing import Callable

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import LineaFactura
from app.domain.ports.factura_port import FacturaRepository
from app.domain.ports.sunat_port import ComprobanteSunatRepository, EnvioSunatPort, SuscripcionPort
from app.domain.services.factura_service import create_factura, get_factura
from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.factura_repo import SQLAlchemyFacturaRepo
from .schemas import FacturaCreate, FacturaOut
from .sunat import (
    enviar_sin_fallar,
    estado_o_pendiente,
    get_gateway_factory,
    get_sunat_repo,
    get_suscripcion,
)

router = APIRouter()


def get_factura_repo(db: Session = Depends(get_db)) -> FacturaRepository:
    return SQLAlchemyFacturaRepo(db)


def _out(factura: Factura, sunat_repo: ComprobanteSunatRepository) -> FacturaOut:
    out = FacturaOut.model_validate(factura)
    out.sunat = estado_o_pendiente(sunat_repo, factura.id)
    return out


@router.post("", response_model=FacturaOut, status_code=201)
def crear_factura(
    payload: FacturaCreate,
    repo: FacturaRepository = Depends(get_factura_repo),
    sunat_repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
    gateway_factory: Callable[[], EnvioSunatPort] = Depends(get_gateway_factory),
    suscripcion: SuscripcionPort = Depends(get_suscripcion),
):
    """
    Crea la factura y la envía a SUNAT según el modo configurado
    (simulación / beta / producción). Si el envío falla, la factura igual se
    crea y `sunat.estado` queda en PENDIENTE o ERROR para reenviarla con
    POST /facturas/{id}/enviar-sunat.

    Errores (detail.code): EMPTY_ITEMS / INVALID_QUANTITY (400),
    CUSTOMER_NOT_FOUND / PRODUCT_NOT_FOUND (404), INSUFFICIENT_STOCK /
    PRODUCT_INACTIVE (409), INVALID_CUSTOMER_DOC (422: FACTURA sin RUC).
    """
    factura = create_factura(
        repo,
        cliente_id=payload.cliente_id,
        items=[LineaFactura(producto_id=i.producto_id, cantidad=i.cantidad) for i in payload.items],
        tipo_comprobante=payload.tipo_comprobante,
        notas=payload.notas,
    )
    enviar_sin_fallar(factura.id, sunat_repo, gateway_factory, suscripcion)
    return _out(factura, sunat_repo)


@router.get("/{factura_id}", response_model=FacturaOut)
def obtener_factura(
    factura_id: int,
    repo: FacturaRepository = Depends(get_factura_repo),
    sunat_repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
):
    factura = get_factura(repo, factura_id)
    if not factura:
        raise HTTPException(status_code=404, detail="Factura no encontrada")
    return _out(factura, sunat_repo)
