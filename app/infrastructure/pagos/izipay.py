"""Pasarela de pagos Izipay y su simulador local (modo prueba).

Con credenciales configuradas (`IZIPAY_SHOP_ID` + `IZIPAY_API_KEY`) se usa el
formulario hospedado de Izipay; sin credenciales se usa el terminal simulado,
que acepta tarjetas de prueba y devuelve respuestas con la misma forma que la
pasarela real.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import date
from decimal import Decimal
from uuid import uuid4

import httpx

from app import config
from app.domain.entities.pago import EstadoPago, Pago, ResultadoCobro
from app.domain.exceptions import PasarelaError, TarjetaInvalidaError

_MARCAS = (
    ("4111", "VISA"),
    ("4000", "VISA"),
    ("5555", "MASTERCARD"),
    ("5105", "MASTERCARD"),
    ("3782", "AMEX"),
    ("3714", "AMEX"),
)
_RECHAZOS = {
    "4000000000000002": ("51", "Fondos insuficientes"),
    "4000000000000069": ("54", "Tarjeta vencida"),
    "4000000000000127": ("14", "Tarjeta inválida"),
    "4000000000000119": ("91", "Emisor no disponible"),
}


def _solo_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _luhn(numero: str) -> bool:
    total = 0
    invertido = numero[::-1]
    for i, digito in enumerate(invertido):
        n = int(digito)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _marca(numero: str) -> str:
    for prefijo, marca in _MARCAS:
        if numero.startswith(prefijo):
            return marca
    return "OTRA"


def _vencimiento_valido(valor: str) -> bool:
    match = re.fullmatch(r"\s*(0[1-9]|1[0-2])\s*/\s*(\d{2}|\d{4})\s*", valor or "")
    if not match:
        return False
    mes = int(match.group(1))
    anio = int(match.group(2))
    if anio < 100:
        anio += 2000
    hoy = date.today()
    return (anio, mes) >= (hoy.year, hoy.month)


class SimuladorIzipay:
    proveedor = "IZIPAY"
    modo = "sandbox"
    simulado = True

    def crear_sesion(self, pago: Pago, *, cliente_email: str | None = None,
                     cliente_nombre: str | None = None) -> dict:
        return {
            "simulado": True,
            "form_token": None,
            "mensaje": "Terminal de prueba: usa 4111 1111 1111 1111 (aprobada) o 4000 0000 0000 0002 (rechazada)",
        }

    def cobrar_tarjeta(self, pago: Pago, *, numero: str, vencimiento: str, cvv: str,
                       titular: str, cuotas: int) -> ResultadoCobro:
        numero = _solo_digitos(numero)
        if not 13 <= len(numero) <= 19 or not _luhn(numero):
            raise TarjetaInvalidaError("El número de tarjeta no es válido")
        if not _vencimiento_valido(vencimiento):
            raise TarjetaInvalidaError("La fecha de vencimiento no es válida (MM/AA)")
        if not re.fullmatch(r"\d{3,4}", cvv or ""):
            raise TarjetaInvalidaError("El CVV debe tener 3 o 4 dígitos")
        if not (titular or "").strip():
            raise TarjetaInvalidaError("El nombre del titular es obligatorio")
        if pago.monto is None or Decimal(pago.monto) <= 0:
            raise TarjetaInvalidaError("El monto del pago no es válido")

        marca = _marca(numero)
        ultimos4 = numero[-4:]
        if numero in _RECHAZOS:
            codigo, mensaje = _RECHAZOS[numero]
            return ResultadoCobro(
                estado=EstadoPago.RECHAZADO,
                external_id=f"SIM-{uuid4().hex[:16].upper()}",
                marca=marca,
                ultimos4=ultimos4,
                cuotas=cuotas,
                error_codigo=codigo,
                error_mensaje=mensaje,
                payload=json.dumps({"simulado": True, "tarjeta": f"****{ultimos4}", "estado": "RECHAZADO"}),
            )

        return ResultadoCobro(
            estado=EstadoPago.APROBADO,
            external_id=f"SIM-{uuid4().hex[:16].upper()}",
            autorizacion=f"{int(uuid4().int % 1_000_000):06d}",
            marca=marca,
            ultimos4=ultimos4,
            cuotas=cuotas,
            payload=json.dumps({"simulado": True, "tarjeta": f"****{ultimos4}", "estado": "APROBADO"}),
        )


class IzipayPasarela:
    proveedor = "IZIPAY"
    simulado = False

    def __init__(self) -> None:
        self.modo = config.IZIPAY_MODO
        self.base = config.IZIPAY_URL
        self.shop_id = config.IZIPAY_SHOP_ID or ""
        self.api_key = config.IZIPAY_API_KEY or ""

    def crear_sesion(self, pago: Pago, *, cliente_email: str | None = None,
                     cliente_nombre: str | None = None) -> dict:
        cuerpo = {
            "amount": int((Decimal(pago.monto) * 100).to_integral_value()),
            "currency": pago.moneda,
            "orderId": pago.referencia,
            "customer": {"email": cliente_email or "cliente@example.com", "reference": cliente_nombre or ""},
        }
        try:
            respuesta = httpx.post(
                f"{self.base}/api-payment/V4/Charge/CreatePayment",
                json=cuerpo,
                auth=(self.shop_id, self.api_key),
                timeout=config.IZIPAY_TIMEOUT,
            )
            datos = respuesta.json()
        except (httpx.HTTPError, ValueError) as e:
            raise PasarelaError(f"No se pudo crear la sesión de pago en Izipay: {e}") from e

        if respuesta.status_code >= 400 or datos.get("status") != "SUCCESS":
            mensaje = (datos.get("answer") or {}).get("errorMessage") or respuesta.text[:200]
            raise PasarelaError(f"Izipay rechazó la creación del pago: {mensaje}")

        token = (datos.get("answer") or {}).get("formToken")
        if not token:
            raise PasarelaError("Izipay no devolvió formToken")
        return {
            "simulado": False,
            "form_token": token,
            "public_key": config.IZIPAY_PUBLIC_KEY,
            "js_url": "https://static.micuentaweb.pe/static/js/krypton-client/V4.0/stable/kr-payment-form.min.js",
        }

    def cobrar_tarjeta(self, pago: Pago, *, numero: str, vencimiento: str, cvv: str,
                       titular: str, cuotas: int) -> ResultadoCobro:
        raise PasarelaError(
            "Con credenciales Izipay el cobro se completa en el formulario seguro de Izipay; "
            "no envíes datos de tarjeta a esta API"
        )


def get_pasarela() -> SimuladorIzipay | IzipayPasarela:
    return SimuladorIzipay() if config.IZIPAY_SIMULADO else IzipayPasarela()


def _hmac(secreto: str, mensaje: str, *, base64: bool = False) -> str:
    firma = hmac.new(secreto.encode(), mensaje.encode(), hashlib.sha256).digest()
    if base64:
        import base64 as b64
        return b64.b64encode(firma).decode()
    return firma.hex()


def verificar_firma(datos: dict, *, hash_key: str | None = None) -> bool:
    """Valida `kr-hash` (formulario nuevo) o `signature` (checkout PuntoWeb).

    Sin clave HMAC no se acepta ninguna confirmación, ni en sandbox: la
    confirmación no pide token y la firma es lo único que la autentica. El
    simulador no pasa por aquí (cobra en /pagos/{id}/tarjeta, con token), y el
    sandbox real de Izipay entrega su propia clave HMAC de prueba.
    """
    secreto = hash_key or config.IZIPAY_HASH_KEY
    if not secreto:
        return False
    if datos.get("kr-answer") and datos.get("kr-hash"):
        esperado = _hmac(secreto, datos["kr-answer"])
        recibido = str(datos["kr-hash"]).lower()
        return hmac.compare_digest(esperado, recibido) or hmac.compare_digest(
            _hmac(secreto, datos["kr-answer"], base64=True), recibido
        )
    if datos.get("payloadHttp") and datos.get("signature"):
        esperado = _hmac(secreto, datos["payloadHttp"], base64=True)
        return hmac.compare_digest(esperado, str(datos["signature"]))
    return False


def _contenido_firmado(datos: dict) -> dict:
    """La parte de la confirmación que cubre la firma, ya decodificada ({} si no hay)."""
    crudo = datos.get("kr-answer") or datos.get("payloadHttp")
    if not crudo:
        return {}
    try:
        contenido = json.loads(crudo) if isinstance(crudo, str) else crudo
    except ValueError:
        return {}
    return contenido if isinstance(contenido, dict) else {}


def _orden_puntoweb(contenido: dict) -> dict:
    ordenes = (contenido.get("response") or {}).get("order") or [{}]
    return ordenes[0] if isinstance(ordenes, list) and ordenes and isinstance(ordenes[0], dict) else {}


def referencia_firmada(datos: dict) -> str | None:
    """Referencia del pago (orderId) tomada solo del contenido firmado.

    Nunca de un campo suelto ni de la URL: esos no los cubre la firma y
    permitirían aplicar una respuesta firmada de un pago a otro.
    """
    contenido = _contenido_firmado(datos)
    if datos.get("kr-answer"):
        referencia = (contenido.get("orderDetails") or {}).get("orderId")
    else:
        referencia = _orden_puntoweb(contenido).get("orderNumber")
    return str(referencia) if referencia else None


def importe_firmado(datos: dict) -> tuple[Decimal | None, str | None]:
    """(monto, moneda) que Izipay dice haber cobrado; None si la respuesta no los trae."""
    contenido = _contenido_firmado(datos)
    if datos.get("kr-answer"):
        detalle = contenido.get("orderDetails") or {}
        centimos = detalle.get("orderTotalAmount")
        monto = (Decimal(int(centimos)) / 100) if centimos is not None else None
        return monto, detalle.get("orderCurrency")
    orden = _orden_puntoweb(contenido)
    monto = orden.get("amount")
    return (Decimal(str(monto)) if monto is not None else None), orden.get("currency")


def resultado_desde_confirmacion(datos: dict) -> ResultadoCobro:
    """Normaliza la respuesta del formulario Izipay (nuevo o PuntoWeb)."""
    if datos.get("kr-answer"):
        answer = json.loads(datos["kr-answer"])
        transacciones = answer.get("transactions") or []
        primera = transacciones[0] if transacciones else {}
        detalles = (primera.get("transactionDetails") or {}).get("cardDetails") or {}
        aprobado = answer.get("orderStatus") == "PAID" and primera.get("status") in ("CAPTURED", "AUTHORISED")
        pan = detalles.get("pan") or ""
        return ResultadoCobro(
            estado=EstadoPago.APROBADO if aprobado else EstadoPago.RECHAZADO,
            external_id=primera.get("uuid") or answer.get("orderDetails", {}).get("orderId"),
            autorizacion=detalles.get("authorizationNumber"),
            marca=detalles.get("brand"),
            ultimos4=pan[-4:] if pan else None,
            cuotas=int(primera.get("installmentNumber") or 1),
            error_codigo=None if aprobado else str(primera.get("status") or "DENIED"),
            error_mensaje=None if aprobado else (primera.get("detailedStatus") or "Pago rechazado"),
            payload=datos["kr-answer"][:4000],
        )

    payload_http = datos.get("payloadHttp")
    if payload_http:
        contenido = json.loads(payload_http) if isinstance(payload_http, str) else payload_http
        orden = ((contenido.get("response") or {}).get("order") or [{}])[0]
        tarjeta = (contenido.get("response") or {}).get("card") or {}
        codigo = str(datos.get("code") or contenido.get("code") or "")
        return ResultadoCobro(
            estado=EstadoPago.APROBADO if codigo == "00" else EstadoPago.RECHAZADO,
            external_id=str(datos.get("transactionId") or ""),
            autorizacion=orden.get("codeAuth"),
            marca=tarjeta.get("brand"),
            ultimos4=(tarjeta.get("pan") or "")[-4:] or None,
            cuotas=int(str(orden.get("installment") or "1").lstrip("0") or 1),
            error_codigo=None if codigo == "00" else codigo,
            error_mensaje=None if codigo == "00" else (datos.get("message") or "Pago rechazado"),
            payload=payload_http[:4000] if isinstance(payload_http, str) else json.dumps(payload_http)[:4000],
        )

    raise PasarelaError("La confirmación no tiene el formato esperado de Izipay")
