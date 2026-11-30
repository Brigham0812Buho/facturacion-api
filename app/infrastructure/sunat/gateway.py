"""Implementación de EnvioSunatPort: arma, firma y (según el modo) envía."""
import logging

import httpx

from app.domain.entities.sunat import ComprobanteElectronico, EstadoSunat, ResultadoSunat
from app.domain.ports.sunat_port import EnvioSunatPort
from .settings import SunatSettings
from .soap import comprimir, send_bill
from .ubl import construir_xml, firmar, nombre_archivo

logger = logging.getLogger(__name__)


def estado_desde_codigo(codigo: str | None) -> str:
    """Clasifica el ResponseCode del CDR según los rangos de SUNAT."""
    try:
        n = int(codigo or "")
    except ValueError:
        return EstadoSunat.ERROR
    if n == 0:
        return EstadoSunat.ACEPTADO
    if n >= 4000:
        return EstadoSunat.OBSERVADO
    if 2000 <= n <= 3999:
        return EstadoSunat.RECHAZADO
    return EstadoSunat.ERROR  # 0100-1999: excepción, no se registró; se puede reenviar


class SunatGateway(EnvioSunatPort):
    def __init__(self, settings: SunatSettings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.entorno = settings.modo
        self._transport = transport  # para tests

    def enviar(self, comprobante: ComprobanteElectronico) -> ResultadoSunat:
        s = self.settings
        nombre = nombre_archivo(s.emisor, comprobante)
        xml, hash_cpe = firmar(construir_xml(s.emisor, comprobante), s.certificado)
        resultado = ResultadoSunat(
            estado=EstadoSunat.SIMULADO, entorno=s.modo, nombre_archivo=nombre, hash=hash_cpe, xml_firmado=xml,
        )

        if not s.envia_a_sunat:
            resultado.descripcion = "Simulación: el comprobante se generó y firmó, pero no se envió a SUNAT"
            return resultado

        respuesta = send_bill(
            endpoint=s.endpoint,
            usuario=f"{s.emisor.ruc}{s.usuario_sol}",
            clave=s.clave_sol or "",
            nombre=nombre,
            zip_bytes=comprimir(nombre, xml),
            timeout=s.timeout,
            transport=self._transport,
        )
        resultado.codigo_respuesta = respuesta.codigo
        resultado.descripcion = respuesta.descripcion
        resultado.observaciones = respuesta.observaciones
        resultado.cdr_zip = respuesta.cdr_zip
        resultado.estado = estado_desde_codigo(respuesta.codigo) if respuesta.ok else EstadoSunat.ERROR
        logger.info("SUNAT %s %s -> %s %s", s.modo, nombre, resultado.estado, respuesta.codigo)
        return resultado
