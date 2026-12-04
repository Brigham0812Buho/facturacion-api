"""XML UBL 2.1 de notas de crédito (07) y débito (08)."""
from decimal import Decimal

from lxml import etree

from app.domain.entities.nota import NotaElectronica, TIPO_CREDITO
from .letras import monto_en_letras
from .settings import Emisor
from .ubl import (
    NS,
    SIGNATURE_ID,
    TIPO_DOCUMENTO,
    TIPO_DOC_IDENTIDAD,
    _CAC,
    _CBC,
    _DS,
    _EXT,
    _Builder,
)

NS_CREDITO = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
NS_DEBITO = "urn:oasis:names:specification:ubl:schema:xsd:DebitNote-2"
TIPO_NOTA = {TIPO_CREDITO: "07", "DEBITO": "08"}


def nombre_archivo_nota(emisor: Emisor, n: NotaElectronica) -> str:
    return f"{emisor.ruc}-{TIPO_NOTA[n.tipo]}-{n.serie}-{n.numero}"


def _ns(tipo: str) -> dict:
    mapa = dict(NS)
    mapa[None] = NS_CREDITO if tipo == TIPO_CREDITO else NS_DEBITO
    return mapa


def construir_xml_nota(emisor: Emisor, n: NotaElectronica) -> etree._Element:
    b = _Builder(n.moneda)
    raiz = "CreditNote" if n.tipo == TIPO_CREDITO else "DebitNote"
    root = etree.Element(f"{{{_ns(n.tipo)[None]}}}{raiz}", nsmap=_ns(n.tipo))
    numero_doc = f"{n.serie}-{n.numero}"
    fecha = n.fecha_emision

    ext = b.el(b.el(b.el(root, _EXT + "UBLExtensions"), _EXT + "UBLExtension"), _EXT + "ExtensionContent")
    b.el(ext, _DS + "Signature", Id="placeholder")

    b.cbc(root, "UBLVersionID", "2.1")
    b.cbc(root, "CustomizationID", "2.0")
    b.cbc(root, "ID", numero_doc)
    b.cbc(root, "IssueDate", fecha.strftime("%Y-%m-%d"))
    b.cbc(root, "IssueTime", fecha.strftime("%H:%M:%S"))
    # El esquema UBL 2.1 exige Note antes de DocumentCurrencyCode (si no, SUNAT rechaza el XML).
    b.cbc(root, "Note", monto_en_letras(n.total, n.moneda), languageLocaleID="1000")
    b.cbc(root, "DocumentCurrencyCode", n.moneda)

    # Motivo y documento que modifica
    discrepancia = b.cac(root, "DiscrepancyResponse")
    b.cbc(discrepancia, "ReferenceID", f"{n.factura_serie}-{n.factura_numero}")
    b.cbc(discrepancia, "ResponseCode", n.motivo_codigo)
    b.cbc(discrepancia, "Description", n.motivo_descripcion)

    referencia = b.cac(b.cac(root, "BillingReference"), "InvoiceDocumentReference")
    b.cbc(referencia, "ID", f"{n.factura_serie}-{n.factura_numero}")
    b.cbc(referencia, "DocumentTypeCode", TIPO_DOCUMENTO[n.factura_tipo])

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
    b.cbc(b.cac(party, "PartyIdentification"), "ID", n.cliente_numero_documento,
          schemeID=TIPO_DOC_IDENTIDAD[n.cliente_tipo_documento])
    legal = b.cac(party, "PartyLegalEntity")
    b.cbc(legal, "RegistrationName", n.cliente_nombre)
    if n.cliente_direccion:
        b.cbc(b.cac(b.cac(legal, "RegistrationAddress"), "AddressLine"), "Line", n.cliente_direccion)

    # Impuestos
    gravadas = [l for l in n.lineas if l.gravado_igv]
    exoneradas = [l for l in n.lineas if not l.gravado_igv]
    total_impuestos = b.cac(root, "TaxTotal")
    b.monto(total_impuestos, "TaxAmount", n.igv + n.isc + n.icbper)
    if n.isc > 0:
        b.subtotal(total_impuestos, base=sum((l.valor_venta for l in n.lineas if l.isc > 0), Decimal(0)),
                   impuesto=n.isc, codigo="2000", nombre="ISC", tipo="EXC")
    if gravadas or not exoneradas:
        b.subtotal(total_impuestos, base=sum((l.valor_venta for l in gravadas), Decimal(0)), impuesto=n.igv,
                   codigo="1000", nombre="IGV", tipo="VAT")
    if exoneradas:
        b.subtotal(total_impuestos, base=sum((l.valor_venta for l in exoneradas), Decimal(0)),
                   impuesto=Decimal(0), codigo="9997", nombre="EXO", tipo="VAT")
    if n.icbper > 0:
        b.subtotal(total_impuestos, base=None, impuesto=n.icbper, codigo="7152", nombre="ICBPER", tipo="OTH")

    # CreditNote usa LegalMonetaryTotal; DebitNote, RequestedMonetaryTotal (esquema DebitNote-2).
    total_tag = "LegalMonetaryTotal" if n.tipo == TIPO_CREDITO else "RequestedMonetaryTotal"
    monetario = b.cac(root, total_tag)
    b.monto(monetario, "LineExtensionAmount", n.subtotal)
    b.monto(monetario, "TaxInclusiveAmount", n.total)
    b.monto(monetario, "PayableAmount", n.total)

    etiqueta = "CreditNoteLine" if n.tipo == TIPO_CREDITO else "DebitNoteLine"
    cantidad_tag = "CreditedQuantity" if n.tipo == TIPO_CREDITO else "DebitedQuantity"
    for i, linea in enumerate(n.lineas, start=1):
        nodo = b.cac(root, etiqueta)
        b.cbc(nodo, "ID", i)
        b.cbc(nodo, cantidad_tag, linea.cantidad, unitCode="NIU")
        b.monto(nodo, "LineExtensionAmount", linea.valor_venta)

        precio = (linea.valor_venta + linea.igv + linea.isc) / linea.cantidad
        alt = b.cac(b.cac(nodo, "PricingReference"), "AlternativeConditionPrice")
        b.monto(alt, "PriceAmount", precio)
        b.cbc(alt, "PriceTypeCode", "01")

        impuestos = b.cac(nodo, "TaxTotal")
        b.monto(impuestos, "TaxAmount", linea.igv + linea.isc + linea.icbper)
        if linea.isc > 0:
            b.subtotal(impuestos, base=linea.valor_venta, impuesto=linea.isc, porcentaje=linea.tasa_isc,
                       tier="01", codigo="2000", nombre="ISC", tipo="EXC")
        if linea.gravado_igv:
            b.subtotal(impuestos, base=linea.valor_venta, impuesto=linea.igv,
                       porcentaje=linea.tasa_igv * 100, afectacion="10", codigo="1000", nombre="IGV", tipo="VAT")
        else:
            b.subtotal(impuestos, base=linea.valor_venta, impuesto=Decimal(0), porcentaje=Decimal(0),
                       afectacion="20", codigo="9997", nombre="EXO", tipo="VAT")
        if linea.icbper > 0:
            b.subtotal(impuestos, base=None, impuesto=linea.icbper, unidades=linea.cantidad,
                       por_unidad=linea.icbper_unitario, codigo="7152", nombre="ICBPER", tipo="OTH")

        item = b.cac(nodo, "Item")
        b.cbc(item, "Description", linea.descripcion)
        if linea.codigo:
            b.cbc(b.cac(item, "SellersItemIdentification"), "ID", linea.codigo)
        b.monto(b.cac(nodo, "Price"), "PriceAmount", linea.valor_unitario)

    return root
