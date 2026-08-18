from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.factura_repo import SQLAlchemyFacturaRepo
from app.domain.services.factura_service import create_factura, get_factura
from app.domain.exceptions import (
    EmptyItemsError,
    ClienteNotFoundError,
    ProductoNotFoundError,
    InsufficientStockError,
)
from .schemas import FacturaCreate, FacturaOut

router = APIRouter()

# Mapeo equivalente a los @ResultCode que devolvía sp_CrearFactura
_STATUS_POR_ERROR = {
    EmptyItemsError: 400,
    ClienteNotFoundError: 404,
    ProductoNotFoundError: 404,
    InsufficientStockError: 409,
}


@router.post("", response_model=FacturaOut, status_code=201)
def crear_factura(payload: FacturaCreate, db: Session = Depends(get_db)):
    repo = SQLAlchemyFacturaRepo(db)
    try:
        factura = create_factura(
            repo,
            cliente_id=payload.cliente_id,
            items=[item.model_dump() for item in payload.items],
            tipo_comprobante=payload.tipo_comprobante,
            notas=payload.notas,
        )
    except tuple(_STATUS_POR_ERROR.keys()) as e:
        status_code = _STATUS_POR_ERROR[type(e)]
        raise HTTPException(status_code=status_code, detail={"code": e.code, "message": str(e)})

    return FacturaOut(
        id=factura.id,
        cliente_id=factura.cliente_id,
        fecha=factura.fecha,
        moneda=factura.moneda,
        tipo_comprobante=factura.tipo_comprobante,
        serie=factura.serie,
        numero=factura.numero,
        numero_completo=factura.numero_completo,
        estado=factura.estado,
        subtotal=factura.subtotal,
        igv=factura.igv,
        isc=factura.isc,
        icbper=factura.icbper,
        total=factura.total,
        items=factura.items,
        notas=factura.notas,
    )


@router.get("/{factura_id}", response_model=FacturaOut)
def obtener_factura(factura_id: int, db: Session = Depends(get_db)):
    repo = SQLAlchemyFacturaRepo(db)
    factura = get_factura(repo, factura_id)
    if not factura:
        raise HTTPException(status_code=404, detail="Factura no encontrada")

    return FacturaOut(
        id=factura.id,
        cliente_id=factura.cliente_id,
        fecha=factura.fecha,
        moneda=factura.moneda,
        tipo_comprobante=factura.tipo_comprobante,
        serie=factura.serie,
        numero=factura.numero,
        numero_completo=factura.numero_completo,
        estado=factura.estado,
        subtotal=factura.subtotal,
        igv=factura.igv,
        isc=factura.isc,
        icbper=factura.icbper,
        total=factura.total,
        items=factura.items,
        notas=factura.notas,
    )
