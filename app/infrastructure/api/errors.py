"""
Traducción única de errores de dominio/BD a respuestas HTTP.

Formato de error: {"detail": {"code": "...", "message": "..."}}
"""
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.domain.exceptions import (
    CantidadInvalidaError,
    CertificadoInvalidoError,
    ComprobanteYaEnviadoError,
    ConfiguracionSunatInvalidaError,
    CredencialesInvalidasError,
    FacturaNotFoundError,
    SuscripcionRequeridaError,
    ClienteDuplicadoError,
    ClienteNotFoundError,
    ComprobanteNoPermitidoError,
    DocumentoInvalidoError,
    DomainError,
    EmptyItemsError,
    InsufficientStockError,
    MontoInvalidoError,
    NotaInvalidaError,
    NotaNotFoundError,
    PagoNotFoundError,
    PagoYaProcesadoError,
    PasarelaError,
    ProductoDuplicadoError,
    ProductoInactivoError,
    ProductoNotFoundError,
    TarjetaInvalidaError,
    TipoComprobanteInvalidoError,
)

logger = logging.getLogger(__name__)

_STATUS_POR_ERROR: dict[type[DomainError], int] = {
    EmptyItemsError: 400,
    CantidadInvalidaError: 400,
    TipoComprobanteInvalidoError: 400,
    DocumentoInvalidoError: 400,
    ClienteNotFoundError: 404,
    ProductoNotFoundError: 404,
    ClienteDuplicadoError: 409,
    ProductoDuplicadoError: 409,
    InsufficientStockError: 409,
    ProductoInactivoError: 409,
    ComprobanteNoPermitidoError: 422,
    FacturaNotFoundError: 404,
    ComprobanteYaEnviadoError: 409,
    ConfiguracionSunatInvalidaError: 422,
    CertificadoInvalidoError: 422,
    SuscripcionRequeridaError: 402,
    CredencialesInvalidasError: 401,
    PagoNotFoundError: 404,
    NotaNotFoundError: 404,
    PagoYaProcesadoError: 409,
    MontoInvalidoError: 400,
    TarjetaInvalidaError: 422,
    NotaInvalidaError: 422,
    PasarelaError: 502,
}


def _respuesta(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": {"code": code, "message": message}})


async def _domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    for cls in type(exc).__mro__:
        if cls in _STATUS_POR_ERROR:
            return _respuesta(_STATUS_POR_ERROR[cls], exc.code, str(exc))
    # DomainError genérico = fallo interno (p. ej. código 'ERROR' del SP).
    # El detalle queda en el log; al cliente no se le exponen mensajes de BD.
    logger.error("Error interno en %s %s: %s", request.method, request.url.path, exc)
    return _respuesta(500, "INTERNAL_ERROR", "Error interno del servidor")


async def _integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    # Red de seguridad: restricciones de BD no cubiertas por validaciones previas.
    logger.warning("IntegrityError en %s %s: %s", request.method, request.url.path, exc.orig)
    return _respuesta(409, "CONSTRAINT_VIOLATION", "La operación viola una restricción de datos")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(IntegrityError, _integrity_error_handler)
