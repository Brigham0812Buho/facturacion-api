"""Gestión de la configuración SUNAT editable desde la app."""
from dataclasses import replace

from app.domain.ports.sunat_port import SuscripcionPort
from app.domain.services.sunat_service import verificar_suscripcion
from app.infrastructure.repositories.sunat_repo import SQLAlchemySunatConfigRepo
from .certificado import Certificado
from .gateway import SunatGateway
from .settings import SunatSettings, ValoresSunat, construir_settings, validar_certificado, valores_desde_env

# Para "conservar el valor actual" cuando un campo no viene en la petición.
SIN_CAMBIO = object()


class ServicioConfiguracionSunat:
    def __init__(self, repo: SQLAlchemySunatConfigRepo, suscripcion: SuscripcionPort):
        self.repo = repo
        self.suscripcion = suscripcion

    def valores_actuales(self) -> ValoresSunat:
        return self.repo.obtener() or valores_desde_env()

    def settings(self) -> SunatSettings:
        return construir_settings(self.valores_actuales())

    def gateway(self) -> SunatGateway:
        return SunatGateway(self.settings())

    def actualizar(
        self,
        *,
        usuario: str,
        modo: str,
        ruc: str,
        razon_social: str,
        nombre_comercial: str | None,
        direccion: str,
        ubigeo: str,
        cod_establecimiento: str | None,
        usuario_sol: str | None,
        clave_sol=SIN_CAMBIO,
    ) -> SunatSettings:
        actual = self.valores_actuales()
        nuevo = replace(
            actual,
            modo=modo,
            ruc=ruc,
            razon_social=razon_social,
            nombre_comercial=nombre_comercial,
            direccion=direccion,
            ubigeo=ubigeo,
            cod_establecimiento=cod_establecimiento,
            usuario_sol=usuario_sol,
            clave_sol=actual.clave_sol if clave_sol is SIN_CAMBIO else (clave_sol or None),
            origen="base_de_datos",
        )
        if nuevo.modo != "simulacion":
            verificar_suscripcion(self.suscripcion)
        construir_settings(nuevo)  # valida antes de guardar (lanza 422 si falta algo)
        self.repo.guardar(nuevo, usuario)
        return self.settings()

    def guardar_certificado(self, *, usuario: str, data: bytes, password: str | None) -> Certificado:
        certificado = validar_certificado(data, password)  # 422 si no abre o venció
        nuevo = replace(self.valores_actuales(), cert_pfx=data, cert_password=password, origen="base_de_datos")
        self.repo.guardar(nuevo, usuario)
        return certificado

    def borrar_certificado(self, *, usuario: str) -> None:
        nuevo = replace(self.valores_actuales(), cert_pfx=None, cert_password=None, origen="base_de_datos")
        construir_settings(nuevo)  # en producción no se permite quedarse sin certificado
        self.repo.guardar(nuevo, usuario)
