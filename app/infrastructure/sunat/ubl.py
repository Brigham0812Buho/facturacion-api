"""
Generación y firma del XML UBL 2.1 (Factura 01 / Boleta 03) según el
formato de SUNAT para comprobantes electrónicos.

Limitaciones conocidas (ver README):
- Solo operaciones de venta interna (tipo de operación 0101), pago al contado.
- Productos no gravados se informan como EXONERADOS (afectación 20).
- El SP calcula el IGV sin incluir el ISC en la base; SUNAT exige incluirlo,
  así que comprobantes con ISC > 0 pueden ser rechazados hasta corregir el SP.
"""
from datetime import timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from lxml import etree
from signxml import XMLSigner, methods

from app.domain.entities.sunat import ComprobanteElectronico, LineaComprobante
from .certificado import Certificado
from .letras import monto_en_letras
from .settings import Emisor

NS = {
    None: "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}
_CAC, _CBC, _EXT, _DS = (f"{{{NS[p]}}}" for p in ("cac", "cbc", "ext", "ds"))

TIPO_DOCUMENTO = {"FACTURA": "01", "BOLETA": "03"}
TIPO_DOC_IDENTIDAD = {"RUC": "6", "DNI": "1"}
SIGNATURE_ID = "SignSUNAT"
_HORA_PERU = timezone(timedelta(hours=-5))
_C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"


def _m(valor: Decimal) -> str:
    return str(Decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _pct(tasa: Decimal) -> str:
    return str(Decimal(tasa).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize())


def nombre_archivo(emisor: Emisor, c: ComprobanteElectronico) -> str:
    """RUC-TT-SERIE-NUMERO, p. ej. 20000000001-01-F001-1 (sin ceros a la izquierda)."""
    return f"{emisor.ruc}-{TIPO_DOCUMENTO[c.tipo]}-{c.serie}-{c.numero}"


class _Builder:
    def __init__(self, moneda: str):
        self.moneda = moneda

    def el(self, padre, tag: str, texto=None, **attrs):
        nodo = etree.SubElement(padre, tag, {k: str(v) for k, v in attrs.items()})
        if texto is not None:
            nodo.text = str(texto)
        return nodo

    def cbc(self, padre, nombre: str, texto=None, **attrs):
        return self.el(padre, _CBC + nombre, texto, **attrs)

    def cac(self, padre, nombre: str):
        return self.el(padre, _CAC + nombre)

    def monto(self, padre, nombre: str, valor: Decimal):
        return self.cbc(padre, nombre, _m(valor), currencyID=self.moneda)

    def tax_scheme(self, categoria, codigo: str, nombre: str, tipo: str):
        scheme = self.cac(categoria, "TaxScheme")
        self.cbc(scheme, "ID", codigo)
        self.cbc(scheme, "Name", nombre)
        self.cbc(scheme, "TaxTypeCode", tipo)

    def subtotal(self, padre, *, base: Decimal | None, impuesto: Decimal, codigo: str, nombre: str,
                 tipo: str, porcentaje: Decimal | None = None, afectacion: str | None = None,
                 tier: str | None = None, unidades: int | None = None, por_unidad: Decimal | None = None):
        sub = self.cac(padre, "TaxSubtotal")
        if base is not None:
            self.monto(sub, "TaxableAmount", base)
        self.monto(sub, "TaxAmount", impuesto)
        if unidades is not None:
            self.cbc(sub, "BaseUnitMeasure", unidades, unitCode="NIU")
        cat = self.cac(sub, "TaxCategory")
        if porcentaje is not None:
            self.cbc(cat, "Percent", _pct(porcentaje))
        if por_unidad is not None:
            self.monto(cat, "PerUnitAmount", por_unidad)
        if afectacion is not None:
            self.cbc(cat, "TaxExemptionReasonCode", afectacion)
        if tier is not None:
            self.cbc(cat, "TierRange", tier)
        self.tax_scheme(cat, codigo, nombre, tipo)


def construir_xml(emisor: Emisor, c: ComprobanteElectronico) -> etree._Element:
    b = _Builder(c.moneda)
    numero_doc = f"{c.serie}-{c.numero}"
    fecha = c.fecha_emision

    root = etree.Element(f"{{{NS[None]}}}Invoice", nsmap=NS)

    # Firma: va dentro de UBLExtensions (signxml reemplaza el placeholder).
    ext = b.el(b.el(b.el(root, _EXT + "UBLExtensions"), _EXT + "UBLExtension"), _EXT + "ExtensionContent")
    b.el(ext, _DS + "Signature", Id="placeholder")

    b.cbc(root, "UBLVersionID", "2.1")
    b.cbc(root, "CustomizationID", "2.0")
    b.cbc(root, "ID", numero_doc)
    b.cbc(root, "IssueDate", fecha.strftime("%Y-%m-%d"))
    b.cbc(root, "IssueTime", fecha.strftime("%H:%M:%S"))
    b.cbc(root, "InvoiceTypeCode", TIPO_DOCUMENTO[c.tipo], listID="0101")
    b.cbc(root, "Note", monto_en_letras(c.total, c.moneda), languageLocaleID="1000")
    b.cbc(root, "DocumentCurrencyCode", c.moneda)

    # Referencia a la firma
    firma = b.cac(root, "Signature")
    b.cbc(firma, "ID", SIGNATURE_ID)
    parte = b.cac(firma, "SignatoryParty")
    b.cbc(b.cac(parte, "PartyIdentification"), "ID", emisor.ruc)
    b.cbc(b.cac(parte, "PartyName"), "Name", emisor.razon_social)
    b.cbc(b.cac(b.cac(firma, "DigitalSignatureAttachment"), "ExternalReference"), "URI", f"#{SIGNATURE_ID}")

    # Emisor
    party = b.cac(b.cac(root, "AccountingSupplierParty"), "Party")
    b.cbc(b.cac(party, "PartyIdentification"), "ID", emisor.ruc, schemeID="6")
    b.cbc(b.cac(party, "PartyName"), "Name", emisor.nombre_comercial)
    legal = b.cac(party, "PartyLegalEntity")
    b.cbc(legal, "RegistrationName", emisor.razon_social)
    direccion = b.cac(legal, "RegistrationAddress")
    b.cbc(direccion, "ID", emisor.ubigeo)
    b.cbc(direccion, "AddressTypeCode", emisor.cod_establecimiento)
    b.cbc(b.cac(direccion, "AddressLine"), "Line", emisor.direccion)
    b.cbc(b.cac(direccion, "Country"), "IdentificationCode", "PE")

    # Cliente
    party = b.cac(b.cac(root, "AccountingCustomerParty"), "Party")
    b.cbc(b.cac(party, "PartyIdentification"), "ID", c.cliente_numero_documento,
          schemeID=TIPO_DOC_IDENTIDAD[c.cliente_tipo_documento])
    legal = b.cac(party, "PartyLegalEntity")
    b.cbc(legal, "RegistrationName", c.cliente_nombre)
    if c.cliente_direccion:
        b.cbc(b.cac(b.cac(legal, "RegistrationAddress"), "AddressLine"), "Line", c.cliente_direccion)

    # Forma de pago (obligatoria en facturas desde 2021)
    pago = b.cac(root, "PaymentTerms")
    b.cbc(pago, "ID", "FormaPago")
    b.cbc(pago, "PaymentMeansID", "Contado")

    # Totales de impuestos
    gravadas = [l for l in c.lineas if l.gravado_igv]
    exoneradas = [l for l in c.lineas if not l.gravado_igv]
    total = b.cac(root, "TaxTotal")
    b.monto(total, "TaxAmount", c.igv + c.isc + c.icbper)
    if c.isc > 0:
        b.subtotal(total, base=sum((l.valor_venta for l in c.lineas if l.isc > 0), Decimal(0)),
                   impuesto=c.isc, codigo="2000", nombre="ISC", tipo="EXC")
    if gravadas or not exoneradas:
        b.subtotal(total, base=sum((l.valor_venta for l in gravadas), Decimal(0)), impuesto=c.igv,
                   codigo="1000", nombre="IGV", tipo="VAT")
    if exoneradas:
        b.subtotal(total, base=sum((l.valor_venta for l in exoneradas), Decimal(0)), impuesto=Decimal(0),
                   codigo="9997", nombre="EXO", tipo="VAT")
    if c.icbper > 0:
        b.subtotal(total, base=None, impuesto=c.icbper, codigo="7152", nombre="ICBPER", tipo="OTH")

    monetario = b.cac(root, "LegalMonetaryTotal")
    b.monto(monetario, "LineExtensionAmount", c.subtotal)
    b.monto(monetario, "TaxInclusiveAmount", c.total)
    b.monto(monetario, "PayableAmount", c.total)

    for i, linea in enumerate(c.lineas, start=1):
        _linea(b, root, i, linea)

    return root


def _linea(b: _Builder, root, indice: int, l: LineaComprobante) -> None:
    nodo = b.cac(root, "InvoiceLine")
    b.cbc(nodo, "ID", indice)
    b.cbc(nodo, "InvoicedQuantity", l.cantidad, unitCode="NIU")
    b.monto(nodo, "LineExtensionAmount", l.valor_venta)

    # Precio unitario con impuestos (IGV + ISC), catálogo 16 código 01
    precio = (l.valor_venta + l.igv + l.isc) / l.cantidad
    alt = b.cac(b.cac(nodo, "PricingReference"), "AlternativeConditionPrice")
    b.monto(alt, "PriceAmount", precio)
    b.cbc(alt, "PriceTypeCode", "01")

    impuestos = b.cac(nodo, "TaxTotal")
    b.monto(impuestos, "TaxAmount", l.igv + l.isc + l.icbper)
    if l.isc > 0:
        b.subtotal(impuestos, base=l.valor_venta, impuesto=l.isc, porcentaje=l.tasa_isc,
                   tier="01", codigo="2000", nombre="ISC", tipo="EXC")
    if l.gravado_igv:
        b.subtotal(impuestos, base=l.valor_venta, impuesto=l.igv, porcentaje=l.tasa_igv * 100,
                   afectacion="10", codigo="1000", nombre="IGV", tipo="VAT")
    else:
        b.subtotal(impuestos, base=l.valor_venta, impuesto=Decimal(0), porcentaje=Decimal(0),
                   afectacion="20", codigo="9997", nombre="EXO", tipo="VAT")
    if l.icbper > 0:
        b.subtotal(impuestos, base=None, impuesto=l.icbper, unidades=l.cantidad,
                   por_unidad=l.icbper_unitario, codigo="7152", nombre="ICBPER", tipo="OTH")

    item = b.cac(nodo, "Item")
    b.cbc(item, "Description", l.descripcion)
    b.cbc(b.cac(item, "SellersItemIdentification"), "ID", l.codigo)
    b.monto(b.cac(nodo, "Price"), "PriceAmount", l.valor_unitario)


def firmar(root: etree._Element, certificado: Certificado) -> tuple[bytes, str]:
    """Firma (XMLDSig enveloped, RSA-SHA256). Devuelve (xml_bytes, hash/DigestValue)."""
    signer = XMLSigner(
        method=methods.enveloped,
        signature_algorithm="rsa-sha256",
        digest_algorithm="sha256",
        c14n_algorithm=_C14N,
    )
    firmado = signer.sign(root, key=certificado.key_pem, cert=certificado.cert_pem.decode())
    firma = firmado.find(f".//{_DS}Signature")
    # El Id de ds:Signature no entra en el digest (la transformación enveloped
    # excluye toda la firma), así que se puede fijar después de firmar.
    firma.set("Id", SIGNATURE_ID)
    hash_cpe = firmado.findtext(f".//{_DS}DigestValue")
    xml = etree.tostring(firmado, xml_declaration=True, encoding="UTF-8")
    return xml, hash_cpe


def hora_peru(fecha_utc):
    """Las fechas en BD están en UTC (SYSUTCDATETIME); SUNAT espera la hora de Perú."""
    if fecha_utc.tzinfo is None:
        fecha_utc = fecha_utc.replace(tzinfo=timezone.utc)
    return fecha_utc.astimezone(_HORA_PERU)
