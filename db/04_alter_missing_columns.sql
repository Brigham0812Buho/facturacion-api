-- =====================================================
-- 03_alter_missing_columns.sql
-- -----------------------------------------------------
-- La entidad Cliente del dominio (app/domain/entities/cliente.py)
-- espera direccion/telefono, y Producto espera almacen_producto_ref
-- (el "gancho" para el futuro módulo de Almacenes en Java), pero
-- dbo.Customers y dbo.Products no tenían esas columnas.
-- Ejecutar UNA VEZ, después de 01_tables_fixed.sql.
-- =====================================================

USE InvoicesDB;
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('dbo.Customers') AND name = 'Address'
)
BEGIN
    ALTER TABLE dbo.Customers ADD Address VARCHAR(300) NULL;
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('dbo.Customers') AND name = 'Phone'
)
BEGIN
    ALTER TABLE dbo.Customers ADD Phone VARCHAR(50) NULL;
END
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.columns
    WHERE object_id = OBJECT_ID('dbo.Products') AND name = 'AlmacenProductoRef'
)
BEGIN
    ALTER TABLE dbo.Products ADD AlmacenProductoRef VARCHAR(100) NULL;
END
GO
