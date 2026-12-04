"""
Pruebas del endpoint GET /facturas (listado paginado).
"""
from datetime import datetime, timezone
from decimal import Decimal

from app.infrastructure.db.models import Cliente, Factura
from tests.conftest import gateway


def _seed(client, db):
    db.add(Cliente(id=1, tipo_documento="RUC", numero_documento="20512345678", nombre="Bodega San Martin", direccion="-"))
    db.add(Cliente(id=2, tipo_documento="DNI", numero_documento="45678912", nombre="Juan Perez", direccion="-"))
    db.add_all([
        Factura(id=1, cliente_id=1, numero_completo="F001-00000001", estado="ISSUED", total=Decimal("100"),
                tipo_comprobante="FACTURA", fecha=datetime(2026, 11, 30, 22, tzinfo=timezone.utc)),
        Factura(id=2, cliente_id=1, numero_completo="B001-00000002", estado="ISSUED", total=Decimal("50"),
                tipo_comprobante="BOLETA", fecha=datetime(2026, 12, 1, 3, tzinfo=timezone.utc)),
        Factura(id=3, cliente_id=2, numero_completo="F001-00000003", estado="CANCELLED", total=Decimal("200"),
                tipo_comprobante="FACTURA", fecha=datetime(2026, 12, 1, 4, tzinfo=timezone.utc)),
        Factura(id=4, cliente_id=2, numero_completo="B001-00000004", estado="ISSUED", total=Decimal("30"),
                tipo_comprobante="BOLETA", fecha=datetime(2026, 12, 2, 5, tzinfo=timezone.utc)),
    ])
    db.commit()


def test_listar_vacio(client):
    h = gateway(perms=("facturacion.comprobantes:ver",))
    r = client.get("/facturas", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["items"] == []
    assert data["total"] == 0
    assert data["skip"] == 0
    assert data["limit"] == 50


def test_listar_con_paginacion(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 4
    assert len(data["items"]) == 4
    # orden descendente por fecha: id=4 es la más reciente
    assert data["items"][0]["numero_completo"] == "B001-00000004"
    assert data["items"][1]["numero_completo"] == "F001-00000003"

    # página 2 con limit=2
    r = client.get("/facturas?skip=2&limit=2", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 4
    assert len(data["items"]) == 2
    assert data["skip"] == 2
    assert data["limit"] == 2


def test_listar_requiere_permiso_ver(client):
    # Sin permiso facturacion.comprobantes:ver -> 403
    h = gateway(perms=("facturacion.clientes:ver",))
    r = client.get("/facturas", headers=h)
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "FORBIDDEN"


def test_filtro_por_cliente(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas?cliente_id=2", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2
    assert all(i["cliente_id"] == 2 for i in data["items"])


def test_filtro_por_tipo_comprobante(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas?tipo_comprobante=BOLETA", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2
    assert all(i["tipo_comprobante"] == "BOLETA" for i in data["items"])


def test_filtro_por_estado(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas?estado=CANCELLED", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert data["items"][0]["numero_completo"] == "F001-00000003"


def test_busqueda_por_numero_comprobante(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas?q=F001-00000001", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert data["items"][0]["numero_completo"] == "F001-00000001"


def test_busqueda_por_nombre_cliente(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas?q=Bodega", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 2
    assert all(i["cliente_nombre"] == "Bodega San Martin" for i in data["items"])


def test_item_tiene_cliente_nombre(client, db):
    _seed(client, db)
    h = gateway(perms=("facturacion.comprobantes:ver",))

    r = client.get("/facturas?cliente_id=1", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["items"][0]["cliente_nombre"] == "Bodega San Martin"
    # versión ligera: sin items ni sunat
    assert "items" not in data["items"][0]
    assert "sunat" not in data["items"][0]
