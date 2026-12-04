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
db/05_invoice_series.sql                  -- correlativos por serie (F001, B001)
                                              e índice único de clientes por documento
db/06_usuarios_y_sunat.sql                -- usuarios (login) y tablas SUNAT
db/07_invoice_almacen.sql                 -- estado del registro de ventas en Almacén
```

**Si ya tienes la base creada**, no vuelvas a correr `01` (borra las
tablas): basta con ejecutar de nuevo `03_sp_CrearFactura.sql`, luego
`05_invoice_series.sql`, `06_usuarios_y_sunat.sql` y `07_invoice_almacen.sql`.
Todos se pueden re-ejecutar sin problema.

Después, las tablas de pagos, notas y outbox se crean con Alembic:

```
alembic upgrade head
```

Las migraciones son idempotentes: si una tabla o índice ya existe (porque lo
creó un script `db/*.sql` o, en el caso de `dbo.OutboxEvents`, el gateway),
lo saltan. Bajar `004_outbox_eventos` no borra `dbo.OutboxEvents`, porque esa
tabla la comparte el gateway. `alembic revision --autogenerate` ignora las
tablas de los otros servicios que viven en la misma base.


## 2. API (Python)

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Copia `.env.example` como `.env` (no se versiona) y completa los datos
de conexión y `SECRET_KEY`. Sin `SECRET_KEY` (mínimo 32 caracteres) la
API no arranca.

## 3. Login

`POST /auth/login` con `{"usuario", "password"}` devuelve un token. Las
demás rutas (salvo `/ping` y `/docs`) exigen `Authorization: Bearer <token>`.
En `/docs` usa el botón **Authorize**.

Usuarios por defecto (creados por `06_usuarios_y_sunat.sql`, **solo para
demo**; cambia esas contraseñas antes de usar datos reales):

| usuario | contraseña | rol |
|---|---|---|
| `admin` | `admin123` | ADMIN: todo, incluida la configuración SUNAT |
| `vendedor` | `vendedor123` | VENDEDOR: clientes, productos y facturas |

Las integraciones entre servicios pueden usar `X-API-Key` si se define
`API_KEY` en el `.env` (sin acceso a la configuración SUNAT).

### Permisos por pantalla y acción (erp-gateway)

La API acepta también el token del gateway (`D:\Proyectos\erp-gateway`, emisor
`GATEWAY_JWT_ISSUER`). Exige que el usuario siga activo en `seg.Usuarios` con la misma
`VersionToken`, que tenga algún permiso `facturacion.*` y el permiso exacto del endpoint.
Mientras `TOKENS_LEGACY=true` sigue valiendo el token propio de `POST /auth/login`, y su rol
se traduce así:

- ADMIN: todos los permisos.
- VENDEDOR: comprobantes ver y emitir; clientes ver y editar; productos ver y editar; reportes.
- API key: todo menos `sunat:configurar`.

`/auth/login` y `/auth/me` devuelven `permisos`.

| Permiso | Endpoints |
|---|---|
| `facturacion.comprobantes:ver` | `GET /facturas` (listado), `/facturas/{id}`, `/facturas/{id}/sunat`, `.../sunat/xml`, `.../sunat/cdr` |
| `facturacion.comprobantes:emitir` | `POST /facturas`, `.../registrar-almacen`, `.../enviar-sunat`; también ver `GET /sunat/configuracion` |
| `facturacion.clientes:ver` / `:editar` | `GET /clientes*` / `POST /clientes` |
| `facturacion.productos:ver` / `:editar` | `GET /productos*` / `POST /productos`, `.../ajustar-stock` |
| `facturacion.sunat:configurar` | `GET`, `PUT /sunat/configuracion`, certificado (`PUT`, `DELETE`) |
| `facturacion.reportes:ver` | `GET /reportes/ventas-resumen` (dashboard del gateway; hoy y mes en hora de Perú) |
| `facturacion.comprobantes:anular` | reservado (aún no hay endpoint de anulación) |

Pruebas de autenticación y permisos: `.venv\Scripts\python -m pytest -q` (SQLite en memoria).

## 4. Endpoints

- `POST /auth/login`, `GET /auth/me`
- `POST /clientes`, `GET /clientes`, `GET /clientes/{id}`
- `POST /productos`, `GET /productos`, `GET /productos/{id}`,
  `POST /productos/{id}/ajustar-stock`
- `GET /facturas` (listado paginado con filtros: `skip`, `limit`,
  `cliente_id`, `tipo_comprobante`, `estado`, `fecha_desde`, `fecha_hasta`, `q`)
- `POST /facturas` (llama a `sp_CrearFactura` y envía a SUNAT), `GET /facturas/{id}`
- `GET /sunat/configuracion`; `PUT /sunat/configuracion`,
  `PUT`/`DELETE /sunat/configuracion/certificado` (solo ADMIN)
- `GET /facturas/{id}/sunat`, `POST /facturas/{id}/enviar-sunat`,
  `GET /facturas/{id}/sunat/xml`, `GET /facturas/{id}/sunat/cdr`

Documentación interactiva en `http://127.0.0.1:8000/docs`.

### Reglas y errores

Los errores de negocio responden `{"detail": {"code": "...", "message": "..."}}`:

| code | HTTP | cuándo |
|---|---|---|
| `INVALID_DOCUMENT` | 400 | DNI ≠ 8 dígitos, RUC ≠ 11 dígitos o con dígito verificador inválido |
| `EMPTY_ITEMS`, `INVALID_QUANTITY` | 400 | factura sin ítems o con cantidad ≤ 0 |
| `CUSTOMER_NOT_FOUND`, `PRODUCT_NOT_FOUND` | 404 | cliente o producto inexistente |
| `DUPLICATE_CUSTOMER`, `DUPLICATE_PRODUCT` | 409 | documento o SKU ya registrado |
| `INSUFFICIENT_STOCK`, `PRODUCT_INACTIVE` | 409 | sin stock (también en ajustes que lo dejarían negativo) o producto inactivo |
| `INVALID_CUSTOMER_DOC` | 422 | `FACTURA` a un cliente sin RUC (usa `BOLETA`) |
| `INVALID_CREDENTIALS` / `UNAUTHORIZED` | 401 | login fallido / sin token, token vencido o usuario desactivado |
| `FORBIDDEN` | 403 | la acción requiere rol ADMIN |
| `SUBSCRIPTION_REQUIRED` | 402 | sin suscripción activa para usar beta/producción |
| `INVALID_SUNAT_CONFIG`, `INVALID_CERTIFICATE` | 422 | configuración incompleta para el modo, o certificado/contraseña inválidos |
| `ALREADY_SENT` | 409 | el comprobante ya fue aceptado, observado o rechazado por SUNAT |
| `INTERNAL_ERROR` | 500 | fallo interno (el detalle queda en el log, no en la respuesta) |

- `tipo_comprobante` (`FACTURA`/`BOLETA`) define la serie (`F001`/`B001`,
  configurable en `dbo.InvoiceTypes`) y cada serie tiene su propio correlativo.
- Si un mismo producto aparece varias veces en `items`, se suma en una línea.
- Montos: se manejan como `DECIMAL` de punta a punta; `producto_igv_rate`
  es fracción (0.18) e `isc_rate` es porcentaje (10 = 10%).

## 5. Facturación electrónica SUNAT

Al crear una factura, la API genera el XML UBL 2.1, lo firma con el
certificado digital y lo procesa según el **modo**:

| modo | qué hace | qué necesita |
|---|---|---|
| `simulacion` (por defecto) | genera y firma el XML, **no envía nada** | nada |
| `beta` | envía al entorno de pruebas de SUNAT | nada: sin datos usa MODDATOS/moddatos y un certificado autofirmado |
| `produccion` | envío real a SUNAT | RUC, razón social, dirección, ubigeo, usuario y clave SOL y certificado `.pfx` |

**Dónde se configura:** en la app, pantalla Configuración (usuario ADMIN),
que llama a `PUT /sunat/configuracion` y `PUT /sunat/configuracion/certificado`.
La clave SOL y el certificado se guardan **cifrados** en `dbo.SunatConfig`
con una llave derivada de `SECRET_KEY`, y nunca se devuelven por la API.
Mientras no haya nada guardado se usan las variables `SUNAT_*` del `.env`.
La producción nunca simula en silencio: si falta algo, la configuración se
rechaza (y si el `.env` pide producción incompleta, la API no arranca).

**Estado del comprobante** (`factura.sunat.estado`): `PENDIENTE` (sin
enviar), `SIMULADO`, `ACEPTADO` (CDR 0), `OBSERVADO` (CDR ≥ 4000),
`RECHAZADO` (CDR 2000-3999: hay que emitir otro comprobante) o `ERROR`
(no llegó a SUNAT o devolvió una excepción 0100-1999: se puede reenviar con
`POST /facturas/{id}/enviar-sunat`). Si el envío falla, la factura igual se
crea. El XML firmado y el CDR se guardan en `dbo.InvoiceSunat` y se pueden
descargar.

**Suscripción:** antes de usar beta/producción se consulta
`SuscripcionPort` (`app/domain/ports/sunat_port.py`). Hoy la implementación
es `SuscripcionDemo`, que siempre aprueba; cuando exista el sistema de
suscripciones basta con implementar ese port.

**Probado contra SUNAT beta:** factura y boleta con líneas gravadas,
exoneradas y con ICBPER fueron aceptadas (código 0).

**Limitaciones actuales:** solo venta interna al contado (tipo de operación
0101); los productos no gravados se informan como exonerados (afectación
20); el SP calcula el IGV sin sumar el ISC a la base (SUNAT sí lo exige),
así que facturas con ISC > 0 pueden ser rechazadas; no hay notas de
crédito/débito, comunicación de baja ni consulta de CDR (`getStatusCdr`).

## Integración con el servicio de Almacén

El servicio de Almacén vive en `D:\Proyectos\almacen-api` (puerto 8001). Usa
la misma base `InvoicesDB` (esquema `alm`), los mismos usuarios y el mismo
token: si `SECRET_KEY` es igual en los dos `.env`, el login sirve en ambos.

Configuración en el `.env` de facturación:

```
ALMACEN_URL=http://127.0.0.1:8001/integracion
ALMACEN_API_KEY=<la misma ALMACEN_API_KEY del .env de almacen-api>
```

### Catálogo (`GET /productos`)
1. Pide `GET {ALMACEN_URL}/productos?solo_activos=false`.
2. Enlaza cada producto con su fila de `dbo.Products` por `AlmacenProductoRef`
   (o por SKU la primera vez), o la crea si no existe, porque `sp_CrearFactura`
   trabaja con el id, los impuestos y el stock locales. Copia nombre, precio,
   stock **vendible** (almacén de ventas), estado activo e **impuestos**
   (IGV/exonerado, ISC, ICBPER). Los cambios de stock quedan en
   `StockMovementLog` con motivo `SYNC_ALMACEN`.
3. Si Almacén no está configurado, falla o responde algo inválido, se usa la
   tabla local. El header `X-Catalogo-Origen` (`almacen` | `local`) y el campo
   `origen` de cada producto indican cuál se usó.

### Ventas (`POST /facturas`)
1. **Antes de emitir** pide `POST {ALMACEN_URL}/stock/verificar`. Si no alcanza,
   responde 409 `INSUFFICIENT_STOCK` y **no** se crea la factura. Si Almacén no
   responde, decide el stock local.
2. **Después de emitir** registra la venta con `POST {ALMACEN_URL}/ventas`,
   usando como referencia el número del comprobante (Almacén no descuenta dos
   veces la misma referencia). Justo antes de descontar en Almacén hace una
   **doble verificación** de stock: si el stock se agotó entre la verificación
   previa y el registro, revierte el stock local (sp_CrearFactura ya lo
   descontó) y responde 409 `INSUFFICIENT_STOCK`. La respuesta trae
   `almacen.estado`: `REGISTRADA`, `PENDIENTE` (Almacén no respondió),
   `RECHAZADA` (Almacén rechazó; stock local revertido) o `NO_APLICA` (sin
   Almacén o sin productos enlazados).
3. El estado se guarda en `dbo.InvoiceAlmacen` (con `intentos` y
   `ultimo_intento`), así que `GET /facturas/{id}` también lo devuelve, desde
   cualquier dispositivo; es `null` en facturas emitidas antes de este cambio.
4. Una venta `PENDIENTE` se reintenta con `POST /facturas/{id}/registrar-almacen`
   (si ya está `REGISTRADA` solo devuelve el estado, sin volver a llamar a Almacén).
   También la importa `POST /sincronizacion/facturacion` de almacen-api, que lee
   `dbo.InvoiceItems` con la misma referencia, así que usar los dos caminos no
   duplica descuentos.

Probado con los dos servicios corriendo juntos sobre SQL Server (LocalDB).

### Almacén simulado (desarrollo y demos)

Para probar sin levantar almacen-api:

| variable | efecto |
|---|---|
| `ALMACEN_MODO=mock` (o `ALMACEN_URL=mock`) | Facturación usa un **almacén simulado en memoria** con el mismo catálogo demo de almacen-web (BEB-001, ABA-001, ...). Catálogo, verificación de stock y registro de ventas funcionan igual que con el real (todo o nada e idempotente). El stock se reinicia al reiniciar la API. |
| `ALMACEN_MODO=http` + `ALMACEN_RESPALDO=mock` | Usa el Almacén real; si **no responde**, el catálogo sale del simulado en vez de `dbo.Products`. Las ventas igual quedan `PENDIENTE` para el Almacén real, no se registran en el simulado. |
| `ALMACEN_MODO=off` | Solo `dbo.Products` (por defecto si no hay `ALMACEN_URL`). |

Con el simulado, el header `X-Catalogo-Origen` es `almacen-mock` y el mensaje de
la venta dice "almacén simulado". Los productos demo se crean en `dbo.Products`
(con `AlmacenProductoRef` = su código, el mismo del almacén real), así que
**no lo actives contra una base con datos reales**. La API muestra una
advertencia al arrancar.

**Pendiente:** Facturación todavía no anula comprobantes; cuando lo haga,
deberá llamar a `POST {ALMACEN_URL}/ventas/{referencia}/anular`.

## Requisitos en Windows

- **ODBC Driver 17 for SQL Server** instalado (si usas otra versión,
  cambia `ODBC_DRIVER` en `.env`, por ejemplo `ODBC Driver 18 for SQL Server`).
- Las tablas y el SP deben existir ya en `InvoicesDB` (paso 1 de este
  README) antes de levantar la API.
