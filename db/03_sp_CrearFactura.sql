-- =====================================================
-- 03_sp_CrearFactura.sql
-- -----------------------------------------------------
-- Crea/recrea dbo.sp_CrearFactura. Se puede re-ejecutar.
-- Requiere dbo.InvoiceSeries (ver 05_invoice_series.sql); gracias a la
-- resolución diferida de nombres, el SP se puede crear antes que esa
-- tabla, pero debe existir antes de emitir la primera factura.
--
-- Cambios respecto de la versión anterior:
--  * @InvoiceType: ahora se respeta FACTURA / BOLETA (antes estaba fijo
--    en 'FACTURA' y toda boleta salía con serie F001).
--  * Una FACTURA exige cliente con RUC (INVALID_CUSTOMER_DOC).
--  * Ítems con el mismo ProductId se agrupan (SUM) antes de validar
--    stock. Antes, dos líneas del mismo producto pasaban la validación
--    por separado y el UPDATE ... FROM ... JOIN descontaba solo una.
--  * Productos inexistentes -> PRODUCT_NOT_FOUND (antes el INNER JOIN
--    los descartaba en silencio). Inactivos -> PRODUCT_INACTIVE.
--  * Correlativo por serie desde dbo.InvoiceSeries, bloqueado dentro
--    de la transacción (antes MAX(Id)+1: compartido entre series y con
--    condición de carrera que chocaba con el UNIQUE de InvoiceNumber).
--  * SET XACT_ABORT ON. El llamador NO debe tener una transacción
--    abierta: el SP maneja la suya (la API lo llama en AUTOCOMMIT).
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
    @InvoiceType    VARCHAR(10)     = 'FACTURA',
    @InvoiceId      INT             OUTPUT,
    @ResultCode     VARCHAR(30)     OUTPUT,
    @ResultMessage  VARCHAR(400)    OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @InvoiceNumber      VARCHAR(20);
    DECLARE @Total              DECIMAL(12,2) = 0;
    DECLARE @Subtotal           DECIMAL(12,2) = 0;
    DECLARE @IGV                DECIMAL(12,2) = 0;
    DECLARE @ISC                DECIMAL(12,2) = 0;
    DECLARE @ICBPER             DECIMAL(12,2) = 0;
    DECLARE @CompanyId          INT = 1;
    DECLARE @Series             VARCHAR(10);
    DECLARE @NextNumber         INT;
    DECLARE @CustomerDocType    VARCHAR(10);
    DECLARE @LineCount          INT;
    DECLARE @LockedCount        INT;
    DECLARE @MissingProductId   INT;
    DECLARE @InactiveProduct    VARCHAR(150);
    DECLARE @InsufficientStockProduct VARCHAR(150);
    DECLARE @GlobalIGVRate      DECIMAL(10,4);
    DECLARE @GlobalICBPERUnit   DECIMAL(12,2);

    -- Una línea por producto: las cantidades repetidas se suman.
    DECLARE @Lines TABLE (
        ProductId   INT NOT NULL PRIMARY KEY,
        Quantity    INT NOT NULL
    );

    SET @InvoiceId = NULL;

    BEGIN TRY
        INSERT INTO @Lines (ProductId, Quantity)
        SELECT ProductId, SUM(Quantity)
        FROM @Items
        GROUP BY ProductId;

        SET @LineCount = @@ROWCOUNT;

        IF @LineCount = 0
        BEGIN
            SET @ResultCode = 'EMPTY_ITEMS';
            SET @ResultMessage = 'La factura debe tener al menos un producto';
            RETURN;
        END

        IF EXISTS (SELECT 1 FROM @Lines WHERE Quantity <= 0)
        BEGIN
            SET @ResultCode = 'INVALID_QUANTITY';
            SET @ResultMessage = 'Las cantidades deben ser mayores a cero';
            RETURN;
        END

        IF @InvoiceType IS NULL OR @InvoiceType NOT IN ('FACTURA', 'BOLETA')
        BEGIN
            SET @ResultCode = 'INVALID_INVOICE_TYPE';
            SET @ResultMessage = CONCAT('Tipo de comprobante no válido: ', @InvoiceType);
            RETURN;
        END

        SELECT @CustomerDocType = DocumentType FROM dbo.Customers WHERE Id = @CustomerId;
        IF @@ROWCOUNT = 0
        BEGIN
            SET @ResultCode = 'CUSTOMER_NOT_FOUND';
            SET @ResultMessage = 'El cliente no existe';
            RETURN;
        END

        IF @InvoiceType = 'FACTURA' AND @CustomerDocType <> 'RUC'
        BEGIN
            SET @ResultCode = 'INVALID_CUSTOMER_DOC';
            SET @ResultMessage = 'Una FACTURA requiere un cliente con RUC; para clientes con DNI emite una BOLETA';
            RETURN;
        END

        SELECT @GlobalIGVRate = Rate FROM dbo.TaxRates WHERE TaxCode = 'IGV' AND IsActive = 1;
        SELECT @GlobalICBPERUnit = UnitAmount FROM dbo.TaxRates WHERE TaxCode = 'ICBPER' AND IsActive = 1;

        SELECT @Series = SeriesPrefix FROM dbo.InvoiceTypes WHERE Code = @InvoiceType;
        IF @Series IS NULL
            SET @Series = CASE @InvoiceType WHEN 'BOLETA' THEN 'B001' ELSE 'F001' END;

        BEGIN TRANSACTION;

        -- Bloquea las filas de producto involucradas hasta el COMMIT, para
        -- que nadie más descuente ese stock entre la validación y el UPDATE.
        SELECT @LockedCount = COUNT(*)
        FROM dbo.Products p WITH (UPDLOCK, HOLDLOCK)
        INNER JOIN @Lines l ON l.ProductId = p.Id;

        IF @LockedCount <> @LineCount
        BEGIN
            SELECT TOP 1 @MissingProductId = l.ProductId
            FROM @Lines l
            LEFT JOIN dbo.Products p ON p.Id = l.ProductId
            WHERE p.Id IS NULL
            ORDER BY l.ProductId;

            ROLLBACK TRANSACTION;
            SET @ResultCode = 'PRODUCT_NOT_FOUND';
            SET @ResultMessage = CONCAT('El producto no existe: ', @MissingProductId);
            RETURN;
        END

        SELECT TOP 1 @InactiveProduct = p.Name
        FROM @Lines l
        INNER JOIN dbo.Products p ON p.Id = l.ProductId
        WHERE p.IsActive = 0
        ORDER BY p.Id;

        IF @InactiveProduct IS NOT NULL
        BEGIN
            ROLLBACK TRANSACTION;
            SET @ResultCode = 'PRODUCT_INACTIVE';
            SET @ResultMessage = CONCAT('Producto inactivo: ', @InactiveProduct);
            RETURN;
        END

        SELECT TOP 1 @InsufficientStockProduct = p.Name
        FROM @Lines l
        INNER JOIN dbo.Products p ON p.Id = l.ProductId
        WHERE p.Stock < l.Quantity
        ORDER BY p.Id;

        IF @InsufficientStockProduct IS NOT NULL
        BEGIN
            ROLLBACK TRANSACTION;
            SET @ResultCode = 'INSUFFICIENT_STOCK';
            SET @ResultMessage = CONCAT('Stock insuficiente para: ', @InsufficientStockProduct);
            RETURN;
        END

        -- Correlativo por serie. El UPDATE toma un bloqueo exclusivo sobre
        -- la fila de la serie hasta el COMMIT: dos facturas simultáneas de
        -- la misma serie se serializan y nunca obtienen el mismo número.
        -- Si la transacción se revierte, el número también (sin huecos).
        UPDATE dbo.InvoiceSeries
           SET @NextNumber = LastNumber = LastNumber + 1,
               UpdatedAt = SYSUTCDATETIME()
         WHERE Series = @Series;

        IF @@ROWCOUNT = 0
        BEGIN
            -- Serie aún no registrada: arranca después del mayor número
            -- ya emitido con ese prefijo.
            SELECT @NextNumber = ISNULL(MAX(TRY_CAST(SUBSTRING(InvoiceNumber, LEN(@Series) + 2, 20) AS INT)), 0) + 1
            FROM dbo.Invoices WITH (UPDLOCK, HOLDLOCK)
            WHERE InvoiceNumber LIKE @Series + '-%';

            INSERT INTO dbo.InvoiceSeries (Series, LastNumber) VALUES (@Series, @NextNumber);
        END

        SET @InvoiceNumber = CONCAT(@Series, '-', RIGHT('00000000' + CAST(@NextNumber AS VARCHAR(10)), 8));

        SELECT
            @Subtotal = SUM(l.Quantity * p.UnitPrice),
            @IGV = SUM(CASE WHEN p.IsGravadoIGV = 1
                            THEN ROUND((l.Quantity * p.UnitPrice) * COALESCE(p.ProductIGVRate, @GlobalIGVRate), 2)
                            ELSE 0 END),
            @ISC = SUM(ROUND((l.Quantity * p.UnitPrice) * (p.ISC_Rate / 100.0), 2)),
            @ICBPER = SUM(ROUND(COALESCE(p.ICBPER_Unit, @GlobalICBPERUnit) * l.Quantity, 2))
        FROM @Lines l
        INNER JOIN dbo.Products p ON p.Id = l.ProductId;

        SET @Total = @Subtotal + ISNULL(@IGV, 0) + ISNULL(@ISC, 0) + ISNULL(@ICBPER, 0);

        INSERT INTO dbo.Invoices (CompanyId, CustomerId, InvoiceType, Series, InvoiceNumber, Status, Subtotal, IGV, ISC, ICBPER, Total)
        VALUES (@CompanyId, @CustomerId, @InvoiceType, @Series, @InvoiceNumber, 'ISSUED', @Subtotal, @IGV, @ISC, @ICBPER, @Total);

        SET @InvoiceId = SCOPE_IDENTITY();

        INSERT INTO dbo.InvoiceItems (InvoiceId, ProductId, Quantity, UnitPrice, LineImporte, LineIGV, LineISC, LineICBPER)
        SELECT
            @InvoiceId,
            l.ProductId,
            l.Quantity,
            p.UnitPrice,
            ROUND(l.Quantity * p.UnitPrice, 2) AS LineImporte,
            CASE WHEN p.IsGravadoIGV = 1
                 THEN ROUND((l.Quantity * p.UnitPrice) * COALESCE(p.ProductIGVRate, @GlobalIGVRate), 2)
                 ELSE 0 END AS LineIGV,
            ROUND((l.Quantity * p.UnitPrice) * (p.ISC_Rate / 100.0), 2) AS LineISC,
            ROUND(COALESCE(p.ICBPER_Unit, @GlobalICBPERUnit) * l.Quantity, 2) AS LineICBPER
        FROM @Lines l
        INNER JOIN dbo.Products p ON p.Id = l.ProductId;

        UPDATE p
            SET p.Stock = p.Stock - l.Quantity,
                p.UpdatedAt = SYSUTCDATETIME()
        FROM dbo.Products p
        INNER JOIN @Lines l ON l.ProductId = p.Id;

        INSERT INTO dbo.StockMovementLog (ProductId, InvoiceId, QuantityChange, Reason)
        SELECT l.ProductId, @InvoiceId, -l.Quantity, 'SALE_SIMULATED'
        FROM @Lines l;

        COMMIT TRANSACTION;

        SET @ResultCode = 'OK';
        SET @ResultMessage = 'Factura creada correctamente';
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;

        SET @InvoiceId = NULL;
        SET @ResultCode = 'ERROR';
        SET @ResultMessage = LEFT(CONCAT('Error interno: ', ERROR_MESSAGE()), 400);
    END CATCH
END
GO
