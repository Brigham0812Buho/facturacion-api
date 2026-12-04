"""Endpoints de cobros: Izipay (sandbox) y terminal de prueba."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import config
from app.domain.entities.pago import MetodoPago
from app.domain.entities.usuario import Usuario
from app.domain.exceptions import DomainError
from app.domain.ports.factura_port import FacturaRepository
from app.domain.ports.pago_port import PagoRepository
from app.domain.services.pago_service import (
    anular_pago,
    cobrar_con_tarjeta,
    cobrar_en_efectivo,
    confirmar_pago,
    crear_pago,
    estado_cuenta,
)
from app.infrastructure.db.database import get_db
from app.infrastructure.eventos.outbox import registrar as registrar_evento
from app.infrastructure.pagos.izipay import (
    get_pasarela,
    importe_firmado,
    referencia_firmada,
    resultado_desde_confirmacion,
    verificar_firma,
)
from app.infrastructure.repositories.auditoria_repo import registrar
from app.infrastructure.repositories.factura_repo import SQLAlchemyFacturaRepo
from app.infrastructure.repositories.pago_repo import SQLAlchemyPagoRepo
from .schemas import (
    EstadoCuentaOut,
    IzipayConfigOut,
    PagoCreate,
    PagoOut,
    PagoTarjetaIn,
    SesionPagoOut,
)
from .security import COMPROBANTES_ANULAR, COMPROBANTES_EMITIR, COMPROBANTES_VER, requiere_permiso

router = APIRouter()

TARJETAS_PRUEBA = [
    {"numero": "4111 1111 1111 1111", "marca": "VISA", "resultado": "APROBADA"},
    {"numero": "5555 5555 5555 4444", "marca": "MASTERCARD", "resultado": "APROBADA"},
    {"numero": "3782 822463 10005", "marca": "AMEX", "resultado": "APROBADA"},
    {"numero": "4000 0000 0000 0002", "marca": "VISA", "resultado": "RECHAZADA (fondos insuficientes)"},
    {"numero": "4000 0000 0000 0069", "marca": "VISA", "resultado": "RECHAZADA (vencida)"},
]


def get_pago_repo(db: Session = Depends(get_db)) -> PagoRepository:
    return SQLAlchemyPagoRepo(db)


def get_factura_repo(db: Session = Depends(get_db)) -> FacturaRepository:
    return SQLAlchemyFacturaRepo(db)


def _pasarela():
    return get_pasarela()


# ---------- configuración (antes de /pagos/{id}) ----------
@router.get("/pagos/izipay/config", response_model=IzipayConfigOut, tags=["Pagos"])
def configuracion_izipay(_: Usuario = Depends(requiere_permiso(COMPROBANTES_VER))):
    pasarela = _pasarela()
    return IzipayConfigOut(
        modo=pasarela.modo,
        simulado=pasarela.simulado,
        public_key=config.IZIPAY_PUBLIC_KEY,
        js_url="https://static.micuentaweb.pe/static/js/krypton-client/V4.0/stable/kr-payment-form.min.js",
        tarjetas_prueba=TARJETAS_PRUEBA if pasarela.simulado else [],
    )


@router.post("/pagos/izipay/confirmacion", response_model=PagoOut, tags=["Pagos"],
             summary="Confirmación de Izipay (webhook / retorno del formulario)")
async def confirmacion_izipay(request: Request, pago_id: int | None = None,
                              db: Session = Depends(get_db)):
    """
    No pide token: la autenticidad se valida con la firma HMAC de Izipay.
    Acepta el formato nuevo (`kr-answer` + `kr-hash`) y el de PuntoWeb
    (`payloadHttp` + `signature`), en JSON o form-urlencoded.

    El pago se identifica por el orderId del contenido firmado. `pago_id` en la
    URL es opcional y solo se acepta si coincide: la firma no lo cubre.
    """
    tipo = request.headers.get("content-type", "")
    if tipo.startswith("application/x-www-form-urlencoded") or tipo.startswith("multipart/form-data"):
        datos = dict(await request.form())
    else:
        try:
            datos = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail={"code": "INVALID_PAYLOAD", "message": "Cuerpo inválido"})

    if not verificar_firma(datos):
        raise HTTPException(status_code=400, detail={"code": "INVALID_SIGNATURE", "message": "Firma de Izipay inválida"})

    repo = SQLAlchemyPagoRepo(db)
    referencia = referencia_firmada(datos)
    pago = repo.get_por_referencia(referencia) if referencia else None
    if pago is None:
        raise HTTPException(status_code=404, detail={"code": "PAYMENT_NOT_FOUND", "message": "No se pudo identificar el pago"})
    if pago_id is not None and pago_id != pago.id:
        raise HTTPException(status_code=400, detail={
            "code": "PAYMENT_MISMATCH",
            "message": "La confirmación firmada corresponde a otro pago",
        })

    try:
        monto, moneda = importe_firmado(datos)
        resultado = resultado_desde_confirmacion(datos)
        pago = confirmar_pago(repo, pago.id, resultado, monto=monto, moneda=moneda)
    except (DomainError, ValueError, KeyError, ArithmeticError) as e:
        raise HTTPException(status_code=422, detail={"code": "INVALID_PAYMENT", "message": str(e)})
    registrar(db, tabla="Pagos", registro_id=pago.id, accion="CONFIRMAR",
              detalle={"estado": pago.estado, "external_id": pago.external_id})
    _emitir_evento_pago(db, pago)
    return pago


# ---------- pagos de una factura ----------
@router.get("/facturas/{factura_id}/pagos", response_model=list[PagoOut], tags=["Pagos"])
def listar_pagos(factura_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
                 repo: PagoRepository = Depends(get_pago_repo)):
    return repo.listar_por_factura(factura_id)


@router.post("/facturas/{factura_id}/pagos", response_model=SesionPagoOut, status_code=201, tags=["Pagos"])
def iniciar_pago(factura_id: int, payload: PagoCreate,
                 usuario: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
                 repo: PagoRepository = Depends(get_pago_repo),
                 facturas: FacturaRepository = Depends(get_factura_repo),
                 db: Session = Depends(get_db)):
    """Crea el pago y, si Izipay está configurado, la sesión del formulario."""
    pasarela = _pasarela()
    pago = crear_pago(repo, facturas, factura_id, monto=payload.monto,
                      metodo=payload.metodo, pasarela=pasarela)
    try:
        datos = pasarela.crear_sesion(pago)
    except DomainError as e:
        repo.actualizar(pago.id, estado="ERROR", error_codigo="SESSION_ERROR", error_mensaje=str(e)[:300])
        raise
    registrar(db, tabla="Pagos", registro_id=pago.id, accion="CREAR", usuario=usuario,
              detalle={"monto": str(pago.monto), "metodo": pago.metodo, "simulado": pasarela.simulado})
    return SesionPagoOut(pago=pago, **datos)


@router.get("/facturas/{factura_id}/estado-cuenta", response_model=EstadoCuentaOut, tags=["Pagos"])
def ver_estado_cuenta(factura_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
                      repo: PagoRepository = Depends(get_pago_repo),
                      facturas: FacturaRepository = Depends(get_factura_repo)):
    return estado_cuenta(repo, facturas, factura_id)


@router.get("/pagos/{pago_id}", response_model=PagoOut, tags=["Pagos"])
def ver_pago(pago_id: int, _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
             repo: PagoRepository = Depends(get_pago_repo)):
    pago = repo.get(pago_id)
    if pago is None:
        raise HTTPException(status_code=404, detail={"code": "PAYMENT_NOT_FOUND", "message": "Pago no encontrado"})
    return pago


@router.post("/pagos/{pago_id}/tarjeta", response_model=PagoOut, tags=["Pagos"],
             summary="Terminal de prueba: cobra una tarjeta de prueba")
def cobrar_tarjeta(pago_id: int, payload: PagoTarjetaIn,
                   usuario: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
                   repo: PagoRepository = Depends(get_pago_repo),
                   facturas: FacturaRepository = Depends(get_factura_repo),
                   db: Session = Depends(get_db)):
    pasarela = _pasarela()
    if not pasarela.simulado:
        raise HTTPException(status_code=409, detail={
            "code": "CARD_DATA_NOT_ALLOWED",
            "message": "Con Izipay configurado, completa el pago en el formulario seguro; "
                       "esta API no recibe datos de tarjeta",
        })
    pago = cobrar_con_tarjeta(
        repo, pasarela, pago_id, factura_repo=facturas,
        numero=payload.numero, vencimiento=payload.vencimiento, cvv=payload.cvv,
        titular=payload.titular, cuotas=payload.cuotas,
    )
    registrar(db, tabla="Pagos", registro_id=pago.id, accion="COBRAR_TARJETA", usuario=usuario,
              detalle={"estado": pago.estado, "marca": pago.marca, "ultimos4": pago.ultimos4})
    _emitir_evento_pago(db, pago)
    return pago


@router.post("/pagos/{pago_id}/efectivo", response_model=PagoOut, tags=["Pagos"])
def cobrar_efectivo(pago_id: int, usuario: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
                    repo: PagoRepository = Depends(get_pago_repo),
                    facturas: FacturaRepository = Depends(get_factura_repo),
                    db: Session = Depends(get_db)):
    pago = cobrar_en_efectivo(repo, pago_id, factura_repo=facturas)
    registrar(db, tabla="Pagos", registro_id=pago.id, accion="COBRAR_EFECTIVO", usuario=usuario)
    _emitir_evento_pago(db, pago)
    return pago


@router.post("/pagos/{pago_id}/anular", response_model=PagoOut, tags=["Pagos"])
def anular(pago_id: int, usuario: Usuario = Depends(requiere_permiso(COMPROBANTES_ANULAR)),
           repo: PagoRepository = Depends(get_pago_repo),
           db: Session = Depends(get_db)):
    pago = anular_pago(repo, pago_id)
    registrar(db, tabla="Pagos", registro_id=pago.id, accion="ANULAR", usuario=usuario)
    _emitir_evento_pago(db, pago)
    return pago


def _emitir_evento_pago(db: Session, pago) -> None:
    """Publica el hecho del cobro para consumidores (tienda, conciliación, dashboard)."""
    tipo = {
        "APROBADO": "pago.aprobado",
        "RECHAZADO": "pago.rechazado",
        "ANULADO": "pago.anulado",
    }.get(pago.estado, "pago.actualizado")
    registrar_evento(
        db,
        tipo=tipo,
        agregado_tipo="Payment",
        agregado_id=pago.id,
        datos={
            "pago_id": pago.id,
            "factura_id": pago.factura_id,
            "monto": str(pago.monto),
            "moneda": pago.moneda,
            "metodo": pago.metodo,
            "estado": pago.estado,
            "proveedor": pago.proveedor,
            "modo": pago.modo,
            "referencia": pago.referencia,
            "external_id": pago.external_id,
            "autorizacion": pago.autorizacion,
            "marca": pago.marca,
            "ultimos4": pago.ultimos4,
            "cuotas": pago.cuotas,
            "error_codigo": pago.error_codigo,
        },
    )
    db.commit()
