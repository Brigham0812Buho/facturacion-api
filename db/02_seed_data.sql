-- =====================================================
-- Facturador API - Datos de prueba
-- 02_seed_data.sql (CORREGIDO)
-- Ejecutar después de 01_tables_fixed.sql
-- =====================================================

USE InvoicesDB;
GO

-- ---------------------------------------------------
-- Productos de ejemplo
-- ---------------------------------------------------
INSERT INTO dbo.Products (Sku, Name, UnitPrice, Stock, IsGravadoIGV, ProductIGVRate, ISC_Rate, ICBPER_Unit) VALUES
('SKU-001', 'Cuaderno A4 100 hojas',      8.50,  50, 1, NULL, 0.00, 0.00),
('SKU-002', 'Lapicero azul',              1.20, 200, 1, NULL, 0.00, 0.00),
('SKU-003', 'Mochila escolar',           89.90,  15, 1, NULL, 0.00, 0.00),
('SKU-004', 'Calculadora científica',    45.00,  10, 1, NULL, 0.00, 0.00),
('SKU-005', 'Resma de papel bond A4',    22.00,  30, 1, NULL, 0.00, 0.00);
GO

-- ---------------------------------------------------
-- Clientes de ejemplo (con tipo de documento)
-- ---------------------------------------------------
INSERT INTO dbo.Customers (DocumentType, DocumentNumber, FullName, Email) VALUES
('DNI','70123456',    'Brigham Chunga',      'brigham.demo@example.com'),
('RUC','20456789123', 'Distribuidora Andina S.A.C.', 'contacto@distandina.example.com');
GO

-- ---------------------------------------------------
-- Company (emisora) y tasas fiscales de ejemplo
-- ---------------------------------------------------
INSERT INTO dbo.Company (Name, RUC, Address, Phone, Email) VALUES
('Mi Empresa SAC', '20456789123', 'Av. Principal 123, Lima', '+51 1 2345678', 'ventas@miempresa.example.com');
GO

INSERT INTO dbo.TaxRates (TaxCode, Description, IsPercentage, Rate, UnitAmount, IsActive) VALUES
('IGV', 'Impuesto General a las Ventas', 1, 0.18, NULL, 1),
('ISC', 'Impuesto Selectivo al Consumo (config general)', 1, 0.00, NULL, 1),
('ICBPER', 'ICBPER (envases)', 0, 0.00, 0.30, 1);
GO

INSERT INTO dbo.InvoiceTypes (Code, Description, SeriesPrefix) VALUES
('FACTURA','Factura (comprobante con RUC)','F001'),
('BOLETA','Boleta de venta (DNI)','B001');
GO

-- ---------------------------------------------------
-- Una factura de ejemplo ya emitida, con su detalle
-- ---------------------------------------------------
-- CORREGIDO: Subtotal/Total no cuadraban con la suma del detalle
-- (2 cuadernos @17.00 + 1 lapicero @1.20 = 18.20 de subtotal, no 17.70).
INSERT INTO dbo.Invoices (CompanyId, CustomerId, InvoiceType, InvoiceNumber, Status, Subtotal, IGV, ISC, ICBPER, Total)
VALUES (1, 1, 'FACTURA', 'F001-00000001', 'ISSUED', 18.20, 0.50, 0.00, 0.00, 18.70);
GO

INSERT INTO dbo.InvoiceItems (InvoiceId, ProductId, Quantity, UnitPrice, LineImporte, LineIGV, LineISC, LineICBPER) VALUES
(1, 1, 2, 8.50, 17.00, 0.30, 0.00, 0.00),   -- 2 cuadernos
(1, 2, 1, 1.20, 1.20, 0.20, 0.00, 0.00);   -- 1 lapicero
GO

UPDATE dbo.Products SET Stock = Stock - 2 WHERE Id = 1;
UPDATE dbo.Products SET Stock = Stock - 1 WHERE Id = 2;
GO

INSERT INTO dbo.StockMovementLog (ProductId, InvoiceId, QuantityChange, Reason) VALUES
(1, 1, -2, 'SALE_SIMULATED'),
(2, 1, -1, 'SALE_SIMULATED');
GO
