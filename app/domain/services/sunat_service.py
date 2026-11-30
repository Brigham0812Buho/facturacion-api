from app.domain.entities.sunat import EstadoComprobanteSunat, EstadoSunat
from app.domain.exceptions import (
    ComprobanteYaEnviadoError,
    FacturaNotFoundError,
    SuscripcionRequeridaError,
)
from app.domain.ports.sunat_port import ComprobanteSunatRepository, EnvioSunatPort, SuscripcionPort


def verificar_suscripcion(suscripcion: SuscripcionPort) -> None:
    estado = suscripcion.verificar()
    if not estado.activa:
        raise SuscripcionRequeridaError(
            estado.mensaje or "Necesitas una suscripción activa para emitir comprobantes ante SUNAT"
        )


def enviar_comprobante(
    factura_id: int,
    repo: ComprobanteSunatRepository,
    gateway: EnvioSunatPort,
    suscripcion: SuscripcionPort,
) -> EstadoComprobanteSunat:
    """
    Genera, firma y envía (o simula) el comprobante de una factura.

    - ACEPTADO / OBSERVADO / RECHAZADO son definitivos: no se reenvía el
      mismo número (un rechazado requiere emitir un comprobante nuevo).
    - SIMULADO solo se vuelve a procesar si el modo actual ya no es simulación.
    """
    actual = repo.obtener_estado(factura_id)
    if actual is not None:
        if actual.estado in EstadoSunat.FINALES:
            raise ComprobanteYaEnviadoError(
                f"La factura {factura_id} ya fue procesada por SUNAT ({actual.estado})"
            )
        if actual.estado == EstadoSunat.SIMULADO and gateway.entorno == "simulacion":
            raise ComprobanteYaEnviadoError(
                f"La factura {factura_id} ya se simuló; cambia el modo a beta o producción para enviarla"
            )

    comprobante = repo.cargar_comprobante(factura_id)
    if comprobante is None:
        raise FacturaNotFoundError(f"Factura {factura_id} no encontrada")

    if gateway.entorno != "simulacion":
        verificar_suscripcion(suscripcion)

    resultado = gateway.enviar(comprobante)
    return repo.guardar_resultado(factura_id, resultado)
