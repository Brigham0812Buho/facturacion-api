"""Entidades de cobros asociados a una factura."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


class EstadoPago:
    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    ANULADO = "ANULADO"
    ERROR = "ERROR"

    FINALES = (APROBADO, RECHAZADO, ANULADO)


class MetodoPago:
    TARJETA = "TARJETA"
    YAPE = "YAPE"
    PLIN = "PLIN"
    EFECTIVO = "EFECTIVO"
    TRANSFERENCIA = "TRANSFERENCIA"

    TODOS = (TARJETA, YAPE, PLIN, EFECTIVO, TRANSFERENCIA)


@dataclass(frozen=True)
class Pago:
    id: int | None
    factura_id: int
    monto: Decimal
    moneda: str
    metodo: str
    estado: str
    proveedor: str
    modo: str
    referencia: str | None
    external_id: str | None
    autorizacion: str | None
    marca: str | None
    ultimos4: str | None
    cuotas: int
    error_codigo: str | None
    error_mensaje: str | None
    creado_en: datetime | None = None
    actualizado_en: datetime | None = None


@dataclass(frozen=True)
class EstadoCuenta:
    factura_id: int
    numero: str | None
    total: Decimal
    pagado: Decimal
    notas_credito: Decimal
    notas_debito: Decimal
    saldo: Decimal
    pagos: list[Pago]


@dataclass
class ResultadoCobro:
    """Respuesta normalizada de la pasarela (Izipay o simulador)."""

    estado: str
    external_id: str | None = None
    autorizacion: str | None = None
    marca: str | None = None
    ultimos4: str | None = None
    cuotas: int = 1
    error_codigo: str | None = None
    error_mensaje: str | None = None
    payload: str | None = None


@dataclass(frozen=True)
class SesionPago:
    """Datos que el frontend necesita para abrir el formulario de la pasarela."""

    pago_id: int
    referencia: str
    proveedor: str
    modo: str
    simulado: bool
    monto: Decimal
    moneda: str
    form_token: str | None = None
    public_key: str | None = None
    js_url: str | None = None
    mensaje: Optional[str] = None
