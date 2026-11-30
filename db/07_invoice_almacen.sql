-- =====================================================
-- 07_invoice_almacen.sql
-- -----------------------------------------------------
-- Estado del registro de cada venta en el servicio de Almacén
-- (REGISTRADA / PENDIENTE / RECHAZADA / NO_APLICA), para que
-- GET /facturas/{id} lo muestre desde cualquier dispositivo.
-- Idempotente: se puede ejecutar varias veces.
-- =====================================================

USE InvoicesDB;
GO

IF OBJECT_ID('dbo.InvoiceAlmacen', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.InvoiceAlmacen (
        InvoiceId       INT            NOT NULL PRIMARY KEY,
        Status          VARCHAR(20)    NOT NULL
                        CHECK (Status IN ('REGISTRADA', 'PENDIENTE', 'RECHAZADA', 'NO_APLICA')),
        Message         VARCHAR(500)   NULL,
        Attempts        INT            NOT NULL DEFAULT 0,
        LastAttemptAt   DATETIME2      NULL,

        CONSTRAINT FK_InvoiceAlmacen_Invoice
            FOREIGN KEY (InvoiceId) REFERENCES dbo.Invoices(Id)
    );
    -- Para listar rápido lo que falta reintentar.
    CREATE INDEX IX_InvoiceAlmacen_Status ON dbo.InvoiceAlmacen(Status);
END
GO
