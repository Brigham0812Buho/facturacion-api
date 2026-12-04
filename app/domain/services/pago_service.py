"""Reglas de negocio de cobros sobre una factura."""
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from app.domain.entities.pago import (
    EstadoCuenta,
    EstadoPago,
    MetodoPago,
    Pago,
    ResultadoCobro,
)
from app.domain.exceptions import (
    FacturaNotFoundError,
    MontoInvalidoError,
    PagoNotFoundError,
    PagoYaProcesadoError,
)
from app.domain.ports.factura_port import FacturaRepository
from app.domain.ports.pago_port import PagoRepository, PasarelaPagos

_CERO = Decimal("0")
_DOS = Decimal("0.01")


def _redondear(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(_DOS, rounding=ROUND_HALF_UP)


def saldo_factura(factura_id: int, factura_repo: FacturaRepository, pago_repo: PagoRepository) -> tuple[Decimal, Decimal]:
    """Devuelve (saldo, total_factura). Saldo = total + débitos - créditos - pagos."""
    factura = factura_repo.get(factura_id)
    if factura is None:
        raise FacturaNotFoundError(f"Factura {factura_id} no encontrada")
    pagado = pago_repo.total_pagado(factura_id)
    creditos = pago_repo.total_notas(factura_id, "CREDITO")
    debitos = pago_repo.total_notas(factura_id, "DEBITO")
    saldo = _redondear(Decimal(factura.total) + debitos - creditos - pagado)
    return saldo, Decimal(factura.total)


def crear_pago(
    pago_repo: PagoRepository,
    factura_repo: FacturaRepository,
    factura_id: int,
    *,
    monto: Decimal | None,
    metodo: str = MetodoPago.TARJETA,
    pasarela: PasarelaPagos,
) -> Pago:
    """Crea un pago PENDIENTE por el saldo (o por un abono parcial) de la factura."""
    if metodo not in MetodoPago.TODOS:
        raise MontoInvalidoError(f"Método de pago inválido: {metodo}")

    saldo, _ = saldo_factura(factura_id, factura_repo, pago_repo)
    importe = _redondear(Decimal(monto) if monto is not None else saldo)
    if importe <= 0:
        raise MontoInvalidoError("El monto del pago debe ser mayor a cero")
    if importe > saldo:
        raise MontoInvalidoError(f"El monto supera el saldo pendiente ({saldo})")

    factura = factura_repo.get(factura_id)
    return pago_repo.crear(Pago(
        id=None,
        factura_id=factura_id,
        monto=importe,
        moneda=factura.moneda if factura else "PEN",
        metodo=metodo,
        estado=EstadoPago.PENDIENTE,
        proveedor=pasarela.proveedor,
        modo=pasarela.modo,
        referencia=f"P{factura_id}-{uuid4().hex[:10].upper()}",
        external_id=None,
        autorizacion=None,
        marca=None,
        ultimos4=None,
        cuotas=1,
        error_codigo=None,
        error_mensaje=None,
    ))


def _exigir_saldo(pago: Pago, factura_repo: FacturaRepository, pago_repo: PagoRepository) -> None:
    """El pago aún cabe en el saldo al momento de aprobarlo.

    El saldo solo descuenta pagos aprobados, así que dos pagos PENDIENTE creados
    por el total pasaban ambos el control de `crear_pago`. Se vuelve a medir
    justo antes de cobrar (este pago, al estar pendiente, no está descontado).
    """
    saldo, _ = saldo_factura(pago.factura_id, factura_repo, pago_repo)
    if _redondear(Decimal(pago.monto)) > saldo:
        raise MontoInvalidoError(
            f"El pago de {_redondear(Decimal(pago.monto))} supera el saldo pendiente ({saldo}); "
            "crea un pago por el saldo"
        )


def cobrar_con_tarjeta(
    pago_repo: PagoRepository,
    pasarela: PasarelaPagos,
    pago_id: int,
    *,
    factura_repo: FacturaRepository,
    numero: str,
    vencimiento: str,
    cvv: str,
    titular: str,
    cuotas: int = 1,
) -> Pago:
    pago = pago_repo.get(pago_id)
    if pago is None:
        raise PagoNotFoundError(f"Pago {pago_id} no encontrado")
    if pago.estado in EstadoPago.FINALES:
        raise PagoYaProcesadoError(f"El pago {pago_id} ya está {pago.estado}")
    _exigir_saldo(pago, factura_repo, pago_repo)

    resultado: ResultadoCobro = pasarela.cobrar_tarjeta(
        pago, numero=numero, vencimiento=vencimiento, cvv=cvv, titular=titular, cuotas=cuotas,
    )
    return pago_repo.actualizar(
        pago_id,
        estado=resultado.estado,
        external_id=resultado.external_id,
        autorizacion=resultado.autorizacion,
        marca=resultado.marca,
        ultimos4=resultado.ultimos4,
        cuotas=resultado.cuotas,
        error_codigo=resultado.error_codigo,
        error_mensaje=resultado.error_mensaje,
        payload=resultado.payload,
    )


def confirmar_pago(
    pago_repo: PagoRepository,
    pago_id: int,
    resultado: ResultadoCobro,
    *,
    monto: Decimal | None = None,
    moneda: str | None = None,
) -> Pago:
    """Aplica la respuesta de la pasarela. `monto` y `moneda` son los que la pasarela
    dice haber cobrado: si no coinciden con el pago, la respuesta es de otro cobro."""
    pago = pago_repo.get(pago_id)
    if pago is None:
        raise PagoNotFoundError(f"Pago {pago_id} no encontrado")
    if pago.estado in EstadoPago.FINALES:
        raise PagoYaProcesadoError(f"El pago {pago_id} ya está {pago.estado}")
    if monto is not None and _redondear(Decimal(monto)) != _redondear(Decimal(pago.monto)):
        raise MontoInvalidoError(
            f"La pasarela cobró {_redondear(Decimal(monto))} y el pago {pago_id} es por {_redondear(Decimal(pago.monto))}"
        )
    if moneda is not None and pago.moneda and moneda.upper() != pago.moneda.upper():
        raise MontoInvalidoError(f"La pasarela cobró en {moneda} y el pago {pago_id} es en {pago.moneda}")
    return pago_repo.actualizar(
        pago_id,
        estado=resultado.estado,
        external_id=resultado.external_id,
        autorizacion=resultado.autorizacion,
        marca=resultado.marca,
        ultimos4=resultado.ultimos4,
        cuotas=resultado.cuotas,
        error_codigo=resultado.error_codigo,
        error_mensaje=resultado.error_mensaje,
        payload=resultado.payload,
    )


def cobrar_en_efectivo(pago_repo: PagoRepository, pago_id: int, *, factura_repo: FacturaRepository,
                       referencia: str | None = None) -> Pago:
    pago = pago_repo.get(pago_id)
    if pago is None:
        raise PagoNotFoundError(f"Pago {pago_id} no encontrado")
    if pago.estado in EstadoPago.FINALES:
        raise PagoYaProcesadoError(f"El pago {pago_id} ya está {pago.estado}")
    _exigir_saldo(pago, factura_repo, pago_repo)
    return pago_repo.actualizar(
        pago_id,
        estado=EstadoPago.APROBADO,
        external_id=referencia or pago.referencia,
        autorizacion="EFECTIVO",
        cuotas=1,
    )


def anular_pago(pago_repo: PagoRepository, pago_id: int) -> Pago:
    pago = pago_repo.get(pago_id)
    if pago is None:
        raise PagoNotFoundError(f"Pago {pago_id} no encontrado")
    if pago.estado == EstadoPago.ANULADO:
        raise PagoYaProcesadoError(f"El pago {pago_id} ya está anulado")
    if pago.estado != EstadoPago.APROBADO:
        raise PagoYaProcesadoError("Solo se puede anular un pago aprobado")
    return pago_repo.actualizar(pago_id, estado=EstadoPago.ANULADO)


def estado_cuenta(pago_repo: PagoRepository, factura_repo: FacturaRepository, factura_id: int) -> EstadoCuenta:
    factura = factura_repo.get(factura_id)
    if factura is None:
        raise FacturaNotFoundError(f"Factura {factura_id} no encontrada")
    pagado = pago_repo.total_pagado(factura_id)
    creditos = pago_repo.total_notas(factura_id, "CREDITO")
    debitos = pago_repo.total_notas(factura_id, "DEBITO")
    saldo = _redondear(Decimal(factura.total) + debitos - creditos - pagado)
    return EstadoCuenta(
        factura_id=factura.id,
        numero=factura.numero_completo,
        total=Decimal(factura.total),
        pagado=pagado,
        notas_credito=creditos,
        notas_debito=debitos,
        saldo=saldo,
        pagos=pago_repo.listar_por_factura(factura_id),
    )
