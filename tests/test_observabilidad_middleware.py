"""El middleware de correlation-id no debe tapar la excepción de la ruta."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.observabilidad import CorrelationIdMiddleware


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(CorrelationIdMiddleware)

    @app.get("/falla")
    def falla():
        raise RuntimeError("error-original")

    @app.get("/ok")
    def ok():
        return {"ok": True}

    return app


def test_la_excepcion_original_llega_intacta():
    with pytest.raises(RuntimeError, match="error-original"):
        TestClient(_app()).get("/falla")


def test_el_500_queda_registrado_con_su_correlation_id(caplog):
    with caplog.at_level("ERROR", logger="http"):
        r = TestClient(_app(), raise_server_exceptions=False).get("/falla", headers={"X-Correlation-ID": "cid-500"})
    assert r.status_code == 500
    fallos = [rec for rec in caplog.records if rec.name == "http" and "-> 500" in rec.getMessage()]
    assert fallos and getattr(fallos[0], "correlation_id", None) == "cid-500"


def test_la_respuesta_normal_devuelve_el_correlation_id():
    r = TestClient(_app()).get("/ok", headers={"X-Correlation-ID": "cid-ok"})
    assert r.status_code == 200
    assert r.headers["X-Correlation-ID"] == "cid-ok"
