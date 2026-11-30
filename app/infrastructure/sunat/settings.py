"""
Configuración de facturación electrónica SUNAT.

Origen de los valores:
1. La configuración guardada en BD (dbo.SunatConfig), que el administrador
   edita desde la app (PUT /sunat/configuracion). La clave SOL y el
   certificado se guardan cifrados.
2. Si todavía no hay nada guardado, las variables SUNAT_* del `.env`.

Modos:
- simulacion (por defecto): genera y firma el XML pero NO se conecta a
  SUNAT. Sirve para desarrollar o hacer demos sin credenciales.
- beta: envía al entorno de pruebas de SUNAT. Si faltan datos, usa el
  usuario MODDATOS/moddatos y un certificado autofirmado.
- produccion: envía a SUNAT de verdad. Exige RUC, datos del emisor,
  usuario y clave SOL y un certificado digital (.pfx/.p12) válido. Nunca
  simula en silencio: si falta algo, se rechaza la configuración.
"""
import os
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

from app.domain.exceptions import CertificadoInvalidoError, ConfiguracionSunatInvalidaError
from .certificado import Certificado, cargar_pfx, generar_autofirmado

load_dotenv()

MODOS = ("simulacion", "beta", "produccion")

ENDPOINTS = {
    "beta": "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService",
    "produccion": "https://e-factura.sunat.gob.pe/ol-ti-itcpfegem/billService",
}

RUC_PRUEBA = "20000000001"
RAZON_SOCIAL_PRUEBA = "EMPRESA DE PRUEBAS S.A.C."


@dataclass(frozen=True)
class ValoresSunat:
    """Valores tal como se configuraron (sin validar ni completar)."""

    modo: str = "simulacion"
    ruc: str | None = None
    razon_social: str | None = None
    nombre_comercial: str | None = None
    direccion: str | None = None
    ubigeo: str | None = None
    cod_establecimiento: str | None = None
    usuario_sol: str | None = None
    clave_sol: str | None = None
    cert_pfx: bytes | None = None
    cert_password: str | None = None
    origen: str = "env"  # env | base_de_datos
    actualizado_en: datetime | None = None
    actualizado_por: str | None = None


@dataclass(frozen=True)
class Emisor:
    ruc: str
    razon_social: str
    nombre_comercial: str
    direccion: str
    ubigeo: str
    cod_establecimiento: str = "0000"  # código de local anexo; 0000 = domicilio fiscal


@dataclass(frozen=True)
class SunatSettings:
    modo: str
    emisor: Emisor
    usuario_sol: str | None
    clave_sol: str | None
    certificado: Certificado
    endpoint: str | None
    origen: str
    timeout: float = 30.0
    advertencias: tuple[str, ...] = field(default_factory=tuple)
    actualizado_en: datetime | None = None
    actualizado_por: str | None = None

    @property
    def envia_a_sunat(self) -> bool:
        return self.modo != "simulacion"


def _limpio(valor: str | None) -> str | None:
    return valor.strip() if valor and valor.strip() else None


def valores_desde_env() -> ValoresSunat:
    env = lambda n: _limpio(os.getenv(n))  # noqa: E731
    cert_pfx = None
    cert_path = env("SUNAT_CERT_PATH")
    if cert_path:
        path = Path(cert_path)
        if not path.is_file():
            raise ConfiguracionSunatInvalidaError(f"SUNAT_CERT_PATH no existe o no es un archivo: {path}")
        cert_pfx = path.read_bytes()
    return ValoresSunat(
        modo=(env("SUNAT_MODO") or "simulacion").lower(),
        ruc=env("SUNAT_RUC"),
        razon_social=env("SUNAT_RAZON_SOCIAL"),
        nombre_comercial=env("SUNAT_NOMBRE_COMERCIAL"),
        direccion=env("SUNAT_DIRECCION"),
        ubigeo=env("SUNAT_UBIGEO"),
        cod_establecimiento=env("SUNAT_COD_ESTABLECIMIENTO"),
        usuario_sol=env("SUNAT_USUARIO_SOL"),
        clave_sol=env("SUNAT_CLAVE_SOL"),
        cert_pfx=cert_pfx,
        cert_password=os.getenv("SUNAT_CERT_PASSWORD"),
        origen="env",
    )


@lru_cache(maxsize=8)
def _autofirmado(ruc: str, razon_social: str) -> Certificado:
    return generar_autofirmado(ruc, razon_social)


@lru_cache(maxsize=8)
def _pfx(data: bytes, password: str | None) -> Certificado:
    return cargar_pfx(data, password)


def validar_certificado(data: bytes, password: str | None) -> Certificado:
    try:
        return _pfx(data, password)
    except ValueError as e:
        raise CertificadoInvalidoError(str(e)) from e


def construir_settings(v: ValoresSunat) -> SunatSettings:
    """Valida y completa la configuración. Lanza ConfiguracionSunatInvalidaError."""
    modo = (v.modo or "simulacion").lower()
    if modo not in MODOS:
        raise ConfiguracionSunatInvalidaError(f"Modo inválido: {modo!r}. Usa uno de: {', '.join(MODOS)}")

    advertencias: list[str] = []
    ruc, razon_social = _limpio(v.ruc), _limpio(v.razon_social)
    usuario, clave = _limpio(v.usuario_sol), _limpio(v.clave_sol)

    if modo == "produccion":
        requeridos = {
            "ruc": ruc,
            "razon_social": razon_social,
            "direccion": _limpio(v.direccion),
            "ubigeo": _limpio(v.ubigeo),
            "usuario_sol": usuario,
            "clave_sol": clave,
            "certificado": v.cert_pfx,
        }
        faltantes = [k for k, val in requeridos.items() if not val]
        if faltantes:
            raise ConfiguracionSunatInvalidaError(
                f"Para el modo producción faltan: {', '.join(faltantes)}"
            )
        if usuario and usuario.upper() == "MODDATOS":
            raise ConfiguracionSunatInvalidaError("El usuario MODDATOS solo sirve para beta, no para producción")

    if ruc is None:
        ruc = RUC_PRUEBA
        advertencias.append(f"RUC no configurado: se usa el RUC de prueba {RUC_PRUEBA}.")
    if not (len(ruc) == 11 and ruc.isdigit()):
        raise ConfiguracionSunatInvalidaError(f"El RUC debe tener 11 dígitos, recibido: {ruc!r}")

    ubigeo = _limpio(v.ubigeo) or "150101"
    if not (len(ubigeo) == 6 and ubigeo.isdigit()):
        raise ConfiguracionSunatInvalidaError(f"El ubigeo debe tener 6 dígitos, recibido: {ubigeo!r}")

    if modo == "beta":
        if not usuario:
            usuario, clave = "MODDATOS", "moddatos"
            advertencias.append("Usuario SOL no configurado: beta usa MODDATOS/moddatos.")
        elif not clave:
            raise ConfiguracionSunatInvalidaError("Hay usuario SOL pero falta la clave SOL")

    razon_social = razon_social or RAZON_SOCIAL_PRUEBA
    if v.cert_pfx:
        certificado = validar_certificado(v.cert_pfx, v.cert_password)
    else:
        certificado = _autofirmado(ruc, razon_social)
        advertencias.append("Sin certificado digital: se firma con uno autofirmado (no válido en producción).")

    if modo == "simulacion":
        advertencias.append("Modo simulación: los comprobantes NO se envían a SUNAT.")

    try:
        timeout = float(os.getenv("SUNAT_TIMEOUT") or 30)
    except ValueError:
        raise ConfiguracionSunatInvalidaError("SUNAT_TIMEOUT debe ser un número de segundos")

    return SunatSettings(
        modo=modo,
        emisor=Emisor(
            ruc=ruc,
            razon_social=razon_social,
            nombre_comercial=_limpio(v.nombre_comercial) or razon_social,
            direccion=_limpio(v.direccion) or "-",
            ubigeo=ubigeo,
            cod_establecimiento=_limpio(v.cod_establecimiento) or "0000",
        ),
        usuario_sol=usuario,
        clave_sol=clave,
        certificado=certificado,
        endpoint=_limpio(os.getenv("SUNAT_URL")) or ENDPOINTS.get(modo),
        origen=v.origen,
        timeout=timeout,
        advertencias=tuple(advertencias),
        actualizado_en=v.actualizado_en,
        actualizado_por=v.actualizado_por,
    )


def validar_env_al_arrancar() -> None:
    """Falla rápido si el .env pide producción con datos incompletos."""
    try:
        construir_settings(valores_desde_env())
    except (ConfiguracionSunatInvalidaError, CertificadoInvalidoError) as e:
        raise RuntimeError(f"Configuración SUNAT del .env inválida: {e}") from e


__all__ = [
    "ENDPOINTS", "MODOS", "Emisor", "SunatSettings", "ValoresSunat",
    "construir_settings", "valores_desde_env", "validar_certificado",
    "validar_env_al_arrancar",
]
