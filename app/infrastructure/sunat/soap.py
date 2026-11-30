"""Cliente SOAP mínimo para billService.sendBill de SUNAT y lectura del CDR."""
import base64
import io
import logging
import re
import zipfile
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

import httpx
from lxml import etree

logger = logging.getLogger(__name__)

_ENVELOPE = """<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ser="http://service.sunat.gob.pe" xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">
<soapenv:Header><wsse:Security><wsse:UsernameToken><wsse:Username>{usuario}</wsse:Username><wsse:Password>{clave}</wsse:Password></wsse:UsernameToken></wsse:Security></soapenv:Header>
<soapenv:Body><ser:sendBill><fileName>{archivo}</fileName><contentFile>{contenido}</contentFile></ser:sendBill></soapenv:Body>
</soapenv:Envelope>"""

_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
_CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"


@dataclass
class RespuestaSendBill:
    ok: bool                         # True si SUNAT devolvió un CDR
    codigo: str | None = None
    descripcion: str | None = None
    observaciones: list[str] = field(default_factory=list)
    cdr_zip: bytes | None = None


def comprimir(nombre: str, xml: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{nombre}.xml", xml)
    return buffer.getvalue()


def leer_cdr(cdr_zip: bytes) -> tuple[str | None, str | None, list[str]]:
    """(ResponseCode, Description, observaciones) del R-*.xml dentro del zip."""
    with zipfile.ZipFile(io.BytesIO(cdr_zip)) as z:
        nombre = next((n for n in z.namelist() if n.lower().endswith(".xml")), None)
        if nombre is None:
            return None, "El CDR no contiene un XML", []
        doc = etree.fromstring(z.read(nombre))
    respuesta = doc.find(f".//{{{_CAC}}}DocumentResponse/{{{_CAC}}}Response")
    if respuesta is None:
        return None, "CDR sin cac:Response", []
    codigo = respuesta.findtext(f"{{{_CBC}}}ResponseCode")
    descripcion = respuesta.findtext(f"{{{_CBC}}}Description")
    notas = [n.text.strip() for n in doc.findall(f"{{{_CBC}}}Note") if n.text and n.text.strip()]
    return codigo, descripcion, notas


def _parsear(texto: bytes) -> RespuestaSendBill:
    try:
        doc = etree.fromstring(texto)
    except etree.XMLSyntaxError:
        return RespuestaSendBill(ok=False, codigo="HTTP", descripcion="Respuesta de SUNAT no es XML")

    fault = doc.find(".//{*}Fault")
    if fault is not None:
        faultcode = (fault.findtext("faultcode") or fault.findtext("{*}faultcode") or "").strip()
        faultstring = (fault.findtext("faultstring") or fault.findtext("{*}faultstring") or "").strip()
        # p. ej. "soap-env:Client.0306" -> "0306"; a veces el código viene en faultstring
        m = re.search(r"(\d{3,4})\s*$", faultcode) or re.match(r"^\s*(\d{3,4})", faultstring)
        return RespuestaSendBill(ok=False, codigo=m.group(1) if m else faultcode or None, descripcion=faultstring)

    app_response = doc.findtext(".//{*}applicationResponse") or doc.findtext(".//applicationResponse")
    if not app_response:
        return RespuestaSendBill(ok=False, codigo="HTTP", descripcion="SUNAT no devolvió applicationResponse")

    cdr_zip = base64.b64decode(app_response)
    codigo, descripcion, notas = leer_cdr(cdr_zip)
    return RespuestaSendBill(ok=True, codigo=codigo, descripcion=descripcion, observaciones=notas, cdr_zip=cdr_zip)


def send_bill(
    *,
    endpoint: str,
    usuario: str,
    clave: str,
    nombre: str,
    zip_bytes: bytes,
    timeout: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> RespuestaSendBill:
    """
    Envía el zip. Nunca lanza por errores de red: los devuelve como
    RespuestaSendBill(ok=False) para que el comprobante quede en ERROR y se
    pueda reenviar.
    """
    cuerpo = _ENVELOPE.format(
        usuario=escape(usuario),
        clave=escape(clave),
        archivo=escape(f"{nombre}.zip"),
        contenido=base64.b64encode(zip_bytes).decode(),
    )
    try:
        with httpx.Client(timeout=timeout, transport=transport) as cliente:
            r = cliente.post(
                endpoint,
                content=cuerpo.encode("utf-8"),
                headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": "urn:sendBill"},
            )
    except httpx.HTTPError as e:
        logger.warning("No se pudo conectar con SUNAT (%s): %s", endpoint, e)
        return RespuestaSendBill(ok=False, codigo="RED", descripcion=f"No se pudo conectar con SUNAT: {type(e).__name__}")
    return _parsear(r.content)
