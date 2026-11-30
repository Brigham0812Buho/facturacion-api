from app.domain.entities.sunat import EstadoSuscripcion
from app.domain.ports.sunat_port import SuscripcionPort


class SuscripcionDemo(SuscripcionPort):
    """Siempre activa. Reemplazar por la verificación real cuando exista."""

    def verificar(self) -> EstadoSuscripcion:
        return EstadoSuscripcion(
            activa=True,
            plan="DEMO",
            mensaje="Modo demostración: la verificación de suscripción aún no está implementada.",
        )
