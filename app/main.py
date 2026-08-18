from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .infrastructure.api import clients, products, invoices

# NOTA: se quitó Base.metadata.create_all(bind=engine).
# El esquema (dbo.Products, dbo.Customers, dbo.Invoices, ...) lo crean
# y mantienen los scripts SQL (01_tables_fixed.sql, 02_seed_data_fixed.sql,
# 03_alter_missing_columns.sql, sp_CrearFactura_fixed.sql), NO SQLAlchemy.
# Dejar create_all() activo volvía a crear un esquema en español paralelo
# cada vez que arrancaba la API.

app = FastAPI(
    title="API de Facturación (Perú)",
    description="API REST para un sistema de facturación peruana con IGV, ISC, ICBPER, sobre SQL Server + sp_CrearFactura.",
    version="0.3.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(clients, prefix="/clientes", tags=["Clientes"])
app.include_router(products, prefix="/productos", tags=["Productos"])
app.include_router(invoices, prefix="/facturas", tags=["Facturas"])


@app.get("/ping")
def ping():
    return {"msg": "pong"}
