"""Endpoints de notas de crédito (07) y débito (08)."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app import config
from app.domain.entities.nota import MOTIVOS_CREDITO_DEVOLUCION, TIPO_CREDITO, motivos
from app.domain.entities.sunat import EstadoSunat
from app.domain.entities.usuario import Usuario
from app.domain.ports.almacen_port import AlmacenPort, VentaAlmacenRepository
from app.domain.ports.factura_port import FacturaRepository
from app.domain.ports.nota_port import NotaRepository
from app.domain.ports.producto_port import ProductoRepository
from app.domain.ports.sunat_port import EnvioSunatPort, SuscripcionPort
from app.domain.services.factura_service import get_factura
from app.domain.services.nota_service import crear_nota, enviar_nota
from app.domain.services.venta_almacen_service import devolver_en_almacen, devolver_stock_por_nota
from app.infrastructure.db.database import get_db
from app.infrastructure.eventos.outbox import registrar as registrar_evento
from app.infrastructure.repositories.auditoria_repo import registrar
from app.infrastructure.repositories.factura_repo import SQLAlchemyFacturaRepo
from app.infrastructure.repositories.nota_repo import SQLAlchemyNotaRepo
from app.infrastructure.sunat.configuracion import ServicioConfiguracionSunat
from app.infrastructure.repositories.venta_almacen_repo import SQLAlchemyVentaAlmacenRepo
from app.infrastructure.sunat.gateway_notas import NotaSunatGateway
from .products import get_almacen, get_producto_repo
from .schemas import DevolucionAlmacenOut, MotivoNotaOut, NotaCreate, NotaOut, SunatEstadoOut
from .security import COMPROBANTES_EMITIR, COMPROBANTES_VER, requiere_permiso
from .sunat import get_servicio_config, get_suscripcion, estado_o_pendiente

router = APIRouter()


def get_nota_repo(db: Session = Depends(get_db)) -> NotaRepository:
    return SQLAlchemyNotaRepo(db)


def get_factura_repo(db: Session = Depends(get_db)) -> FacturaRepository:
    return SQLAlchemyFacturaRepo(db)


def get_venta_almacen_repo(db: Session = Depends(get_db)) -> VentaAlmacenRepository:
    return SQLAlchemyVentaAlmacenRepo(db)


def _con_sunat(repo: NotaRepository, nota: NotaOut) -> NotaOut:
    estado = repo.obtener_estado(nota.id)
    nota.sunat = SunatEstadoOut.model_validate(estado) if estado else SunatEstadoOut(estado=EstadoSunat.PENDIENTE)
    return nota


@router.get("/notas/motivos", response_model=list[MotivoNotaOut], tags=["Notas"])
def listar_motivos(tipo: str = Query(default=TIPO_CREDITO, pattern="^(CREDITO|DEBITO)$"),
                   _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER))):
    """Catálogo 09 de SUNAT aplicable al tipo de nota."""
    return [MotivoNotaOut(codigo=c, descripcion=d) for c, d in motivos(tipo).items()]


@router.post("/facturas/{factura_id}/notas", response_model=NotaOut, status_code=201, tags=["Notas"])
def emitir_nota(factura_id: int, payload: NotaCreate,
                usuario: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
                repo: NotaRepository = Depends(get_nota_repo),
                facturas: FacturaRepository = Depends(get_factura_repo),
                productos: ProductoRepository = Depends(get_producto_repo),
                almacen: AlmacenPort = Depends(get_almacen),
                ventas: VentaAlmacenRepository = Depends(get_venta_almacen_repo),
                db: Session = Depends(get_db)):
    """
    Emite una nota de crédito o débito. Sin `items` ni `monto`, la nota de
    crédito cubre todos los ítems de la factura (anulación/devolución total).

    - Motivos 01, 02 y 06 anulan la operación: la nota cubre toda la factura
      (sin ítems ni monto) y la factura queda ANULADA.
    - Motivo 07 (devolución por ítem) requiere los ítems; lo acreditado se acumula
      entre notas, así que un ítem no se puede acreditar dos veces.
    - 01, 02, 06 y 07 devuelven la mercadería al stock local y a Almacén;
      `almacen.estado` dice cómo quedó allá (PENDIENTE: reintentar con
      POST /notas/{id}/devolver-almacen).
    """
    items = [(i.producto_id, i.cantidad) for i in payload.items] if payload.items else None
    nota = crear_nota(
        repo, factura_id,
        tipo=payload.tipo,
        motivo_codigo=payload.motivo_codigo,
        motivo_descripcion=payload.motivo_descripcion,
        items=items,
        monto=payload.monto,
        usuario=usuario.usuario,
        tasa_igv=Decimal(config.TAX_IGV_RATE),
    )
    devolucion = devolver_stock_por_nota(productos, almacen, ventas, get_factura(facturas, factura_id), nota)
    registrar(db, tabla="CreditDebitNotes", registro_id=nota.id, accion="EMITIR", usuario=usuario,
              detalle={"tipo": nota.tipo, "total": str(nota.total), "motivo": nota.motivo_codigo,
                       "almacen": devolucion.estado})
    registrar_evento(
        db,
        tipo="nota.emitida",
        agregado_tipo="CreditDebitNote",
        agregado_id=nota.id,
        datos={
            "nota_id": nota.id,
            "factura_id": nota.factura_id,
            "tipo": nota.tipo,
            "serie": nota.serie,
            "numero": f"{nota.serie}-{nota.numero}",
            "motivo_codigo": nota.motivo_codigo,
            "motivo_descripcion": nota.motivo_descripcion,
            "moneda": nota.moneda,
            "subtotal": str(nota.subtotal),
            "igv": str(nota.igv),
            "total": str(nota.total),
            "lineas": len(nota.lineas),
            "almacen_estado": devolucion.estado,
        },
    )
    db.commit()
    salida = _con_sunat(repo, NotaOut.model_validate(nota))
    salida.almacen = DevolucionAlmacenOut(estado=devolucion.estado, mensaje=devolucion.mensaje)
    return salida


@router.post("/notas/{nota_id}/devolver-almacen", response_model=DevolucionAlmacenOut, tags=["Notas"])
def reintentar_devolucion(nota_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
                          repo: NotaRepository = Depends(get_nota_repo),
                          facturas: FacturaRepository = Depends(get_factura_repo),
                          productos: ProductoRepository = Depends(get_producto_repo),
                          almacen: AlmacenPort = Depends(get_almacen),
                          ventas: VentaAlmacenRepository = Depends(get_venta_almacen_repo)):
    """
    Reintenta solo la parte de Almacén de la devolución (el stock local ya se
    devolvió al emitir la nota). Seguro de repetir: Almacén no reingresa dos
    veces la misma nota.
    """
    nota = repo.get(nota_id)
    if nota is None:
        raise HTTPException(status_code=404, detail={"code": "NOTE_NOT_FOUND", "message": "Nota no encontrada"})
    if nota.tipo != TIPO_CREDITO or nota.motivo_codigo not in MOTIVOS_CREDITO_DEVOLUCION:
        return DevolucionAlmacenOut(estado="NO_APLICA", mensaje="La nota no devuelve mercadería")
    resultado = devolver_en_almacen(productos, almacen, ventas, get_factura(facturas, nota.factura_id), nota)
    return DevolucionAlmacenOut(estado=resultado.estado, mensaje=resultado.mensaje)


@router.get("/facturas/{factura_id}/notas", response_model=list[NotaOut], tags=["Notas"])
def listar_notas(factura_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
                 repo: NotaRepository = Depends(get_nota_repo)):
    return [_con_sunat(repo, NotaOut.model_validate(n)) for n in repo.listar_por_factura(factura_id)]


@router.get("/notas/{nota_id}", response_model=NotaOut, tags=["Notas"])
def ver_nota(nota_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
             repo: NotaRepository = Depends(get_nota_repo)):
    nota = repo.get(nota_id)
    if nota is None:
        raise HTTPException(status_code=404, detail={"code": "NOTE_NOT_FOUND", "message": "Nota no encontrada"})
    return _con_sunat(repo, NotaOut.model_validate(nota))


@router.post("/notas/{nota_id}/enviar-sunat", response_model=SunatEstadoOut, tags=["Notas"])
def reenviar_sunat(nota_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
                   repo: NotaRepository = Depends(get_nota_repo),
                   servicio: ServicioConfiguracionSunat = Depends(get_servicio_config),
                   suscripcion: SuscripcionPort = Depends(get_suscripcion)):
    gateway: EnvioSunatPort = NotaSunatGateway(servicio.settings())
    estado = enviar_nota(nota_id, repo, gateway, suscripcion)
    return SunatEstadoOut.model_validate(estado)


@router.get("/notas/{nota_id}/sunat", response_model=SunatEstadoOut, tags=["Notas"])
def estado_sunat_nota(nota_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
                      repo: NotaRepository = Depends(get_nota_repo)):
    return estado_o_pendiente(repo, nota_id)


@router.get("/notas/{nota_id}/sunat/xml", tags=["Notas"], response_class=Response)
def descargar_xml(nota_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
                  repo: NotaRepository = Depends(get_nota_repo)):
    return _archivo(repo, nota_id, "xml", "application/xml", ".xml")


@router.get("/notas/{nota_id}/sunat/cdr", tags=["Notas"], response_class=Response)
def descargar_cdr(nota_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
                  repo: NotaRepository = Depends(get_nota_repo)):
    return _archivo(repo, nota_id, "cdr", "application/zip", ".zip", prefijo="R-")


def _archivo(repo, nota_id: int, tipo: str, media_type: str, extension: str, prefijo: str = "") -> Response:
    contenido = repo.obtener_archivo(nota_id, tipo)
    if contenido is None:
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND",
                                                     "message": f"La nota no tiene {tipo.upper()}"})
    estado = repo.obtener_estado(nota_id)
    nombre = f"{prefijo}{(estado.nombre_archivo if estado and estado.nombre_archivo else nota_id)}{extension}"
    return Response(content=bytes(contenido), media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
