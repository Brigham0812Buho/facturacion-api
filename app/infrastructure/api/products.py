from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.producto_repo import SQLAlchemyProductoRepo
from app.domain.services.producto_service import (
    create_producto, list_productos, get_producto, ajustar_stock,
)
from .schemas import ProductoCreate, ProductoOut, AjusteStock

router = APIRouter()


@router.post("", response_model=ProductoOut, status_code=201)
def crear_producto(payload: ProductoCreate, db: Session = Depends(get_db)):
    repo = SQLAlchemyProductoRepo(db)
    return create_producto(
        repo,
        codigo=payload.codigo,
        descripcion=payload.descripcion,
        precio=payload.precio,
        stock=payload.stock,
        gravado_igv=payload.gravado_igv,
        producto_igv_rate=payload.producto_igv_rate,
        isc_rate=payload.isc_rate,
        icbper_unit=payload.icbper_unit,
        icbper_gravado=payload.icbper_gravado,
        almacen_producto_ref=payload.almacen_producto_ref,
    )


@router.get("", response_model=list[ProductoOut])
def listar_productos(db: Session = Depends(get_db)):
    repo = SQLAlchemyProductoRepo(db)
    return list_productos(repo)


@router.get("/{producto_id}", response_model=ProductoOut)
def obtener_producto(producto_id: int, db: Session = Depends(get_db)):
    repo = SQLAlchemyProductoRepo(db)
    producto = get_producto(repo, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto


@router.post("/{producto_id}/ajustar-stock", response_model=ProductoOut)
def ajustar_stock_producto(producto_id: int, payload: AjusteStock, db: Session = Depends(get_db)):
    """
    Ajuste manual de stock (ingreso, merma, corrección) mientras no existe
    el módulo de Almacenes en Java. Cuando ese módulo esté listo, este
    endpoint debería quedar reservado a sincronización interna en vez de
    ajustes manuales desde el sistema de facturación.
    """
    repo = SQLAlchemyProductoRepo(db)
    try:
        return ajustar_stock(repo, producto_id, payload.delta, payload.motivo)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
