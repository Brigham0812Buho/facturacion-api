"""
Pruebas del endpoint GET /health (Opción C: health check profundo).
No necesita SQL Server: usa SQLite en memoria de conftest.
"""
from tests.conftest import gateway


def test_health_ok_sin_almacen(client):
    h = gateway(perms=("facturacion.comprobantes:ver",))
    r = client.get("/health", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert data["servicio"] == "facturacion-api"
    assert data["estado"] == "ok"
    assert data["componentes"]["db"]["ok"] is True
    assert data["componentes"]["disco"]["ok"] is True
    assert "hora" in data


def test_health_no_requiere_autenticacion(client):
    r = client.get("/health")
    assert r.status_code == 200
