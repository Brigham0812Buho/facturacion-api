from abc import ABC, abstractmethod
from typing import Optional

from app.domain.entities.sunat import (
    ComprobanteElectronico,
    EstadoComprobanteSunat,
    EstadoSuscripcion,
    ResultadoSunat,
)


class EnvioSunatPort(ABC):
    """Genera, firma y (según el modo) envía el comprobante a SUNAT."""

    entorno: str

    @abstractmethod
    def enviar(self, comprobante: ComprobanteElectronico) -> ResultadoSunat:
        """
        No lanza excepciones por fallas de red o rechazos de SUNAT: las
        devuelve como ResultadoSunat (estado ERROR / RECHAZADO).
        """
        ...


class ComprobanteSunatRepository(ABC):
    @abstractmethod
    def cargar_comprobante(self, factura_id: int) -> Optional[ComprobanteElectronico]: ...

    @abstractmethod
    def obtener_estado(self, factura_id: int) -> Optional[EstadoComprobanteSunat]: ...

    @abstractmethod
    def guardar_resultado(self, factura_id: int, resultado: ResultadoSunat) -> EstadoComprobanteSunat: ...

    @abstractmethod
    def obtener_archivo(self, factura_id: int, tipo: str) -> Optional[bytes]:
        """tipo: 'xml' (XML firmado) o 'cdr' (zip de la constancia de recepción)."""
        ...


class SuscripcionPort(ABC):
    """
    Punto de control comercial: si el cliente tiene una suscripción vigente
    que le permita emitir a SUNAT. Hoy hay una implementación de demo que
    siempre aprueba; el día que exista el sistema de suscripciones, basta
    con implementar este port (consultar el servicio de pagos/licencias).
    """

    @abstractmethod
    def verificar(self) -> EstadoSuscripcion: ...
