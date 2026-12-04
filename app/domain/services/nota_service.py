"""Reglas de negocio de notas de crédito (07) y débito (08)."""
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, List

from app.domain.entities.nota import (
    MOTIVOS_CREDITO,
    MOTIVOS_DEBITO,
    TIPO_CREDITO,
    TIPO_DEBITO,
    FacturaParaNota,
    LineaNota,
    Nota,
    NotaElectronica,
)
from app.domain.entities.sunat import EstadoComprobanteSunat, EstadoSunat
from app.domain.exceptions import (
    ComprobanteYaEnviadoError,
    FacturaNotFoundError,
    MontoInvalidoError,
    NotaInvalidaError,
    NotaNotFoundError,
    SuscripcionRequeridaError,
)
from app.domain.ports.nota_port import NotaRepository
from app.domain.ports.sunat_port import EnvioSunatPort, SuscripcionPort

_CERO = Decimal("0")
_DOS = Decimal("0.01")


def _redondear(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(_DOS, rounding=ROUND_HALF_UP)


def _serie(tipo: str, factura_tipo: str) -> str:
    prefijo = "F" if factura_tipo == "FACTURA" else "B"
    letra = "C" if tipo == TIPO_CREDITO else "D"
    return f"{prefijo}{letra}01"


def _motivo(tipo: str, codigo: str, descripcion: str | None) -> str:
    catalogo = MOTIVOS_CREDITO if tipo == TIPO_CREDITO else MOTIVOS_DEBITO
    if codigo not in catalogo:
        raise NotaInvalidaError(f"El motivo {codigo!r} no es válido para una nota de {tipo.lower()}")
    return (descripcion or catalogo[codigo]).strip()


def _linea_desde_factura(linea, cantidad: int) -> LineaNota:
    proporcion = Decimal(cantidad) / Decimal(linea.cantidad)
    return LineaNota(
        producto_id=linea.producto_id,
        codigo=linea.codigo,
        descripcion=linea.descripcion,
        cantidad=cantidad,
        valor_unitario=linea.valor_unitario,
        valor_venta=_redondear(linea.importe * proporcion),
        igv=_redondear(linea.igv * proporcion),
        isc=_redondear(linea.isc * proporcion),
        icbper=_redondear(linea.icbper * proporcion),
        gravado_igv=linea.gravado_igv,
        tasa_igv=linea.tasa_igv,
        tasa_isc=linea.tasa_isc,
        icbper_unitario=linea.icbper_unitario,
    )


def _lineas_por_items(factura: FacturaParaNota, items: Iterable[tuple[int, int]]) -> List[LineaNota]:
    solicitado: dict[int, int] = {}
    for producto_id, cantidad in items:
        if cantidad <= 0:
            raise NotaInvalidaError("La cantidad de cada ítem debe ser mayor a cero")
        solicitado[producto_id] = solicitado.get(producto_id, 0) + cantidad

    disponibles = {l.producto_id: l for l in factura.lineas}
    lineas: List[LineaNota] = []
    for producto_id, cantidad in solicitado.items():
        origen = disponibles.get(producto_id)
        if origen is None:
            raise NotaInvalidaError(f"El producto {producto_id} no forma parte de la factura {factura.id}")
        if cantidad > origen.cantidad:
            raise NotaInvalidaError(
                f"No puedes acreditar {cantidad} unidades del producto {producto_id}; "
                f"la factura solo tiene {origen.cantidad}"
            )
        lineas.append(_linea_desde_factura(origen, cantidad))
    if not lineas:
        raise NotaInvalidaError("La nota debe tener al menos un ítem")
    return lineas


def _linea_por_monto(monto: Decimal, tasa_igv: Decimal, descripcion: str) -> LineaNota:
    if monto <= 0:
        raise MontoInvalidoError("El monto de la nota debe ser mayor a cero")
    base = _redondear(monto / (Decimal("1") + tasa_igv))
    igv = _redondear(monto - base)
    return LineaNota(
        producto_id=None,
        codigo="AJUSTE",
        descripcion=descripcion[:150],
        cantidad=1,
        valor_unitario=base,
        valor_venta=base,
        igv=igv,
        isc=_CERO,
        icbper=_CERO,
        gravado_igv=True,
        tasa_igv=tasa_igv,
        tasa_isc=_CERO,
        icbper_unitario=_CERO,
    )


def crear_nota(
    repo: NotaRepository,
    factura_id: int,
    *,
    tipo: str,
    motivo_codigo: str,
    motivo_descripcion: str | None = None,
    items: Iterable[tuple[int, int]] | None = None,
    monto: Decimal | None = None,
    usuario: str | None = None,
    tasa_igv: Decimal = Decimal("0.18"),
) -> Nota:
    """
    Crea una nota. Sin `items` ni `monto` la nota cubre la factura completa.

    Una nota de crédito no puede superar el saldo acreditable de la factura
    (total menos notas de crédito anteriores); una de débito sí puede aumentar
    el importe adeudado.
    """
    if tipo not in (TIPO_CREDITO, TIPO_DEBITO):
        raise NotaInvalidaError("El tipo debe ser CREDITO o DEBITO")

    factura = repo.factura_para_nota(factura_id)
    if factura is None:
        raise FacturaNotFoundError(f"Factura {factura_id} no encontrada")

    motivo = _motivo(tipo, motivo_codigo, motivo_descripcion)

    if items:
        lineas = _lineas_por_items(factura, items)
    elif monto is not None:
        lineas = [_linea_por_monto(monto, tasa_igv, motivo)]
    else:
        if tipo == TIPO_DEBITO:
            raise NotaInvalidaError("Una nota de débito requiere ítems o un monto")
        lineas = [
            LineaNota(
                producto_id=l.producto_id,
                codigo=l.codigo,
                descripcion=l.descripcion,
                cantidad=l.cantidad,
                valor_unitario=l.valor_unitario,
                valor_venta=l.importe,
                igv=l.igv,
                isc=l.isc,
                icbper=l.icbper,
                gravado_igv=l.gravado_igv,
                tasa_igv=l.tasa_igv,
                tasa_isc=l.tasa_isc,
                icbper_unitario=l.icbper_unitario,
            )
            for l in factura.lineas
        ]

    subtotal = _redondear(sum((l.valor_venta for l in lineas), _CERO))
    igv = _redondear(sum((l.igv for l in lineas), _CERO))
    isc = _redondear(sum((l.isc for l in lineas), _CERO))
    icbper = _redondear(sum((l.icbper for l in lineas), _CERO))
    total = _redondear(subtotal + igv + isc + icbper)

    if total <= 0:
        raise MontoInvalidoError("El total de la nota debe ser mayor a cero")

    if tipo == TIPO_CREDITO:
        acreditado = sum(
            (n.total for n in repo.listar_por_factura(factura_id)
             if n.tipo == TIPO_CREDITO and n.estado != "ANULADA"),
            _CERO,
        )
        disponible = _redondear(Decimal(factura.total) - acreditado)
        if total > disponible:
            raise MontoInvalidoError(
                f"La nota de crédito supera el saldo acreditable de la factura ({disponible} {factura.moneda})"
            )

    serie = _serie(tipo, factura.tipo_comprobante)
    numero = repo.siguiente_numero(tipo, serie)

    return repo.crear(Nota(
        id=None,
        factura_id=factura.id,
        tipo=tipo,
        serie=serie,
        numero=numero,
        fecha=None,
        moneda=factura.moneda,
        motivo_codigo=motivo_codigo,
        motivo_descripcion=motivo,
        subtotal=subtotal,
        igv=igv,
        isc=isc,
        icbper=icbper,
        total=total,
        estado="EMITIDA",
        lineas=lineas,
        numero_factura=f"{factura.serie}-{factura.numero}",
        creado_por=usuario,
    ))


def enviar_nota(
    nota_id: int,
    repo: NotaRepository,
    gateway: EnvioSunatPort,
    suscripcion: SuscripcionPort,
) -> EstadoComprobanteSunat:
    actual = repo.obtener_estado(nota_id)
    if actual is not None:
        if actual.estado in EstadoSunat.FINALES:
            raise ComprobanteYaEnviadoError(
                f"La nota {nota_id} ya fue procesada por SUNAT ({actual.estado})"
            )
        if actual.estado == EstadoSunat.SIMULADO and gateway.entorno == "simulacion":
            raise ComprobanteYaEnviadoError(
                f"La nota {nota_id} ya se simuló; cambia el modo a beta o producción para enviarla"
            )

    nota = repo.cargar_nota_electronica(nota_id)
    if nota is None:
        raise NotaNotFoundError(f"Nota {nota_id} no encontrada")

    if gateway.entorno != "simulacion":
        estado = suscripcion.verificar()
        if not estado.activa:
            raise SuscripcionRequeridaError(
                estado.mensaje or "Necesitas una suscripción activa para emitir comprobantes ante SUNAT"
            )

    resultado = gateway.enviar(nota)
    return repo.guardar_resultado(nota_id, resultado)


def motivo_por_codigo(tipo: str, codigo: str) -> str:
    catalogo = MOTIVOS_CREDITO if tipo == TIPO_CREDITO else MOTIVOS_DEBITO
    return catalogo.get(codigo, "Otros conceptos")
