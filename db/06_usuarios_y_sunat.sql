-- =====================================================
-- 06_usuarios_y_sunat.sql
-- -----------------------------------------------------
-- Usuarios de la API (login) y facturación electrónica SUNAT.
-- Idempotente: se puede ejecutar varias veces.
-- =====================================================

USE InvoicesDB;
GO

-- ---------------------------------------------------
-- Tabla: Users (login de la app)
-- ---------------------------------------------------
IF OBJECT_ID('dbo.Users', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.Users (
        Id              INT IDENTITY(1,1)  PRIMARY KEY,
        Username        VARCHAR(50)        NOT NULL UNIQUE,
        PasswordHash    VARCHAR(200)       NOT NULL,   -- pbkdf2_sha256$iter$salt$hash
        FullName        VARCHAR(150)       NOT NULL,
        Role            VARCHAR(20)        NOT NULL CHECK (Role IN ('ADMIN', 'VENDEDOR')),
        IsActive        BIT                NOT NULL DEFAULT 1,
        CreatedAt       DATETIME2          NOT NULL DEFAULT SYSUTCDATETIME()
    );
END
GO

-- Usuarios por defecto (SOLO para pruebas/demo; cambia las contraseñas
-- antes de usar esto con datos reales):
--   admin    / admin123     (ADMIN: además configura SUNAT)
--   vendedor / vendedor123  (VENDEDOR: clientes, productos y facturas)
IF NOT EXISTS (SELECT 1 FROM dbo.Users WHERE Username = 'admin')
    INSERT INTO dbo.Users (Username, PasswordHash, FullName, Role) VALUES
    ('admin', 'pbkdf2_sha256$390000$ovZgEsvrITV3SQhW0Iz5pA==$tTktJTkKIoCEuh3RjmdfOz1vBM4mVwoxLf8YgC3vMxk=', 'Administrador', 'ADMIN');

IF NOT EXISTS (SELECT 1 FROM dbo.Users WHERE Username = 'vendedor')
    INSERT INTO dbo.Users (Username, PasswordHash, FullName, Role) VALUES
    ('vendedor', 'pbkdf2_sha256$390000$Ep2AdDh5wvinIMf08/Pgmw==$JXLnNVxi5k40N6EogShA492rk2eJezeSnfWTP7/9N5g=', 'Vendedor', 'VENDEDOR');
GO

-- ---------------------------------------------------
-- Tabla: SunatConfig (fila única, editada desde la app)
-- ---------------------------------------------------
IF OBJECT_ID('dbo.SunatConfig', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SunatConfig (
        Id                      INT            NOT NULL PRIMARY KEY CHECK (Id = 1),
        Mode                    VARCHAR(20)    NOT NULL DEFAULT 'simulacion'
                                CHECK (Mode IN ('simulacion', 'beta', 'produccion')),
        Ruc                     VARCHAR(11)    NULL,
        BusinessName            VARCHAR(200)   NULL,
        TradeName               VARCHAR(200)   NULL,
        Address                 VARCHAR(300)   NULL,
        Ubigeo                  VARCHAR(6)     NULL,
        EstablishmentCode       VARCHAR(4)     NULL,
        SolUser                 VARCHAR(50)    NULL,
        SolPasswordEnc          VARBINARY(MAX) NULL,   -- cifrado (Fernet) con SECRET_KEY
        CertificateEnc          VARBINARY(MAX) NULL,   -- .pfx cifrado
        CertificatePasswordEnc  VARBINARY(MAX) NULL,
        UpdatedAt               DATETIME2      NULL,
        UpdatedBy               VARCHAR(50)    NULL
    );
END
GO

-- ---------------------------------------------------
-- Tabla: InvoiceSunat (estado del comprobante ante SUNAT)
-- ---------------------------------------------------
IF OBJECT_ID('dbo.InvoiceSunat', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.InvoiceSunat (
        InvoiceId           INT             NOT NULL PRIMARY KEY,
        Environment         VARCHAR(20)     NULL,       -- simulacion | beta | produccion
        Status              VARCHAR(20)     NOT NULL DEFAULT 'PENDIENTE',
        FileName            VARCHAR(100)    NULL,       -- RUC-01-F001-1
        HashCode            VARCHAR(100)    NULL,       -- DigestValue de la firma
        ResponseCode        VARCHAR(10)     NULL,
        ResponseDescription VARCHAR(1000)   NULL,
        Observations        VARCHAR(MAX)    NULL,
        SignedXml           VARBINARY(MAX)  NULL,
        CdrZip              VARBINARY(MAX)  NULL,
        Attempts            INT             NOT NULL DEFAULT 0,
        LastAttemptAt       DATETIME2       NULL,

        CONSTRAINT FK_InvoiceSunat_Invoice
            FOREIGN KEY (InvoiceId) REFERENCES dbo.Invoices(Id)
    );
    CREATE INDEX IX_InvoiceSunat_Status ON dbo.InvoiceSunat(Status);
END
GO
