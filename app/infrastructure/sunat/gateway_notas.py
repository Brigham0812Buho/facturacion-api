"""Envío de notas de crédito/débito a SUNAT (mismo SOAP que las facturas)."""
import logging

import httpx

from app.domain.entities.nota import NotaElectronica
from app.domain.entities.sunat import EstadoSunat, ResultadoSunat
from app.domain.ports.sunat_port import EnvioSunatPort
from .gateway import estado_desde_codigo
from .settings import SunatSettings
from .soap import comprimir, send_bill
from .ubl import firmar
from .ubl_notas import construir_xml_nota, nombre_archivo_nota

logger = logging.getLogger(__name__)


class NotaSunatGateway(EnvioSunatPort):
    def __init__(self, settings: SunatSettings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.entorno = settings.modo
        self._transport = transport

    def enviar(self, nota: NotaElectronica) -> ResultadoSunat:
        s = self.settings
        nombre = nombre_archivo_nota(s.emisor, nota)
        xml, hash_cpe = firmar(construir_xml_nota(s.emisor, nota), s.certificado)
        resultado = ResultadoSunat(
            estado=EstadoSunat.SIMULADO, entorno=s.modo, nombre_archivo=nombre, hash=hash_cpe, xml_firmado=xml,
        )
        if not s.envia_a_sunat:
            resultado.descripcion = "Simulación: la nota se generó y firmó, pero no se envió a SUNAT"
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
