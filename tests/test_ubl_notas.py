"""Estructura del XML UBL 2.1 de las notas (orden de elementos que valida SUNAT)."""
from datetime import datetime
from decimal import Decimal

import pytest

from app.domain.entities.nota import LineaNota, NotaElectronica, TIPO_CREDITO
from app.infrastructure.sunat.settings import Emisor
from app.infrastructure.sunat.ubl_notas import construir_xml_nota

EMISOR = Emisor(ruc="20123456789", razon_social="MI EMPRESA SAC", nombre_comercial="MI EMPRESA",
                direccion="AV. SOL 123", ubigeo="080101")


def _nota(tipo: str) -> NotaElectronica:
    linea = LineaNota(
        producto_id=1, codigo="P001", descripcion="Producto", cantidad=2, valor_unitario=Decimal("50.00"),
        valor_venta=Decimal("100.00"), igv=Decimal("18.00"), isc=Decimal("0"), icbper=Decimal("0"),
        gravado_igv=True, tasa_igv=Decimal("0.18"), tasa_isc=Decimal("0"), icbper_unitario=Decimal("0"),
    )
    return NotaElectronica(
        nota_id=1, tipo=tipo, serie="FC01" if tipo == TIPO_CREDITO else "FD01", numero="00000001",
        fecha_emision=datetime(2026, 12, 4, 10, 0, 0), moneda="PEN",
        motivo_codigo="01" if tipo == TIPO_CREDITO else "02", motivo_descripcion="Motivo",
        factura_tipo="FACTURA", factura_serie="F001", factura_numero="00000001",
        cliente_tipo_documento="RUC", cliente_numero_documento="20987654321", cliente_nombre="CLIENTE SAC",
        cliente_direccion=None, subtotal=Decimal("100.00"), igv=Decimal("18.00"), isc=Decimal("0"),
        icbper=Decimal("0"), total=Decimal("118.00"), lineas=[linea],
    )


def _hijos(root) -> list[str]:
    return [h.tag.split("}")[1] for h in root]


@pytest.mark.parametrize("tipo", [TIPO_CREDITO, "DEBITO"])
def test_note_va_antes_de_document_currency_code(tipo):
    hijos = _hijos(construir_xml_nota(EMISOR, _nota(tipo)))
    assert hijos.index("IssueTime") < hijos.index("Note") < hijos.index("DocumentCurrencyCode")


def test_nota_credito_usa_legal_monetary_total():
    hijos = _hijos(construir_xml_nota(EMISOR, _nota(TIPO_CREDITO)))
    assert hijos[0] == "UBLExtensions"
    assert "LegalMonetaryTotal" in hijos and "RequestedMonetaryTotal" not in hijos
    assert hijos.index("TaxTotal") < hijos.index("LegalMonetaryTotal") < hijos.index("CreditNoteLine")


def test_nota_debito_usa_requested_monetary_total():
    root = construir_xml_nota(EMISOR, _nota("DEBITO"))
    assert root.tag.endswith("}DebitNote")
    hijos = _hijos(root)
    assert "RequestedMonetaryTotal" in hijos and "LegalMonetaryTotal" not in hijos
    assert hijos.index("TaxTotal") < hijos.index("RequestedMonetaryTotal") < hijos.index("DebitNoteLine")
    linea = root.find("{*}DebitNoteLine")
    assert linea.find("{*}DebitedQuantity") is not None
