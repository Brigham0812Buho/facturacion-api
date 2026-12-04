"""Pruebas de cobros (Izipay en modo prueba) y notas de crédito/débito."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.infrastructure.db.models import Cliente, Factura, FacturaItem, Producto
from tests.conftest import gateway

EMITIR = gateway(perms=("facturacion.comprobantes:ver", "facturacion.comprobantes:emitir"))
ANULAR = gateway(perms=("facturacion.comprobantes:ver", "facturacion.comprobantes:anular"))


def _seed(db):
    db.add(Cliente(id=1, tipo_documento="RUC", numero_documento="20512345671", nombre="Bodega San Martin"))
    db.add(Producto(id=1, codigo="P-001", descripcion="Agua mineral", precio=Decimal("50.00"), stock=10,
                    activo=True, gravado_igv=True, producto_igv_rate=Decimal("0.18")))
    db.add(Producto(id=2, codigo="P-002", descripcion="Galleta", precio=Decimal("9.00"), stock=10,
                    activo=True, gravado_igv=True, producto_igv_rate=Decimal("0.18")))
    db.add_all([
        Factura(id=1, cliente_id=1, numero_completo="F001-00000001", tipo_comprobante="FACTURA",
                estado="ISSUED", moneda="PEN", subtotal=Decimal("100.00"), igv=Decimal("18.00"),
                total=Decimal("118.00"), fecha=datetime(2026, 12, 1, 12, tzinfo=timezone.utc)),
        Factura(id=2, cliente_id=1, numero_completo="B001-00000002", tipo_comprobante="BOLETA",
                estado="ISSUED", moneda="PEN", subtotal=Decimal("84.75"), igv=Decimal("15.25"),
                total=Decimal("100.00"), fecha=datetime(2026, 12, 1, 13, tzinfo=timezone.utc)),
    ])
    db.add_all([
        FacturaItem(id=1, factura_id=1, producto_id=1, cantidad=2, precio_unitario=Decimal("50.00"),
                    importe=Decimal("100.00"), igv=Decimal("18.00")),
        FacturaItem(id=2, factura_id=2, producto_id=2, cantidad=1, precio_unitario=Decimal("84.75"),
                    importe=Decimal("84.75"), igv=Decimal("15.25")),
    ])
    db.commit()


def test_pago_tarjeta_aprobado_y_saldo(client, db):
    _seed(db)
    r = client.post("/facturas/1/pagos", json={}, headers=EMITIR)
    assert r.status_code == 201, r.text
    datos = r.json()
    assert datos["simulado"] is True
    assert datos["pago"]["estado"] == "PENDIENTE"
    pago_id = datos["pago"]["id"]

    r = client.post(f"/pagos/{pago_id}/tarjeta", json={
        "numero": "4111 1111 1111 1111", "vencimiento": "12/30", "cvv": "123",
        "titular": "JUAN PEREZ", "cuotas": 1,
    }, headers=EMITIR)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "APROBADO"
    assert r.json()["marca"] == "VISA"
    assert r.json()["ultimos4"] == "1111"

    r = client.get("/facturas/1/estado-cuenta", headers=EMITIR)
    assert r.status_code == 200
    cuenta = r.json()
    assert cuenta["pagado"] == 118.0
    assert cuenta["saldo"] == 0.0
    assert len(cuenta["pagos"]) == 1

    # Ya no queda saldo: no se puede iniciar otro cobro.
    r = client.post("/facturas/1/pagos", json={}, headers=EMITIR)
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "INVALID_AMOUNT"


def test_pago_rechazado_no_descuenta_saldo(client, db):
    _seed(db)
    r = client.post("/facturas/2/pagos", json={"monto": 50}, headers=EMITIR)
    pago_id = r.json()["pago"]["id"]
    r = client.post(f"/pagos/{pago_id}/tarjeta", json={
        "numero": "4000 0000 0000 0002", "vencimiento": "12/30", "cvv": "123",
        "titular": "JUAN PEREZ",
    }, headers=EMITIR)
    assert r.status_code == 200
    assert r.json()["estado"] == "RECHAZADO"
    assert r.json()["error_codigo"] == "51"

    cuenta = client.get("/facturas/2/estado-cuenta", headers=EMITIR).json()
    assert cuenta["saldo"] == 100.0


def test_anular_pago_restaura_saldo(client, db):
    _seed(db)
    pago_id = client.post("/facturas/1/pagos", json={}, headers=EMITIR).json()["pago"]["id"]
    client.post(f"/pagos/{pago_id}/tarjeta", json={
        "numero": "4111111111111111", "vencimiento": "12/30", "cvv": "123", "titular": "ANA",
    }, headers=EMITIR)
    r = client.post(f"/pagos/{pago_id}/anular", headers=ANULAR)
    assert r.status_code == 200
    assert r.json()["estado"] == "ANULADO"
    assert client.get("/facturas/1/estado-cuenta", headers=EMITIR).json()["saldo"] == 118.0


def test_tarjeta_invalida(client, db):
    _seed(db)
    pago_id = client.post("/facturas/1/pagos", json={}, headers=EMITIR).json()["pago"]["id"]
    r = client.post(f"/pagos/{pago_id}/tarjeta", json={
        "numero": "1234", "vencimiento": "12/30", "cvv": "123", "titular": "ANA",
    }, headers=EMITIR)
    assert r.status_code == 422
    detalle = r.json()["detail"]
    if isinstance(detalle, dict):
        assert detalle["code"] == "INVALID_CARD"


def test_pago_requiere_permiso(client, db):
    _seed(db)
    solo_ver = gateway(perms=("facturacion.comprobantes:ver",))
    r = client.post("/facturas/1/pagos", json={}, headers=solo_ver)
    assert r.status_code == 403


def test_nota_credito_total(client, db):
    _seed(db)
    r = client.post("/facturas/1/notas", json={
        "tipo": "CREDITO", "motivo_codigo": "01", "motivo_descripcion": "Anulación total",
    }, headers=EMITIR)
    assert r.status_code == 201, r.text
    nota = r.json()
    assert nota["tipo"] == "CREDITO"
    assert nota["serie"] == "FC01"
    assert nota["numero"] == "00000001"
    assert nota["total"] == 118.0
    assert len(nota["lineas"]) == 1
    assert nota["sunat"]["estado"] == "PENDIENTE"

    cuenta = client.get("/facturas/1/estado-cuenta", headers=EMITIR).json()
    assert cuenta["notas_credito"] == 118.0
    assert cuenta["saldo"] == 0.0

    # La anulación deja la factura ANULADA: no admite otra nota.
    r = client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "01"}, headers=EMITIR)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "INVALID_NOTE"
    assert "anulada" in r.json()["detail"]["message"]


def test_nota_credito_parcial_y_debito(client, db):
    _seed(db)
    r = client.post("/facturas/1/notas", json={
        "tipo": "CREDITO", "motivo_codigo": "07", "items": [{"producto_id": 1, "cantidad": 1}],
    }, headers=EMITIR)
    assert r.status_code == 201
    assert r.json()["total"] == 59.0

    r = client.post("/facturas/1/notas", json={
        "tipo": "DEBITO", "motivo_codigo": "01", "monto": 11.80,
    }, headers=EMITIR)
    assert r.status_code == 201, r.text
    debito = r.json()
    assert debito["serie"] == "FD01"
    assert debito["total"] == 11.8

    cuenta = client.get("/facturas/1/estado-cuenta", headers=EMITIR).json()
    assert cuenta["notas_credito"] == 59.0
    assert cuenta["notas_debito"] == 11.8
    assert cuenta["saldo"] == 70.8


def test_nota_motivo_invalido(client, db):
    _seed(db)
    r = client.post("/facturas/1/notas", json={"tipo": "DEBITO", "motivo_codigo": "07"}, headers=EMITIR)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "INVALID_NOTE"


def test_nota_simular_y_descargar_xml(client, db):
    _seed(db)
    nota_id = client.post("/facturas/1/notas", json={
        "tipo": "CREDITO", "motivo_codigo": "06",
    }, headers=EMITIR).json()["id"]

    r = client.post(f"/notas/{nota_id}/enviar-sunat", headers=EMITIR)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "SIMULADO"
    assert r.json()["tiene_xml"] is True

    r = client.get(f"/notas/{nota_id}/sunat/xml", headers=EMITIR)
    assert r.status_code == 200
    xml = r.content.decode()
    assert "CreditNote" in xml
    assert "FC01-1" in xml or "FC01-00000001" in xml
    assert "ResponseCode>06<" in xml

def test_eventos_outbox_de_pago_y_nota(client, db):
    import json as _json

    from app.infrastructure.db.models import OutboxEvento

    _seed(db)
    pago_id = client.post("/facturas/1/pagos", json={}, headers=EMITIR).json()["pago"]["id"]
    r = client.post(f"/pagos/{pago_id}/tarjeta", json={
        "numero": "4111111111111111", "vencimiento": "12/30", "cvv": "123", "titular": "ANA",
    }, headers=EMITIR)
    assert r.json()["estado"] == "APROBADO"

    r = client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "09", "monto": 10},
                    headers=EMITIR)
    assert r.status_code == 201

    eventos = db.query(OutboxEvento).order_by(OutboxEvento.ocurrido_en).all()
    tipos = [e.tipo for e in eventos]
    assert "pago.aprobado" in tipos
    assert "nota.emitida" in tipos
    assert all(e.publicado_en is None for e in eventos)

    pago_evt = next(e for e in eventos if e.tipo == "pago.aprobado")
    datos = _json.loads(pago_evt.payload)
    assert pago_evt.agregado_tipo == "Payment"
    assert datos["factura_id"] == 1 and datos["estado"] == "APROBADO"
    assert datos["ultimos4"] == "1111"

    nota_evt = next(e for e in eventos if e.tipo == "nota.emitida")
    datos_nota = _json.loads(nota_evt.payload)
    assert datos_nota["tipo"] == "CREDITO"
    assert datos_nota["numero"].startswith("FC01-")


def test_evento_pago_rechazado_y_anulado(client, db):
    import json as _json

    from app.infrastructure.db.models import OutboxEvento

    _seed(db)
    pago_id = client.post("/facturas/2/pagos", json={"monto": 20}, headers=EMITIR).json()["pago"]["id"]
    r = client.post(f"/pagos/{pago_id}/tarjeta", json={
        "numero": "4000000000000002", "vencimiento": "12/30", "cvv": "123", "titular": "ANA",
    }, headers=EMITIR)
    assert r.json()["estado"] == "RECHAZADO"

    pago_id2 = client.post("/facturas/2/pagos", json={"monto": 20}, headers=EMITIR).json()["pago"]["id"]
    client.post(f"/pagos/{pago_id2}/tarjeta", json={
        "numero": "4111111111111111", "vencimiento": "12/30", "cvv": "123", "titular": "ANA",
    }, headers=EMITIR)
    client.post(f"/pagos/{pago_id2}/anular", headers=ANULAR)

    eventos = db.query(OutboxEvento).order_by(OutboxEvento.ocurrido_en).all()
    tipos = [e.tipo for e in eventos]
    assert "pago.rechazado" in tipos
    assert "pago.aprobado" in tipos
    assert "pago.anulado" in tipos
    rechazado = next(e for e in eventos if e.tipo == "pago.rechazado")
    assert _json.loads(rechazado.payload)["error_codigo"] == "51"


# ---------- Confirmación de Izipay y sobrepago ----------
CLAVE_HMAC = "clave-hmac-de-prueba"


def _confirmacion(referencia: str, centimos: int, moneda: str = "PEN", clave: str = CLAVE_HMAC) -> dict:
    import hashlib
    import hmac
    import json as _json

    respuesta = _json.dumps({
        "orderStatus": "PAID",
        "orderDetails": {"orderId": referencia, "orderTotalAmount": centimos, "orderCurrency": moneda},
        "transactions": [{"status": "CAPTURED", "uuid": "TX-1", "installmentNumber": 1}],
    })
    firma = hmac.new(clave.encode(), respuesta.encode(), hashlib.sha256).hexdigest()
    return {"kr-answer": respuesta, "kr-hash": firma}


def _pago_pendiente(client, factura_id: int, monto=None) -> dict:
    cuerpo = {} if monto is None else {"monto": monto}
    return client.post(f"/facturas/{factura_id}/pagos", json=cuerpo, headers=EMITIR).json()["pago"]


def test_confirmacion_sin_clave_hmac_se_rechaza(client, db, monkeypatch):
    """Sin IZIPAY_HASH_KEY no hay con qué autenticar la confirmación: ni en sandbox se acepta."""
    from app import config

    monkeypatch.setattr(config, "IZIPAY_HASH_KEY", None)
    _seed(db)
    pago = _pago_pendiente(client, 1)

    r = client.post(f"/pagos/izipay/confirmacion?pago_id={pago['id']}", json={
        "kr-answer": '{"orderStatus":"PAID","transactions":[{"status":"CAPTURED"}]}', "kr-hash": "x",
    })

    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "INVALID_SIGNATURE"
    assert client.get(f"/pagos/{pago['id']}", headers=EMITIR).json()["estado"] == "PENDIENTE"


def test_confirmacion_firmada_aprueba_el_pago_de_su_orden(client, db, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "IZIPAY_HASH_KEY", CLAVE_HMAC)
    _seed(db)
    pago = _pago_pendiente(client, 1)

    r = client.post("/pagos/izipay/confirmacion", json=_confirmacion(pago["referencia"], 11800))

    assert r.status_code == 200, r.text
    assert r.json()["id"] == pago["id"]
    assert r.json()["estado"] == "APROBADO"


def test_confirmacion_de_un_pago_no_se_aplica_a_otro(client, db, monkeypatch):
    """Una respuesta firmada de un pago chico no aprueba otro pago cambiando ?pago_id."""
    from app import config

    monkeypatch.setattr(config, "IZIPAY_HASH_KEY", CLAVE_HMAC)
    _seed(db)
    chico = _pago_pendiente(client, 2, monto=1)
    grande = _pago_pendiente(client, 1)

    r = client.post(f"/pagos/izipay/confirmacion?pago_id={grande['id']}",
                    json=_confirmacion(chico["referencia"], 100))

    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "PAYMENT_MISMATCH"
    assert client.get(f"/pagos/{grande['id']}", headers=EMITIR).json()["estado"] == "PENDIENTE"


@pytest.mark.parametrize("centimos, moneda", [(100, "PEN"), (11800, "USD")])
def test_confirmacion_con_otro_importe_o_moneda_se_rechaza(client, db, monkeypatch, centimos, moneda):
    from app import config

    monkeypatch.setattr(config, "IZIPAY_HASH_KEY", CLAVE_HMAC)
    _seed(db)
    pago = _pago_pendiente(client, 1)

    r = client.post("/pagos/izipay/confirmacion", json=_confirmacion(pago["referencia"], centimos, moneda))

    assert r.status_code == 422
    assert client.get(f"/pagos/{pago['id']}", headers=EMITIR).json()["estado"] == "PENDIENTE"


def test_confirmacion_con_firma_de_otra_clave_se_rechaza(client, db, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "IZIPAY_HASH_KEY", CLAVE_HMAC)
    _seed(db)
    pago = _pago_pendiente(client, 1)

    r = client.post("/pagos/izipay/confirmacion", json=_confirmacion(pago["referencia"], 11800, clave="otra"))

    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "INVALID_SIGNATURE"


def test_dos_pagos_pendientes_por_el_total_no_cobran_dos_veces_en_efectivo(client, db):
    _seed(db)
    primero = _pago_pendiente(client, 1)
    segundo = _pago_pendiente(client, 1)

    assert client.post(f"/pagos/{primero['id']}/efectivo", headers=EMITIR).status_code == 200
    r = client.post(f"/pagos/{segundo['id']}/efectivo", headers=EMITIR)

    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "INVALID_AMOUNT"
    cuenta = client.get("/facturas/1/estado-cuenta", headers=EMITIR).json()
    assert cuenta["pagado"] == 118.0
    assert cuenta["saldo"] == 0.0


def test_dos_pagos_pendientes_por_el_total_no_cobran_dos_veces_con_tarjeta(client, db):
    _seed(db)
    primero = _pago_pendiente(client, 1)
    segundo = _pago_pendiente(client, 1)
    tarjeta = {"numero": "4111111111111111", "vencimiento": "12/30", "cvv": "123", "titular": "ANA"}

    assert client.post(f"/pagos/{primero['id']}/tarjeta", json=tarjeta, headers=EMITIR).status_code == 200
    r = client.post(f"/pagos/{segundo['id']}/tarjeta", json=tarjeta, headers=EMITIR)

    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "INVALID_AMOUNT"
    assert client.get(f"/pagos/{segundo['id']}", headers=EMITIR).json()["estado"] == "PENDIENTE"


def test_abono_parcial_que_aun_cabe_se_cobra(client, db):
    _seed(db)
    primero = _pago_pendiente(client, 1, monto=100)
    segundo = _pago_pendiente(client, 1, monto=18)

    assert client.post(f"/pagos/{primero['id']}/efectivo", headers=EMITIR).status_code == 200
    assert client.post(f"/pagos/{segundo['id']}/efectivo", headers=EMITIR).status_code == 200
    assert client.get("/facturas/1/estado-cuenta", headers=EMITIR).json()["saldo"] == 0.0

# ---------- Notas de crédito: stock, acumulado y anulación ----------
def _stock(db, producto_id: int) -> int:
    db.expire_all()
    return db.get(Producto, producto_id).stock


def test_anulacion_devuelve_el_stock_local_y_anula_la_factura(client, db):
    _seed(db)
    antes = _stock(db, 1)

    r = client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "01"}, headers=EMITIR)

    assert r.status_code == 201, r.text
    assert r.json()["almacen"]["estado"] == "NO_APLICA"  # sin servicio de Almacén en las pruebas
    assert _stock(db, 1) == antes + 2
    db.expire_all()
    assert db.get(Factura, 1).estado == "ANULADA"


def test_un_item_no_se_acredita_dos_veces(client, db):
    _seed(db)
    nota = {"tipo": "CREDITO", "motivo_codigo": "07", "items": [{"producto_id": 1, "cantidad": 2}]}
    assert client.post("/facturas/1/notas", json=nota, headers=EMITIR).status_code == 201

    nota["items"] = [{"producto_id": 1, "cantidad": 1}]
    r = client.post("/facturas/1/notas", json=nota, headers=EMITIR)

    assert r.status_code == 422
    assert "ya se acreditaron 2" in r.json()["detail"]["message"]
    assert _stock(db, 1) == 12  # 10 + 2 de la primera nota, nada de la segunda


def test_devoluciones_unitarias_suman_exacto_sin_centimo_de_mas(client, db):
    """6 unidades por 100.00 + 18.00: cada sexto redondea a 16.67, seis darían 100.02 y la
    última quedaba bloqueada por superar el total. La última toma el resto exacto."""
    _seed(db)
    db.add(Factura(id=3, cliente_id=1, numero_completo="F001-00000003", tipo_comprobante="FACTURA",
                   estado="ISSUED", moneda="PEN", subtotal=Decimal("100.00"), igv=Decimal("18.00"),
                   total=Decimal("118.00"), fecha=datetime(2026, 12, 2, 12, tzinfo=timezone.utc)))
    db.add(FacturaItem(id=3, factura_id=3, producto_id=2, cantidad=6, precio_unitario=Decimal("16.6667"),
                       importe=Decimal("100.00"), igv=Decimal("18.00")))
    db.commit()

    totales = []
    for _ in range(6):
        r = client.post("/facturas/3/notas", json={
            "tipo": "CREDITO", "motivo_codigo": "07", "items": [{"producto_id": 2, "cantidad": 1}],
        }, headers=EMITIR)
        assert r.status_code == 201, r.text
        totales.append(Decimal(str(r.json()["total"])))

    assert sum(totales) == Decimal("118.00")
    assert client.get("/facturas/3/estado-cuenta", headers=EMITIR).json()["saldo"] == 0.0


@pytest.mark.parametrize("extra", [{"items": [{"producto_id": 1, "cantidad": 1}]}, {"monto": 10}])
def test_anulacion_con_items_o_monto_se_rechaza(client, db, extra):
    _seed(db)
    r = client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "01", **extra},
                    headers=EMITIR)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "INVALID_NOTE"


def test_devolucion_por_item_sin_items_se_rechaza(client, db):
    _seed(db)
    r = client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "07"}, headers=EMITIR)
    assert r.status_code == 422


def test_factura_anulada_no_admite_nota_de_debito(client, db):
    _seed(db)
    client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "06"}, headers=EMITIR)
    r = client.post("/facturas/1/notas", json={"tipo": "DEBITO", "motivo_codigo": "01", "monto": 5},
                    headers=EMITIR)
    assert r.status_code == 422
    assert "anulada" in r.json()["detail"]["message"]


def test_nota_por_monto_no_mueve_stock(client, db):
    _seed(db)
    antes = _stock(db, 1)
    r = client.post("/facturas/1/notas", json={"tipo": "CREDITO", "motivo_codigo": "09", "monto": 10},
                    headers=EMITIR)
    assert r.status_code == 201
    assert r.json()["almacen"]["estado"] == "NO_APLICA"
    assert _stock(db, 1) == antes