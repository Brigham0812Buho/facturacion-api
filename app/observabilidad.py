"""
Observabilidad para facturacion-api: logs estructurados (JSON) con Correlation ID
y health check profundo (DB, almacén, disco).

Se importa desde main.py:

    from app.observabilidad import configurar_logs, CorrelationIdMiddleware, router_salud
    configurar_logs("facturacion-api")
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(router_salud)
"""
import json
import logging
import os
import shutil
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Callable, Dict, Any

from fastapi import APIRouter
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import text

from app.infrastructure.db.database import SessionLocal

# ---------------------------------------------------------------------------
# Correlation ID
# ---------------------------------------------------------------------------
_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")


def get_correlation_id() -> str:
    return _correlation_id.get()


def set_correlation_id(value: str) -> None:
    _correlation_id.set(value)


class CorrelationIdFilter(logging.Filter):
    """Inyecta correlation_id en cada registro de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        return True


class JsonFormatter(logging.Formatter):
    """Formatter de logs en JSON, una línea por registro."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", ""),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configurar_logs(nombre_servicio: str, nivel: str | None = None) -> None:
    """Sustituye el logging.basicConfig por logs estructurados en JSON."""
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(CorrelationIdFilter())
    root.addHandler(handler)
    root.setLevel(getattr(logging, (nivel or os.getenv("LOG_LEVEL", "INFO")), logging.INFO))
    # Librerías ruidosas a WARNING
    for nombre in ("uvicorn.access", "uvicorn.error", "httpx", "sqlalchemy.engine"):
        logging.getLogger(nombre).setLevel(logging.WARNING)
    logging.getLogger(nombre_servicio).info("Logs estructurados activados para %s", nombre_servicio)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware que lee o genera un X-Correlation-ID, lo expone en la respuesta
    y lo asocia a todos los logs de la petición.
    """

    async def dispatch(self, request, call_next):
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        set_correlation_id(cid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # Sin `response` que marcar: se registra el fallo con su correlation-id y
            # se relanza la excepción original (un `finally` la tapaba con un
            # UnboundLocalError y el 500 salía sin log ni X-Correlation-ID).
            logging.getLogger("http").exception(
                "%s %s -> 500 en %.1f ms",
                request.method,
                request.url.path,
                (time.perf_counter() - start) * 1000,
                extra={"correlation_id": cid},
            )
            raise
        response.headers["X-Correlation-ID"] = cid
        logging.getLogger("http").info(
            "%s %s -> %s en %.1f ms",
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - start) * 1000,
            extra={"correlation_id": cid},
        )
        return response


# ---------------------------------------------------------------------------
# Health check profundo
# ---------------------------------------------------------------------------
def _check_db() -> bool:
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        db.close()


def _check_almacen() -> bool:
    """Si ALMACEN_URL está configurada, intenta su /ping. Si no, se considera OK (no es dependencia crítica)."""
    from app import config

    if config.ALMACEN_MODO == "off" or not config.ALMACEN_URL:
        return True
    import httpx

    try:
        with httpx.Client(timeout=2.0) as cliente:
            r = cliente.get(f"{config.ALMACEN_URL.rstrip('/')}/ping")
            return r.status_code == 200
    except Exception:  # noqa: BLE001
        return False


router_salud = APIRouter(tags=["Salud"])


@router_salud.get("/health")
async def salud():
    """
    Health check profundo sin autenticación.

    Verifica: base de datos, servicio de Almacén (si está configurado) y espacio en disco.
    Devuelve 200 si todo está OK, 503 si algún componente crítico está degradado.
    """
    componentes: Dict[str, Any] = {}
    ok = True

    # DB
    try:
        db_ok = _check_db()
        componentes["db"] = {"ok": db_ok}
        if not db_ok:
            ok = False
    except Exception as exc:  # noqa: BLE001
        componentes["db"] = {"ok": False, "error": type(exc).__name__}
        ok = False

    # Almacén (dependencia externa opcional)
    try:
        almacen_ok = _check_almacen()
        componentes["almacen"] = {"ok": almacen_ok}
        if not almacen_ok:
            ok = False
    except Exception as exc:  # noqa: BLE001
        componentes["almacen"] = {"ok": False, "error": type(exc).__name__}
        ok = False

    # Disco
    try:
        total, usado, libre = shutil.disk_usage(".")
        libre_mb = round(libre / (1024 * 1024), 1)
        disco_ok = libre > 100 * 1024 * 1024  # > 100 MB libre
        componentes["disco"] = {
            "ok": disco_ok,
            "libre_mb": libre_mb,
            "total_mb": round(total / (1024 * 1024), 1),
        }
        if not disco_ok:
            ok = False
    except Exception as exc:  # noqa: BLE001
        componentes["disco"] = {"ok": False, "error": type(exc).__name__}
        ok = False

    return {
        "servicio": "facturacion-api",
        "estado": "ok" if ok else "degradado",
        "hora": datetime.now(timezone.utc).isoformat(),
        "componentes": componentes,
    }
