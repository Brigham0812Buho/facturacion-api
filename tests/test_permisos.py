"""Token del gateway + permisos `facturacion.pantalla:accion`, y compatibilidad con el token propio."""
from datetime import datetime, timezone
from decimal import Decimal

from app import config
from app.infrastructure.api.reportes import resumen_ventas
from app.infrastructure.db.models import Cliente, Factura
from tests.conftest import gateway, legacy


def test_gateway_permiso_por_pantalla(client):
    h = gateway(perms=("facturacion.clientes:ver",))
    assert client.get("/clientes", headers=h).status_code == 200
    r = client.post("/clientes", json={"tipo_documento": "DNI", "numero_documento": "45678912", "nombre": "Ana"}, headers=h)
    assert r.status_code == 403
    assert r.json()["detail"] == {"code": "FORBIDDEN", "message": "Requiere el permiso facturacion.clientes:editar"}
    for ruta in ("/facturas/1", "/productos/1", "/reportes/ventas-resumen", "/sunat/configuracion", "/facturas/1/sunat"):
        assert client.get(ruta, headers=h).status_code == 403, ruta


def test_gateway_me_y_acceso_al_sistema(client):
    r = client.get("/auth/me", headers=gateway(perms=("facturacion.reportes:ver", "almacen.productos:ver")))
    assert r.status_code == 200
    assert r.json()["permisos"] == ["facturacion.reportes:ver"] and r.json()["usuario"] == "rosa"
    r = client.get("/clientes", headers=gateway(sis=("almacen",)))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "NO_SYSTEM_ACCESS"


def test_gateway_usuario_invalido(client):
    assert client.get("/clientes", headers=gateway(tv=2)).status_code == 401  # accesos cambiaron
    assert client.get("/clientes", headers=gateway(id_=11, tv=1)).status_code == 401  # desactivado
    assert client.get("/clientes", headers=gateway(id_=99)).status_code == 401  # no existe
    assert client.get("/clientes", headers=gateway(iss="otro")).status_code == 401


def test_configurar_sunat(client):
    r = client.put("/sunat/configuracion", json={}, headers=gateway(perms=("facturacion.comprobantes:emitir",)))
    assert r.status_code == 403 and "facturacion.sunat:configurar" in r.text
    # Quien emite puede ver la configuración (no expone la clave SOL).
    assert client.get("/sunat/configuracion", headers=gateway(perms=("facturacion.comprobantes:emitir",))).status_code == 200


def test_token_propio_sigue_valiendo(client, monkeypatch):
    vendedor, admin = legacy(2, "vendedor", "VENDEDOR"), legacy(1, "admin", "ADMIN")
    assert client.get("/clientes", headers=vendedor).status_code == 200
    assert client.put("/sunat/configuracion", json={}, headers=vendedor).status_code == 403
    assert client.get("/auth/me", headers=admin).json()["permisos"][-1] == "facturacion.sunat:configurar"
    monkeypatch.setattr(config, "TOKENS_LEGACY", False)
    assert client.get("/clientes", headers=vendedor).status_code == 401


def test_login_devuelve_permisos(client):
    r = client.post("/auth/login", json={"usuario": "vendedor", "password": "vendedor123"})
    assert r.status_code == 200
    permisos = r.json()["usuario"]["permisos"]
    assert "facturacion.comprobantes:emitir" in permisos and "facturacion.sunat:configurar" not in permisos


def test_api_key(client):
    h = {"X-API-Key": "clave-integracion-123"}
    assert client.get("/clientes", headers=h).status_code == 200
    assert client.put("/sunat/configuracion", json={}, headers=h).status_code == 403


def test_ventas_resumen(client, db):
    db.add(Cliente(id=1, tipo_documento="RUC", numero_documento="20512345678", nombre="Bodega", direccion="-"))
    db.add_all([
        # 1 dic 03:00 UTC = 30 nov 22:00 en Perú
        Factura(id=1, cliente_id=1, numero_completo="F001-1", estado="ISSUED", total=Decimal("10"), fecha=datetime(2026, 12, 1, 3)),
        # 30 nov 04:00 UTC = 29 nov 23:00 en Perú
        Factura(id=2, cliente_id=1, numero_completo="F001-2", estado="ISSUED", total=Decimal("5"), fecha=datetime(2026, 11, 30, 4)),
        Factura(id=3, cliente_id=1, numero_completo="F001-3", estado="CANCELLED", total=Decimal("99"), fecha=datetime(2026, 12, 1, 3)),
        # 1 nov 04:00 UTC = 31 oct en Perú (otro mes)
        Factura(id=4, cliente_id=1, numero_completo="F001-4", estado="ISSUED", total=Decimal("7"), fecha=datetime(2026, 11, 1, 4)),
    ])
    db.commit()
    r = resumen_ventas(db, ahora=datetime(2026, 12, 1, 4, tzinfo=timezone.utc))  # 30 nov 23:00 Perú
    assert (r["hoy_comprobantes"], r["hoy_total"]) == (1, 10.0)
    assert (r["mes_comprobantes"], r["mes_total"]) == (2, 15.0)
    assert r["ultimos"][0]["numero"] == "F001-4" and r["ultimos"][0]["fecha"].endswith("Z")
    assert client.get("/reportes/ventas-resumen", headers=gateway(perms=("facturacion.reportes:ver",))).status_code == 200
