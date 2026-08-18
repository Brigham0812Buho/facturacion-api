-- =====================================================
-- sp_CrearFactura.sql (CORREGIDO)
-- -----------------------------------------------------
-- Fix: SQL Server no permite subconsultas dentro del
-- argumento de una función de agregado (SUM) cuando van
-- anidadas en CASE/COALESCE dentro de un SELECT de
-- asignación múltiple a variables. Se sacan las tasas
-- globales (IGV, ICBPER) a variables ANTES del cálculo.
-- =====================================================

USE InvoicesDB;
GO

IF TYPE_ID('dbo.InvoiceItemType') IS NULL
BEGIN
    CREATE TYPE dbo.InvoiceItemType AS TABLE (
        ProductId   INT NOT NULL,
        Quantity    INT NOT NULL
    );
END
GO

IF OBJECT_ID('dbo.sp_CrearFactura', 'P') IS NOT NULL
    DROP PROCEDURE dbo.sp_CrearFactura;
GO

CREATE PROCEDURE dbo.sp_CrearFactura
    @CustomerId     INT,
    @Items          dbo.InvoiceItemType READONLY,
    @InvoiceId      INT             OUTPUT,
    @ResultCode     VARCHAR(20)     OUTPUT,
    @ResultMessage  VARCHAR(200)    OUTPUT
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @InvoiceNumber VARCHAR(30);
    DECLARE @Total DECIMAL(12,2) = 0;
    DECLARE @Subtotal DECIMAL(12,2) = 0;
    DECLARE @IGV DECIMAL(12,2) = 0;
    DECLARE @ISC DECIMAL(12,2) = 0;
    DECLARE @ICBPER DECIMAL(12,2) = 0;
    DECLARE @InsufficientStockProduct VARCHAR(150);
    DECLARE @CompanyId INT = 1;
    DECLARE @InvoiceTypeCode VARCHAR(10) = 'FACTURA';
    DECLARE @Series VARCHAR(20) = 'F001';

    -- NUEVO: tasas globales precalculadas fuera de cualquier SUM
    DECLARE @GlobalIGVRate DECIMAL(10,4);
    DECLARE @GlobalICBPERUnit DECIMAL(12,2);

    SELECT @GlobalIGVRate = Rate FROM dbo.TaxRates WHERE TaxCode = 'IGV' AND IsActive = 1;
    SELECT @GlobalICBPERUnit = UnitAmount FROM dbo.TaxRates WHERE TaxCode = 'ICBPER' AND IsActive = 1;

    BEGIN TRY
        IF NOT EXISTS (SELECT 1 FROM @Items)
        BEGIN
            SET @InvoiceId = NULL;
            SET @ResultCode = 'EMPTY_ITEMS';
            SET @ResultMessage = 'La factura debe tener al menos un producto';
            RETURN;
        END

        IF NOT EXISTS (SELECT 1 FROM dbo.Customers WHERE Id = @CustomerId)
        BEGIN
            SET @InvoiceId = NULL;
            SET @ResultCode = 'CUSTOMER_NOT_FOUND';
            SET @ResultMessage = 'El cliente no existe';
            RETURN;
        END

        BEGIN TRANSACTION;

        SELECT TOP 1 @InsufficientStockProduct = p.Name
        FROM @Items i
        INNER JOIN dbo.Products p WITH (UPDLOCK, HOLDLOCK)
            ON p.Id = i.ProductId
        WHERE p.Stock < i.Quantity OR p.IsActive = 0;

        IF @InsufficientStockProduct IS NOT NULL
        BEGIN
            ROLLBACK TRANSACTION;
            SET @InvoiceId = NULL;
            SET @ResultCode = 'INSUFFICIENT_STOCK';
            SET @ResultMessage = CONCAT('Stock insuficiente para: ', @InsufficientStockProduct);
            RETURN;
        END

        SELECT @Series = ISNULL(SeriesPrefix, @Series) FROM dbo.InvoiceTypes WHERE Code = @InvoiceTypeCode;

        -- Cálculo de totales: ya SIN subconsultas dentro de los SUM
        SELECT
            @Subtotal = SUM(i.Quantity * p.UnitPrice),
            @IGV = SUM(CASE WHEN p.IsGravadoIGV = 1
                            THEN ROUND((i.Quantity * p.UnitPrice) * COALESCE(p.ProductIGVRate, @GlobalIGVRate), 2)
                            ELSE 0 END),
            @ISC = SUM(ROUND((i.Quantity * p.UnitPrice) * (p.ISC_Rate / 100.0), 2)),
            @ICBPER = SUM(ROUND(COALESCE(p.ICBPER_Unit, @GlobalICBPERUnit) * i.Quantity, 2))
        FROM @Items i
        INNER JOIN dbo.Products p ON p.Id = i.ProductId;

        SET @Total = @Subtotal + ISNULL(@IGV,0) + ISNULL(@ISC,0) + ISNULL(@ICBPER,0);

        SET @InvoiceNumber = CONCAT(@Series, '-', RIGHT('00000000' + CAST((SELECT ISNULL(MAX(Id), 0) + 1 FROM dbo.Invoices) AS VARCHAR), 8));

        INSERT INTO dbo.Invoices (CompanyId, CustomerId, InvoiceType, Series, InvoiceNumber, Status, Subtotal, IGV, ISC, ICBPER, Total)
        VALUES (@CompanyId, @CustomerId, @InvoiceTypeCode, @Series, @InvoiceNumber, 'ISSUED', @Subtotal, @IGV, @ISC, @ICBPER, @Total);

        SET @InvoiceId = SCOPE_IDENTITY();

        INSERT INTO dbo.InvoiceItems (InvoiceId, ProductId, Quantity, UnitPrice, LineImporte, LineIGV, LineISC, LineICBPER)
        SELECT
            @InvoiceId,
            i.ProductId,
            i.Quantity,
            p.UnitPrice,
            ROUND(i.Quantity * p.UnitPrice, 2) AS LineImporte,
            CASE WHEN p.IsGravadoIGV = 1
                 THEN ROUND((i.Quantity * p.UnitPrice) * COALESCE(p.ProductIGVRate, @GlobalIGVRate), 2)
                 ELSE 0 END AS LineIGV,
            ROUND((i.Quantity * p.UnitPrice) * (p.ISC_Rate / 100.0), 2) AS LineISC,
            ROUND(COALESCE(p.ICBPER_Unit, @GlobalICBPERUnit) * i.Quantity, 2) AS LineICBPER
        FROM @Items i
        INNER JOIN dbo.Products p ON p.Id = i.ProductId;

        UPDATE p
            SET p.Stock = p.Stock - i.Quantity,
                p.UpdatedAt = SYSUTCDATETIME()
        FROM dbo.Products p
        INNER JOIN @Items i ON i.ProductId = p.Id;

        INSERT INTO dbo.StockMovementLog (ProductId, InvoiceId, QuantityChange, Reason)
        SELECT i.ProductId, @InvoiceId, -i.Quantity, 'SALE_SIMULATED'
        FROM @Items i;

        COMMIT TRANSACTION;

        SET @ResultCode = 'OK';
        SET @ResultMessage = 'Factura creada correctamente';

    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0
            ROLLBACK TRANSACTION;

        SET @InvoiceId = NULL;
        SET @ResultCode = 'ERROR';
        SET @ResultMessage = CONCAT('Error interno: ', ERROR_MESSAGE());
    END CATCH
END
GO
