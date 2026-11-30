-- =====================================================
-- 05_invoice_series.sql
-- -----------------------------------------------------
-- Correlativos por serie (F001, B001, ...) y unicidad de clientes.
-- Idempotente: se puede ejecutar varias veces sin efecto adicional.
-- Ejecutar después de 01..04 (y volver a correr 03 para tener el SP
-- nuevo que usa esta tabla).
-- =====================================================

USE InvoicesDB;
GO

-- ---------------------------------------------------
-- Tabla: InvoiceSeries (último número emitido por serie)
-- ---------------------------------------------------
IF OBJECT_ID('dbo.InvoiceSeries', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.InvoiceSeries (
        Series      VARCHAR(10)  NOT NULL PRIMARY KEY,
        LastNumber  INT          NOT NULL DEFAULT 0 CHECK (LastNumber >= 0),
        UpdatedAt   DATETIME2    NOT NULL DEFAULT SYSUTCDATETIME()
    );
END
GO

-- Facturas antiguas sin Series (p. ej. la del seed): se deduce del prefijo
-- de InvoiceNumber ("F001-00000001" -> "F001").
UPDATE dbo.Invoices
   SET Series = LEFT(InvoiceNumber, CHARINDEX('-', InvoiceNumber) - 1)
 WHERE Series IS NULL
   AND CHARINDEX('-', InvoiceNumber) > 1;
GO

-- Registra cada serie configurada, continuando desde el mayor número ya
-- emitido con ese prefijo (así no se repiten números existentes).
INSERT INTO dbo.InvoiceSeries (Series, LastNumber)
SELECT
    t.SeriesPrefix,
    ISNULL(m.UltimoNumero, 0)
FROM dbo.InvoiceTypes t
OUTER APPLY (
    -- El agregado solo usa columnas de Invoices (SQL Server no permite
    -- mezclar referencias externas dentro de MAX: error 8124).
    SELECT MAX(TRY_CAST(SUBSTRING(i.InvoiceNumber, CHARINDEX('-', i.InvoiceNumber) + 1, 20) AS INT)) AS UltimoNumero
    FROM dbo.Invoices i
    WHERE i.InvoiceNumber LIKE t.SeriesPrefix + '-%'
) m
WHERE t.SeriesPrefix IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM dbo.InvoiceSeries s WHERE s.Series = t.SeriesPrefix);
GO

-- ---------------------------------------------------
-- Un cliente por (DocumentType, DocumentNumber)
-- ---------------------------------------------------
-- La API ya rechaza duplicados (409); el índice lo garantiza también
-- ante altas concurrentes. Si ya hay duplicados, no se crea y se avisa.
IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.Customers') AND name = 'UX_Customers_Document'
)
BEGIN
    IF EXISTS (
        SELECT 1 FROM dbo.Customers
        GROUP BY DocumentType, DocumentNumber
        HAVING COUNT(*) > 1
    )
        PRINT 'AVISO: hay clientes duplicados por documento; depúralos y vuelve a ejecutar este script para crear UX_Customers_Document.';
    ELSE
        CREATE UNIQUE INDEX UX_Customers_Document ON dbo.Customers (DocumentType, DocumentNumber);
END
GO
