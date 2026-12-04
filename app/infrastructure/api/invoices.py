from datetime import datetime
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.domain.entities.factura import Factura
from app.domain.entities.factura_item import LineaFactura
from app.domain.ports.factura_port import FacturaRepository
from app.domain.ports.sunat_port import ComprobanteSunatRepository, EnvioSunatPort, SuscripcionPort
from app.domain.ports.almacen_port import AlmacenPort, VentaAlmacenRepository
from app.domain.ports.producto_port import ProductoRepository
from app.domain.services.factura_service import create_factura, get_factura, list_facturas
from app.domain.services.venta_almacen_service import registrar_y_guardar, verificar_stock_en_almacen
from app.infrastructure.db.database import get_db
from app.infrastructure.eventos.outbox import registrar as registrar_evento
from app.infrastructure.repositories.factura_repo import SQLAlchemyFacturaRepo
from app.infrastructure.repositories.venta_almacen_repo import SQLAlchemyVentaAlmacenRepo
from .products import get_almacen, get_producto_repo
from .schemas import (
    AlmacenVentaOut,
    FacturaCreate,
    FacturaListItemOut,
    FacturaListOut,
    FacturaOut,
)
from .security import COMPROBANTES_EMITIR, COMPROBANTES_VER, requiere_permiso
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


def get_venta_almacen_repo(db: Session = Depends(get_db)) -> VentaAlmacenRepository:
    return SQLAlchemyVentaAlmacenRepo(db)


def _out(factura: Factura, sunat_repo: ComprobanteSunatRepository, ventas: VentaAlmacenRepository) -> FacturaOut:
    out = FacturaOut.model_validate(factura)
    out.sunat = estado_o_pendiente(sunat_repo, factura.id)
    registro = ventas.obtener(factura.id)
    out.almacen = AlmacenVentaOut.model_validate(registro) if registro else None
    return out


@router.post("", response_model=FacturaOut, status_code=201, dependencies=[Depends(requiere_permiso(COMPROBANTES_EMITIR))])
def crear_factura(
    payload: FacturaCreate,
    repo: FacturaRepository = Depends(get_factura_repo),
    sunat_repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
    gateway_factory: Callable[[], EnvioSunatPort] = Depends(get_gateway_factory),
    suscripcion: SuscripcionPort = Depends(get_suscripcion),
    productos: ProductoRepository = Depends(get_producto_repo),
    almacen: AlmacenPort = Depends(get_almacen),
    ventas: VentaAlmacenRepository = Depends(get_venta_almacen_repo),
    db: Session = Depends(get_db),
):
    """
    Si hay servicio de Almacén, primero verifica que alcance su stock (409
    INSUFFICIENT_STOCK si no; si Almacén no responde, decide el stock local).
    Después de emitir registra la venta en Almacén: `almacen.estado` =
    REGISTRADA | PENDIENTE (reintentar con POST /facturas/{id}/registrar-almacen)
    | RECHAZADA | NO_APLICA.

    Crea la factura y la envía a SUNAT según el modo configurado
    (simulación / beta / producción). Si el envío falla, la factura igual se
    crea y `sunat.estado` queda en PENDIENTE o ERROR para reenviarla con
    POST /facturas/{id}/enviar-sunat.

    Errores (detail.code): EMPTY_ITEMS / INVALID_QUANTITY (400),
    CUSTOMER_NOT_FOUND / PRODUCT_NOT_FOUND (404), INSUFFICIENT_STOCK /
    PRODUCT_INACTIVE (409), INVALID_CUSTOMER_DOC (422: FACTURA sin RUC).
    """
    lineas = [LineaFactura(producto_id=i.producto_id, cantidad=i.cantidad) for i in payload.items]
    verificar_stock_en_almacen(productos, almacen, lineas)
    factura = create_factura(
        repo,
        cliente_id=payload.cliente_id,
        items=lineas,
        tipo_comprobante=payload.tipo_comprobante,
        notas=payload.notas,
    )
    registrar_y_guardar(productos, almacen, ventas, factura)
    enviar_sin_fallar(factura.id, sunat_repo, gateway_factory, suscripcion)
    salida = _out(factura, sunat_repo, ventas)
    registrar_evento(
        db,
        tipo="factura.emitida",
        agregado_tipo="Invoice",
        agregado_id=factura.id,
        datos={
            "numero": factura.numero_completo,
            "tipo_comprobante": factura.tipo_comprobante,
            "cliente_id": factura.cliente_id,
            "moneda": factura.moneda,
            "subtotal": str(factura.subtotal),
            "igv": str(factura.igv),
            "total": str(factura.total),
            "sunat_estado": salida.sunat.estado if salida.sunat else "PENDIENTE",
            "almacen_estado": salida.almacen.estado if salida.almacen else "NO_APLICA",
        },
    )
    db.commit()
    return salida


@router.post("/{factura_id}/registrar-almacen", response_model=AlmacenVentaOut, dependencies=[Depends(requiere_permiso(COMPROBANTES_EMITIR))])
def registrar_en_almacen(
    factura_id: int,
    repo: FacturaRepository = Depends(get_factura_repo),
    productos: ProductoRepository = Depends(get_producto_repo),
    almacen: AlmacenPort = Depends(get_almacen),
    ventas: VentaAlmacenRepository = Depends(get_venta_almacen_repo),
):
    """
    Reintenta registrar la venta en Almacén (por ejemplo si quedó PENDIENTE)
    y guarda el resultado. Si ya está REGISTRADA, solo la devuelve. Es seguro
    repetirlo: Almacén no descuenta dos veces la misma referencia.
    """
    factura = get_factura(repo, factura_id)
    if not factura:
        raise HTTPException(status_code=404, detail="Factura no encontrada")
    return AlmacenVentaOut.model_validate(registrar_y_guardar(productos, almacen, ventas, factura))


@router.get("", response_model=FacturaListOut, dependencies=[Depends(requiere_permiso(COMPROBANTES_VER))])
def listar_facturas(
    skip: int = 0,
    limit: int = 50,
    cliente_id: Optional[int] = None,
    tipo_comprobante: Optional[str] = None,
    estado: Optional[str] = None,
    fecha_desde: Optional[datetime] = None,
    fecha_hasta: Optional[datetime] = None,
    q: Optional[str] = None,
    repo: FacturaRepository = Depends(get_factura_repo),
):
    """
    Listado paginado de facturas. Requiere `facturacion.comprobantes:ver`.

    Filtros opcionales: `cliente_id`, `tipo_comprobante` (FACTURA/BOLETA),
    `estado`, `fecha_desde`, `fecha_hasta` (ISO 8601) y `q` (búsqueda por
    número de comprobante o nombre del cliente).

    Devuelve `{items, total, skip, limit}`. Cada ítem es una versión ligera
    de la factura (sin los detalles de ítems, SUNAT ni almacén).
    """
    items, total = list_facturas(
        repo,
        skip=skip,
        limit=limit,
        cliente_id=cliente_id,
        tipo_comprobante=tipo_comprobante,
        estado=estado,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        q=q,
    )
    return FacturaListOut(
        items=[FacturaListItemOut.model_validate(f) for f in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/{factura_id}", response_model=FacturaOut, dependencies=[Depends(requiere_permiso(COMPROBANTES_VER))])
def obtener_factura(
    factura_id: int,
    repo: FacturaRepository = Depends(get_factura_repo),
    sunat_repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
    ventas: VentaAlmacenRepository = Depends(get_venta_almacen_repo),
):
    factura = get_factura(repo, factura_id)
    if not factura:
        raise HTTPException(status_code=404, detail="Factura no encontrada")
    return _out(factura, sunat_repo, ventas)
