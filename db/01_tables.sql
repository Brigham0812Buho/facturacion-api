-- =====================================================
-- Facturador API - Python + SQL Server
-- 01_tables.sql (CORREGIDO)
-- Motor: SQL Server 2019+ / Azure SQL Database
-- -----------------------------------------------------
-- Fix: todos los DROP TABLE se agrupan al inicio, en
-- orden HIJO -> PADRE (InvoiceItems/StockMovementLog
-- antes que Invoices/Products/Customers), para que las
-- foreign keys no bloqueen el drop. Las CREATE TABLE
-- respetan el orden PADRE -> HIJO como siempre.
-- =====================================================

IF DB_ID('InvoicesDB') IS NULL
BEGIN
    CREATE DATABASE InvoicesDB;
END
GO

USE InvoicesDB;
GO

-- ---------------------------------------------------
-- DROP de todas las tablas, en orden hijo -> padre
-- ---------------------------------------------------
IF OBJECT_ID('dbo.InvoiceAlmacen', 'U')   IS NOT NULL DROP TABLE dbo.InvoiceAlmacen;
IF OBJECT_ID('dbo.InvoiceSunat', 'U')     IS NOT NULL DROP TABLE dbo.InvoiceSunat;
IF OBJECT_ID('dbo.InvoiceSeries', 'U')    IS NOT NULL DROP TABLE dbo.InvoiceSeries;
IF OBJECT_ID('dbo.StockMovementLog', 'U') IS NOT NULL DROP TABLE dbo.StockMovementLog;
IF OBJECT_ID('dbo.InvoiceItems', 'U')     IS NOT NULL DROP TABLE dbo.InvoiceItems;
IF OBJECT_ID('dbo.Invoices', 'U')         IS NOT NULL DROP TABLE dbo.Invoices;
IF OBJECT_ID('dbo.Products', 'U')         IS NOT NULL DROP TABLE dbo.Products;
IF OBJECT_ID('dbo.Customers', 'U')        IS NOT NULL DROP TABLE dbo.Customers;
IF OBJECT_ID('dbo.Company', 'U')          IS NOT NULL DROP TABLE dbo.Company;
IF OBJECT_ID('dbo.TaxRates', 'U')         IS NOT NULL DROP TABLE dbo.TaxRates;
IF OBJECT_ID('dbo.InvoiceTypes', 'U')     IS NOT NULL DROP TABLE dbo.InvoiceTypes;
GO

-- ---------------------------------------------------
-- Tabla: Products
-- ---------------------------------------------------
CREATE TABLE dbo.Products (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    Sku             VARCHAR(50)        NOT NULL UNIQUE,
    Name            VARCHAR(150)       NOT NULL,
    UnitPrice       DECIMAL(10,2)      NOT NULL CHECK (UnitPrice >= 0),
    IsGravadoIGV    BIT                NOT NULL DEFAULT 1,
    ProductIGVRate  DECIMAL(5,4)      NULL,
    ISC_Rate        DECIMAL(5,2)      NOT NULL DEFAULT 0.00,
    ICBPER_Unit     DECIMAL(10,2)     NOT NULL DEFAULT 0.00,
    Stock           INT                NOT NULL DEFAULT 0 CHECK (Stock >= 0),
    IsActive        BIT                NOT NULL DEFAULT 1,
    CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME(),
    UpdatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

-- ---------------------------------------------------
-- Tabla: Customers
-- ---------------------------------------------------
CREATE TABLE dbo.Customers (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    DocumentType    VARCHAR(10)        NOT NULL DEFAULT 'DNI',
    DocumentNumber  VARCHAR(20)        NOT NULL,
    FullName        VARCHAR(150)       NOT NULL,
    Email           VARCHAR(150)       NULL,
    CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

-- ---------------------------------------------------
-- Tabla: Invoices (facturas)
-- ---------------------------------------------------
CREATE TABLE dbo.Invoices (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    CompanyId       INT                NOT NULL DEFAULT 1,
    CustomerId      INT                NOT NULL,
    InvoiceType     VARCHAR(20)        NOT NULL DEFAULT 'FACTURA',
    Series          VARCHAR(10)        NULL,
    InvoiceNumber   VARCHAR(20)        NOT NULL UNIQUE,
    Status          VARCHAR(20)        NOT NULL DEFAULT 'ISSUED',
    Currency        VARCHAR(3)         NOT NULL DEFAULT 'PEN',
    Subtotal        DECIMAL(12,2)      NOT NULL DEFAULT 0,
    IGV             DECIMAL(12,2)      NOT NULL DEFAULT 0,
    ISC             DECIMAL(12,2)      NOT NULL DEFAULT 0,
    ICBPER          DECIMAL(12,2)      NOT NULL DEFAULT 0,
    Total           DECIMAL(12,2)      NOT NULL DEFAULT 0,
    CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME(),

    CONSTRAINT FK_Invoices_Customer
        FOREIGN KEY (CustomerId) REFERENCES dbo.Customers(Id)
);
GO

-- ---------------------------------------------------
-- Tabla: InvoiceItems (detalle de factura)
-- ---------------------------------------------------
CREATE TABLE dbo.InvoiceItems (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    InvoiceId       INT                NOT NULL,
    ProductId       INT                NOT NULL,
    Quantity        INT                NOT NULL CHECK (Quantity > 0),
    UnitPrice       DECIMAL(10,2)      NOT NULL CHECK (UnitPrice >= 0),
    LineImporte     DECIMAL(12,2)      NOT NULL DEFAULT 0,
    LineIGV         DECIMAL(12,2)      NOT NULL DEFAULT 0,
    LineISC         DECIMAL(12,2)      NOT NULL DEFAULT 0,
    LineICBPER      DECIMAL(12,2)      NOT NULL DEFAULT 0,
    LineSubtotal    AS (Quantity * UnitPrice) PERSISTED,

    CONSTRAINT FK_InvoiceItems_Invoice
        FOREIGN KEY (InvoiceId) REFERENCES dbo.Invoices(Id) ON DELETE CASCADE,

    CONSTRAINT FK_InvoiceItems_Product
        FOREIGN KEY (ProductId) REFERENCES dbo.Products(Id)
);
GO

CREATE INDEX IX_InvoiceItems_InvoiceId ON dbo.InvoiceItems(InvoiceId);
CREATE INDEX IX_Invoices_CustomerId ON dbo.Invoices(CustomerId);
GO

-- ---------------------------------------------------
-- Tabla: StockMovementLog
-- ---------------------------------------------------
CREATE TABLE dbo.StockMovementLog (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    ProductId       INT                NOT NULL,
    InvoiceId       INT                NULL,
    QuantityChange  INT                NOT NULL,
    Reason          VARCHAR(50)        NOT NULL DEFAULT 'SALE_SIMULATED',
    CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME(),

    CONSTRAINT FK_StockLog_Product
        FOREIGN KEY (ProductId) REFERENCES dbo.Products(Id)
);
GO

-- ---------------------------------------------------
-- Tabla: Company (emisora)
-- ---------------------------------------------------
CREATE TABLE dbo.Company (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    Name            VARCHAR(200)       NOT NULL,
    RUC             VARCHAR(11)        NOT NULL UNIQUE,
    Address         VARCHAR(300)       NULL,
    Phone           VARCHAR(50)        NULL,
    Email           VARCHAR(150)       NULL,
    CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

-- ---------------------------------------------------
-- Tabla: TaxRates
-- ---------------------------------------------------
CREATE TABLE dbo.TaxRates (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    TaxCode         VARCHAR(20)        NOT NULL,
    Description     VARCHAR(200)       NULL,
    IsPercentage    BIT                NOT NULL DEFAULT 1,
    Rate            DECIMAL(10,4)      NOT NULL DEFAULT 0.0000,
    UnitAmount      DECIMAL(12,2)      NULL,
    IsActive        BIT                NOT NULL DEFAULT 1,
    CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

-- ---------------------------------------------------
-- Tabla: InvoiceTypes (Factura, Boleta, Nota, etc.)
-- ---------------------------------------------------
CREATE TABLE dbo.InvoiceTypes (
    Id              INT IDENTITY(1,1)  PRIMARY KEY,
    Code            VARCHAR(10)        NOT NULL UNIQUE,
    Description     VARCHAR(100)       NOT NULL,
    SeriesPrefix    VARCHAR(10)        NULL
);
GO
