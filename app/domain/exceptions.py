"""
Excepciones de dominio.

Equivalen a los @ResultCode que devuelve sp_CrearFactura en SQL Server
(EMPTY_ITEMS, CUSTOMER_NOT_FOUND, INSUFFICIENT_STOCK, etc.), pero como
excepciones de Python. La capa API las traduce a códigos HTTP en un único
lugar (app/infrastructure/api/errors.py).
"""


class DomainError(Exception):
    code = "ERROR"


class EmptyItemsError(DomainError):
    code = "EMPTY_ITEMS"


class CantidadInvalidaError(DomainError):
    code = "INVALID_QUANTITY"


class TipoComprobanteInvalidoError(DomainError):
    code = "INVALID_INVOICE_TYPE"


class ComprobanteNoPermitidoError(DomainError):
    """El tipo de comprobante no corresponde al documento del cliente (FACTURA sin RUC)."""

    code = "INVALID_CUSTOMER_DOC"


class ClienteNotFoundError(DomainError):
    code = "CUSTOMER_NOT_FOUND"


class ClienteDuplicadoError(DomainError):
    code = "DUPLICATE_CUSTOMER"


class ProductoNotFoundError(DomainError):
    code = "PRODUCT_NOT_FOUND"


class ProductoInactivoError(DomainError):
    code = "PRODUCT_INACTIVE"


class ProductoDuplicadoError(DomainError):
    code = "DUPLICATE_PRODUCT"


class InsufficientStockError(DomainError):
    code = "INSUFFICIENT_STOCK"

    def __init__(self, producto_nombre: str, mensaje: str | None = None):
        self.producto_nombre = producto_nombre
        super().__init__(mensaje or f"Stock insuficiente para: {producto_nombre}")


class DocumentoInvalidoError(DomainError):
    code = "INVALID_DOCUMENT"


class FacturaNotFoundError(DomainError):
    code = "INVOICE_NOT_FOUND"


# ---------- SUNAT ----------
class ComprobanteYaEnviadoError(DomainError):
    code = "ALREADY_SENT"


class ConfiguracionSunatInvalidaError(DomainError):
    code = "INVALID_SUNAT_CONFIG"


class CertificadoInvalidoError(DomainError):
    code = "INVALID_CERTIFICATE"


class SuscripcionRequeridaError(DomainError):
    code = "SUBSCRIPTION_REQUIRED"


# ---------- Pagos ----------
class PagoNotFoundError(DomainError):
    code = "PAYMENT_NOT_FOUND"


class PagoYaProcesadoError(DomainError):
    code = "PAYMENT_ALREADY_PROCESSED"


class MontoInvalidoError(DomainError):
    code = "INVALID_AMOUNT"


class TarjetaInvalidaError(DomainError):
    code = "INVALID_CARD"


class PasarelaError(DomainError):
    code = "PAYMENT_GATEWAY_ERROR"


# ---------- Notas de crédito/débito ----------
class NotaNotFoundError(DomainError):
    code = "NOTE_NOT_FOUND"


class NotaInvalidaError(DomainError):
    code = "INVALID_NOTE"


# ---------- Autenticación ----------
class CredencialesInvalidasError(DomainError):
    code = "INVALID_CREDENTIALS"
