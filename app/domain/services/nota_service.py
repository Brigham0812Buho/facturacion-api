"""Reglas de negocio de notas de crédito (07) y débito (08)."""
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, List

from app.domain.entities.nota import (
    FACTURA_ANULADA,
    MOTIVO_DEVOLUCION_POR_ITEM,
    MOTIVOS_CREDITO,
    MOTIVOS_CREDITO_TOTAL,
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


def _linea_desde_factura(linea, cantidad: int, previas: List[LineaNota] | None = None) -> LineaNota:
    """Parte proporcional de la línea de la factura.

    Si esta nota completa lo que quedaba de la línea, se toma el resto exacto
    (importe de la factura menos lo ya acreditado) en vez de la proporción: así
    varias notas parciales suman justo la línea, sin un céntimo de más que
    bloquee la última unidad.
    """
    previas = previas or []
    ya = sum(p.cantidad for p in previas)
    if previas and ya + cantidad == linea.cantidad:
        def resto(total: Decimal, campo: str) -> Decimal:
            return _redondear(Decimal(total) - sum((getattr(p, campo) for p in previas), _CERO))
        valor_venta, igv = resto(linea.importe, "valor_venta"), resto(linea.igv, "igv")
        isc, icbper = resto(linea.isc, "isc"), resto(linea.icbper, "icbper")
    else:
        proporcion = Decimal(cantidad) / Decimal(linea.cantidad)
        valor_venta = _redondear(linea.importe * proporcion)
        igv = _redondear(linea.igv * proporcion)
        isc = _redondear(linea.isc * proporcion)
        icbper = _redondear(linea.icbper * proporcion)
    return LineaNota(
        producto_id=linea.producto_id,
        codigo=linea.codigo,
        descripcion=linea.descripcion,
        cantidad=cantidad,
        valor_unitario=linea.valor_unitario,
        valor_venta=valor_venta,
        igv=igv,
        isc=isc,
        icbper=icbper,
        gravado_igv=linea.gravado_igv,
        tasa_igv=linea.tasa_igv,
        tasa_isc=linea.tasa_isc,
        icbper_unitario=linea.icbper_unitario,
    )


def _lineas_por_items(
    factura: FacturaParaNota,
    items: Iterable[tuple[int, int]],
    notas_previas: Iterable[Nota] = (),
) -> List[LineaNota]:
    """Líneas de la nota por ítems. `notas_previas` son las notas de crédito vigentes de la
    factura: lo ya acreditado de cada producto se descuenta de lo que aún se puede acreditar."""
    solicitado: dict[int, int] = {}
    for producto_id, cantidad in items:
        if cantidad <= 0:
            raise NotaInvalidaError("La cantidad de cada ítem debe ser mayor a cero")
        solicitado[producto_id] = solicitado.get(producto_id, 0) + cantidad

    previas: dict[int, List[LineaNota]] = {}
    for nota in notas_previas:
        for linea in nota.lineas:
            if linea.producto_id is not None:
                previas.setdefault(linea.producto_id, []).append(linea)

    disponibles = {l.producto_id: l for l in factura.lineas}
    lineas: List[LineaNota] = []
    for producto_id, cantidad in solicitado.items():
        origen = disponibles.get(producto_id)
        if origen is None:
            raise NotaInvalidaError(f"El producto {producto_id} no forma parte de la factura {factura.id}")
        ya = sum(p.cantidad for p in previas.get(producto_id, []))
        if cantidad + ya > origen.cantidad:
            if ya:
                raise NotaInvalidaError(
                    f"No puedes acreditar {cantidad} unidades del producto {producto_id}: la factura tiene "
                    f"{origen.cantidad} y ya se acreditaron {ya} (quedan {origen.cantidad - ya})"
                )
            raise NotaInvalidaError(
                f"No puedes acreditar {cantidad} unidades del producto {producto_id}; "
                f"la factura solo tiene {origen.cantidad}"
            )
        lineas.append(_linea_desde_factura(origen, cantidad, previas.get(producto_id)))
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
    if factura.estado == FACTURA_ANULADA:
        raise NotaInvalidaError(
            f"La factura {factura.serie}-{factura.numero} está anulada; no admite más notas"
        )
    anula_factura = tipo == TIPO_CREDITO and motivo_codigo in MOTIVOS_CREDITO_TOTAL
    if anula_factura and (items or monto is not None):
        raise NotaInvalidaError(
            f"El motivo {motivo_codigo} ({MOTIVOS_CREDITO[motivo_codigo]}) anula la operación completa: "
            "la nota cubre toda la factura, sin ítems ni monto"
        )
    if tipo == TIPO_CREDITO and motivo_codigo == MOTIVO_DEVOLUCION_POR_ITEM and not items:
        raise NotaInvalidaError("La devolución por ítem (07) requiere los ítems devueltos")

    creditos_previos = [
        n for n in repo.listar_por_factura(factura_id)
        if n.tipo == TIPO_CREDITO and n.estado != "ANULADA"
    ]

    if items:
        lineas = _lineas_por_items(factura, items, creditos_previos if tipo == TIPO_CREDITO else ())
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
        acreditado = sum((n.total for n in creditos_previos), _CERO)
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
    ), anular_factura=anula_factura)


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
