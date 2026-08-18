# Módulo de Facturación — Mini-ERP (Perú)

Este proyecto es el **módulo de Facturación** de un mini-ERP compuesto
por varios servicios independientes. Es una API en FastAPI sobre SQL
Server. La lógica de negocio (validar stock, calcular IGV/ISC/ICBPER,
generar serie/correlativo, descontar stock, registrar movimiento) vive
**en `dbo.sp_CrearFactura`**, no en Python — la API arma los datos,
llama al SP y traduce su resultado a HTTP.

Por ahora este servicio maneja su propio stock local de productos. Está
pensado para, más adelante, conectarse con **otro servicio en Java del
mini-ERP: Almacenes**, que será la fuente de verdad real de inventario
(ver la sección de integración más abajo).

## 1. Base de datos (SQL Server / SSMS)

Correr en orden, sobre una instancia de SQL Server 2019+:

```
db/01_tables.sql                          -- crea InvoicesDB y las tablas
db/02_seed_data.sql                       -- datos de ejemplo (opcional)
db/03_sp_CrearFactura.sql                 -- crea el stored procedure
db/04_alter_missing_columns.sql           -- agrega columnas que faltaban
                                              (Address/Phone en Customers,
                                              AlmacenProductoRef en Products)
```



## 2. API (Python)

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload
```

`.env` ya viene con los valores que usaste para probar la conexión
(`DB_USER=Gary`, `DB_SERVER=127.0.0.1`, `DB_PORT=1432`, `DB_NAME=InvoicesDB`).
Ajusta si tu instancia cambia. `.env.example` es la plantilla sin datos
reales para versionar en git.

## 3. Endpoints

- `POST /clientes`, `GET /clientes`, `GET /clientes/{id}`
- `POST /productos`, `GET /productos`, `GET /productos/{id}`,
  `POST /productos/{id}/ajustar-stock`
- `POST /facturas` (llama a `sp_CrearFactura`), `GET /facturas/{id}`

Documentación interactiva en `http://127.0.0.1:8000/docs`.

## Punto de integración con el futuro servicio de Almacenes (Java)

Dentro del mini-ERP, Facturación y Almacenes son servicios separados.
Hoy, `Producto` vive completo aquí (incluyendo `stock`) porque es lo
mínimo que necesita Facturación para funcionar mientras Almacenes no
existe. El gancho para conectarlos ya está en el esquema y en el
dominio:

- **`Products.AlmacenProductoRef`** (columna SQL, agregada en
  `04_alter_missing_columns.sql`) / **`Producto.almacen_producto_ref`**
  (dominio Python): referencia al id/código de ese mismo producto en el
  servicio de Almacenes. Vacía mientras Almacenes no exista.
- **`POST /productos/{id}/ajustar-stock`**: hoy es un ajuste manual
  (ingreso, merma, corrección) porque Facturación es dueña de su propio
  stock local. Cuando el servicio de Almacenes esté levantado, lo
  natural es que Facturación deje de ser la fuente de verdad de stock:
  este endpoint pasaría a ser interno (sincronización/webhook desde
  Almacenes) en vez de un ajuste manual.
- Cuando llegue ese momento, crear un producto "jalando desde
  Almacenes" debería rellenar `almacen_producto_ref` y copiar solo lo
  que Facturación necesita para emitir comprobantes (descripción,
  precio, tasas tributarias) — el resto (ubicación en almacén, stock
  mínimo, proveedores) se queda del lado de Java.
- La comunicación entre ambos servicios (REST síncrono, cola de
  mensajes, etc.) todavía no está definida — se decide cuando el
  servicio de Almacenes exista.

No hay nada más que construir de este lado todavía — es intencional
dejarlo así hasta que el servicio de Almacenes exista.

## Requisitos en Windows

- **ODBC Driver 17 for SQL Server** instalado (si usas otra versión,
  cambia `ODBC_DRIVER` en `.env`, por ejemplo `ODBC Driver 18 for SQL Server`).
- Las tablas y el SP deben existir ya en `InvoicesDB` (paso 1 de este
  README) antes de levantar la API.
