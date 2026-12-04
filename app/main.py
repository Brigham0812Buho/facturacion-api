from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.observabilidad import (
    configurar_logs,
    CorrelationIdMiddleware,
    router_salud,
)
from .infrastructure.api import clients, invoices, products
from .infrastructure.api.auth import router as auth_router
from .infrastructure.api.errors import register_exception_handlers
from .infrastructure.api.notas import router as notas_router
from .infrastructure.api.pagos import router as pagos_router
from .infrastructure.api.reportes import router as reportes_router
from .infrastructure.api.security import get_usuario_actual
from .infrastructure.api.sunat import router as sunat_router
from .infrastructure.sunat.settings import validar_env_al_arrancar

configurar_logs("facturacion-api")

# NOTA: no se usa Base.metadata.create_all(bind=engine).
# El esquema (dbo.Products, dbo.Customers, dbo.Invoices, ...) lo crean
# y mantienen los scripts SQL de db/ (01..06), NO SQLAlchemy.

# Si el .env pide SUNAT_MODO=produccion con datos incompletos, no arranca.
validar_env_al_arrancar()

if config.ALMACEN_MODO == "mock" or config.ALMACEN_RESPALDO == "mock":
    logging.getLogger("app").warning(
        "Almacén SIMULADO activo (ALMACEN_MODO=%s, ALMACEN_RESPALDO=%s): solo para desarrollo y demos; "
        "crea en dbo.Products los productos del catálogo demo.", config.ALMACEN_MODO, config.ALMACEN_RESPALDO,
    )

app = FastAPI(
    title="API de Facturación (Perú)",
    description=(
        "API REST para facturación electrónica peruana (IGV, ISC, ICBPER) sobre SQL Server + "
        "sp_CrearFactura, con envío a SUNAT en modo simulación, beta o producción.\n\n"
        "Inicia sesión en POST /auth/login (usuarios demo: admin/admin123, vendedor/vendedor123) "
        "y usa el token con el botón **Authorize**."
    ),
    version="0.5.0",
)

app.add_middleware(CorrelationIdMiddleware)

if config.CORS_ORIGINS:
    # La autenticación va por header (Bearer / X-API-Key), no por cookies: no
    # hace falta allow_credentials. Solo se aceptan los orígenes configurados.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Correlation-ID"],
        expose_headers=["X-Catalogo-Origen", "X-Correlation-ID"],
    )

register_exception_handlers(app)
app.include_router(router_salud)

_auth = [Depends(get_usuario_actual)]
app.include_router(auth_router, prefix="/auth", tags=["Autenticación"])
app.include_router(clients, prefix="/clientes", tags=["Clientes"], dependencies=_auth)
app.include_router(products, prefix="/productos", tags=["Productos"], dependencies=_auth)
app.include_router(invoices, prefix="/facturas", tags=["Facturas"], dependencies=_auth)
app.include_router(sunat_router)  # cada ruta declara su propio permiso
app.include_router(pagos_router)  # cobros Izipay / terminal de prueba
app.include_router(notas_router)  # notas de crédito y débito
app.include_router(reportes_router)


@app.get("/ping")
def ping():
    return {"msg": "pong", "almacen": config.ALMACEN_MODO}
