"""
Excepciones de dominio.

Equivalen a los @ResultCode que devolvía sp_CrearFactura en SQL Server
(EMPTY_ITEMS, CUSTOMER_NOT_FOUND, INSUFFICIENT_STOCK, etc.), pero como
excepciones de Python que la capa API traduce a códigos HTTP.
"""


class DomainError(Exception):
    code = "ERROR"


class EmptyItemsError(DomainError):
    code = "EMPTY_ITEMS"


class ClienteNotFoundError(DomainError):
    code = "CUSTOMER_NOT_FOUND"


class ProductoNotFoundError(DomainError):
    code = "PRODUCT_NOT_FOUND"


class ProductoInactivoError(DomainError):
    code = "PRODUCT_INACTIVE"


class InsufficientStockError(DomainError):
    code = "INSUFFICIENT_STOCK"

    def __init__(self, producto_nombre: str):
        self.producto_nombre = producto_nombre
        super().__init__(f"Stock insuficiente para: {producto_nombre}")


class DocumentoInvalidoError(DomainError):
    code = "INVALID_DOCUMENT"
