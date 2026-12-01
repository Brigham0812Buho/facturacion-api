from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app import config
from app.domain.ports.almacen_port import AlmacenPort
from app.domain.services.catalogo_service import listar_catalogo
from app.infrastructure.almacen.cliente_http import AlmacenHttp, AlmacenNoConfigurado
from app.infrastructure.almacen.memoria import almacen_simulado

from app.domain.ports.producto_port import ProductoRepository
from app.domain.services.producto_service import (
    ajustar_stock, create_producto, get_producto,
)
from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.producto_repo import SQLAlchemyProductoRepo
from .schemas import AjusteStock, ProductoCreate, ProductoOut
from .security import PRODUCTOS_EDITAR, PRODUCTOS_VER, requiere_permiso

router = APIRouter()


def get_producto_repo(db: Session = Depends(get_db)) -> ProductoRepository:
    return SQLAlchemyProductoRepo(db)


def get_almacen() -> AlmacenPort:
    if config.ALMACEN_MODO == "mock":
        return almacen_simulado()
    if config.ALMACEN_MODO == "http":
        return AlmacenHttp(config.ALMACEN_URL, config.ALMACEN_API_KEY, config.ALMACEN_TIMEOUT)
    return AlmacenNoConfigurado()


def get_almacen_respaldo() -> AlmacenPort | None:
    """Catálogo de respaldo cuando el Almacén real no responde (solo modo http)."""
    if config.ALMACEN_MODO == "http" and config.ALMACEN_RESPALDO == "mock":
        return almacen_simulado()
    return None


@router.post("", response_model=ProductoOut, status_code=201, dependencies=[Depends(requiere_permiso(PRODUCTOS_EDITAR))])
def crear_producto(payload: ProductoCreate, repo: ProductoRepository = Depends(get_producto_repo)):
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


@router.get("", response_model=list[ProductoOut], dependencies=[Depends(requiere_permiso(PRODUCTOS_VER))])
def listar_productos(
    response: Response,
    repo: ProductoRepository = Depends(get_producto_repo),
    almacen: AlmacenPort = Depends(get_almacen),
    respaldo: AlmacenPort | None = Depends(get_almacen_respaldo),
):
    """
    Catálogo para facturar. Si el servicio de Almacén (ALMACEN_URL) responde,
    devuelve sus productos, enlazados/creados en la tabla local (stock, precio
    y nombre se actualizan desde Almacén). Si no está configurado o falla,
    devuelve la tabla local (o el almacén simulado si ALMACEN_RESPALDO=mock).
    El header `X-Catalogo-Origen` dice cuál se usó (`almacen` | `almacen-mock`
    | `local`) y cada producto trae `origen`.
    """
    catalogo = listar_catalogo(repo, almacen, respaldo)
    response.headers["X-Catalogo-Origen"] = catalogo.origen
    return catalogo.productos


@router.get("/{producto_id}", response_model=ProductoOut, dependencies=[Depends(requiere_permiso(PRODUCTOS_VER))])
def obtener_producto(producto_id: int, repo: ProductoRepository = Depends(get_producto_repo)):
    producto = get_producto(repo, producto_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto


@router.post("/{producto_id}/ajustar-stock", response_model=ProductoOut, dependencies=[Depends(requiere_permiso(PRODUCTOS_EDITAR))])
def ajustar_stock_producto(
    producto_id: int,
    payload: AjusteStock,
    repo: ProductoRepository = Depends(get_producto_repo),
):
    """
    Ajuste manual de stock (ingreso, merma, corrección) mientras no existe
    el módulo de Almacenes en Java. Cuando ese módulo esté listo, este
    endpoint debería quedar reservado a sincronización interna en vez de
    ajustes manuales desde el sistema de facturación.

    404 si el producto no existe; 409 si el stock quedaría negativo.
    """
    return ajustar_stock(repo, producto_id, payload.delta, payload.motivo)
