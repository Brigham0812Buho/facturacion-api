"""
Endpoints de facturación electrónica:
- /sunat/configuracion: ver (cualquier usuario) y editar (solo ADMIN) el
  modo, los datos del emisor, el usuario y la clave SOL y el certificado.
- /facturas/{id}/sunat...: estado, reenvío y descarga del XML/CDR.
"""
import base64
import binascii
import logging
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.domain.entities.sunat import EstadoComprobanteSunat, EstadoSunat
from app.domain.entities.usuario import Usuario
from app.domain.exceptions import CertificadoInvalidoError, DomainError
from app.domain.ports.sunat_port import ComprobanteSunatRepository, EnvioSunatPort, SuscripcionPort
from app.domain.services.sunat_service import enviar_comprobante
from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.sunat_repo import SQLAlchemySunatConfigRepo, SQLAlchemySunatRepo
from app.infrastructure.sunat.configuracion import SIN_CAMBIO, ServicioConfiguracionSunat
from app.infrastructure.sunat.settings import SunatSettings
from app.infrastructure.sunat.suscripcion import SuscripcionDemo
from .schemas import (
    CertificadoIn,
    CertificadoOut,
    ConfiguracionSunatIn,
    ConfiguracionSunatOut,
    EmisorOut,
    SunatEstadoOut,
    SuscripcionOut,
)
from .security import (
    COMPROBANTES_EMITIR, COMPROBANTES_VER, SUNAT_CONFIGURAR, require_admin, requiere_permiso,
)

logger = logging.getLogger(__name__)
router = APIRouter()

_suscripcion = SuscripcionDemo()


# ---------- dependencias ----------
def get_suscripcion() -> SuscripcionPort:
    return _suscripcion


def get_servicio_config(
    db: Session = Depends(get_db), suscripcion: SuscripcionPort = Depends(get_suscripcion)
) -> ServicioConfiguracionSunat:
    return ServicioConfiguracionSunat(SQLAlchemySunatConfigRepo(db), suscripcion)


def get_sunat_repo(db: Session = Depends(get_db)) -> ComprobanteSunatRepository:
    return SQLAlchemySunatRepo(db)


def get_gateway_factory(
    servicio: ServicioConfiguracionSunat = Depends(get_servicio_config),
) -> Callable[[], EnvioSunatPort]:
    # Se construye al momento de enviar (no al resolver la dependencia) para
    # que una configuración inválida no impida, por ejemplo, crear la factura.
    return servicio.gateway


# ---------- helpers compartidos con invoices.py ----------
def estado_o_pendiente(repo: ComprobanteSunatRepository, factura_id: int) -> SunatEstadoOut:
    estado = repo.obtener_estado(factura_id)
    if estado is None:
        return SunatEstadoOut(estado=EstadoSunat.PENDIENTE)
    return SunatEstadoOut.model_validate(estado)


def enviar_sin_fallar(
    factura_id: int,
    repo: ComprobanteSunatRepository,
    gateway_factory: Callable[[], EnvioSunatPort],
    suscripcion: SuscripcionPort,
) -> None:
    """Envío automático tras crear la factura: si algo falla, la factura queda PENDIENTE."""
    try:
        enviar_comprobante(factura_id, repo, gateway_factory(), suscripcion)
    except DomainError as e:
        logger.warning("Factura %s creada pero no enviada a SUNAT: %s", factura_id, e)
    except Exception:
        logger.exception("Error inesperado enviando la factura %s a SUNAT", factura_id)


def _config_out(s: SunatSettings, suscripcion: SuscripcionPort) -> ConfiguracionSunatOut:
    cert = s.certificado
    return ConfiguracionSunatOut(
        modo=s.modo,
        envia_a_sunat=s.envia_a_sunat,
        endpoint=s.endpoint if s.envia_a_sunat else None,
        origen=s.origen,
        emisor=EmisorOut.model_validate(s.emisor),
        usuario_sol=s.usuario_sol,
        clave_sol_configurada=bool(s.clave_sol),
        certificado=CertificadoOut(
            configurado=not cert.autofirmado,
            autofirmado=cert.autofirmado,
            sujeto=cert.sujeto,
            vence=cert.vence,
        ),
        suscripcion=SuscripcionOut.model_validate(suscripcion.verificar()),
        advertencias=list(s.advertencias),
        actualizado_en=s.actualizado_en,
        actualizado_por=s.actualizado_por,
    )


# ---------- configuración ----------
@router.get("/sunat/configuracion", response_model=ConfiguracionSunatOut, tags=["SUNAT"])
def ver_configuracion(
    _: Usuario = Depends(requiere_permiso(SUNAT_CONFIGURAR, COMPROBANTES_EMITIR)),
    servicio: ServicioConfiguracionSunat = Depends(get_servicio_config),
):
    """La clave SOL y la contraseña del certificado nunca se devuelven."""
    return _config_out(servicio.settings(), servicio.suscripcion)


@router.put("/sunat/configuracion", response_model=ConfiguracionSunatOut, tags=["SUNAT"])
def actualizar_configuracion(
    payload: ConfiguracionSunatIn,
    admin: Usuario = Depends(require_admin),
    servicio: ServicioConfiguracionSunat = Depends(get_servicio_config),
):
    """
    Solo ADMIN. `clave_sol` omitida o null conserva la actual; "" la borra.
    422 INVALID_SUNAT_CONFIG si el modo exige datos que faltan (producción:
    clave SOL y certificado). 402 SUBSCRIPTION_REQUIRED sin suscripción activa.
    """
    datos = payload.model_dump(exclude_unset=True)
    settings = servicio.actualizar(
        usuario=admin.usuario,
        modo=payload.modo,
        ruc=payload.ruc,
        razon_social=payload.razon_social,
        nombre_comercial=payload.nombre_comercial,
        direccion=payload.direccion,
        ubigeo=payload.ubigeo,
        cod_establecimiento=payload.cod_establecimiento,
        usuario_sol=payload.usuario_sol,
        clave_sol=datos["clave_sol"] if datos.get("clave_sol") is not None else SIN_CAMBIO,
    )
    return _config_out(settings, servicio.suscripcion)


@router.put("/sunat/configuracion/certificado", response_model=CertificadoOut, tags=["SUNAT"])
def subir_certificado(
    payload: CertificadoIn,
    admin: Usuario = Depends(require_admin),
    servicio: ServicioConfiguracionSunat = Depends(get_servicio_config),
):
    """Solo ADMIN. Certificado digital .pfx/.p12 en base64 + su contraseña."""
    try:
        data = base64.b64decode(payload.archivo_base64, validate=True)
    except (binascii.Error, ValueError):
        raise CertificadoInvalidoError("archivo_base64 no es base64 válido")
    cert = servicio.guardar_certificado(usuario=admin.usuario, data=data, password=payload.password)
    return CertificadoOut(configurado=True, autofirmado=False, sujeto=cert.sujeto, vence=cert.vence)


@router.delete("/sunat/configuracion/certificado", status_code=204, tags=["SUNAT"])
def borrar_certificado(
    admin: Usuario = Depends(require_admin),
    servicio: ServicioConfiguracionSunat = Depends(get_servicio_config),
):
    servicio.borrar_certificado(usuario=admin.usuario)
    return Response(status_code=204)


# ---------- comprobantes ----------
@router.get("/facturas/{factura_id}/sunat", response_model=SunatEstadoOut, tags=["SUNAT"])
def estado_sunat(
    factura_id: int,
    _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
    repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
):
    return estado_o_pendiente(repo, factura_id)


@router.post("/facturas/{factura_id}/enviar-sunat", response_model=SunatEstadoOut, tags=["SUNAT"])
def reenviar_sunat(
    factura_id: int,
    _: Usuario = Depends(requiere_permiso(COMPROBANTES_EMITIR)),
    repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
    gateway_factory: Callable[[], EnvioSunatPort] = Depends(get_gateway_factory),
    suscripcion: SuscripcionPort = Depends(get_suscripcion),
):
    """
    Envía (o reenvía) a SUNAT. Permitido si el estado es PENDIENTE o ERROR, o
    SIMULADO cuando el modo ya no es simulación. 409 ALREADY_SENT si no.
    """
    estado: EstadoComprobanteSunat = enviar_comprobante(factura_id, repo, gateway_factory(), suscripcion)
    return SunatEstadoOut.model_validate(estado)


@router.get("/facturas/{factura_id}/sunat/xml", tags=["SUNAT"], response_class=Response)
def descargar_xml(
    factura_id: int,
    _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
    repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
):
    return _archivo(repo, factura_id, "xml", "application/xml", ".xml")


@router.get("/facturas/{factura_id}/sunat/cdr", tags=["SUNAT"], response_class=Response)
def descargar_cdr(
    factura_id: int,
    _: Usuario = Depends(requiere_permiso(COMPROBANTES_VER)),
    repo: ComprobanteSunatRepository = Depends(get_sunat_repo),
):
    return _archivo(repo, factura_id, "cdr", "application/zip", ".zip", prefijo="R-")


def _archivo(repo, factura_id: int, tipo: str, media_type: str, extension: str, prefijo: str = "") -> Response:
    contenido = repo.obtener_archivo(factura_id, tipo)
    if contenido is None:
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": f"La factura no tiene {tipo.upper()}"})
    estado = repo.obtener_estado(factura_id)
    nombre = f"{prefijo}{(estado.nombre_archivo if estado and estado.nombre_archivo else factura_id)}{extension}"
    return Response(
        content=bytes(contenido),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
