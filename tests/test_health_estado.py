"""/health: 503 si algo está degradado y sin tamaños de disco (el endpoint es público)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import observabilidad as obs

@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(obs, "_check_db", lambda: True)
    monkeypatch.setattr(obs, "_check_almacen", lambda: True)

    app = FastAPI()
    app.include_router(obs.router_salud)
    return TestClient(app)

def test_health_ok_200_sin_tamanos_de_disco(cliente):
    r = cliente.get("/health")
    assert r.status_code == 200
    assert r.json()["estado"] == "ok"
    assert r.json()["componentes"]["disco"] == {"ok": True}

def test_health_db_caida_503(cliente, monkeypatch):
    monkeypatch.setattr(obs, "_check_db", lambda: False)
    r = cliente.get("/health")
    assert r.status_code == 503
    assert r.json()["estado"] == "degradado"
    assert r.json()["componentes"]["db"] == {"ok": False}
