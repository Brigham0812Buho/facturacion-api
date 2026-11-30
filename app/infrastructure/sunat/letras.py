"""Monto en letras para la leyenda 1000 del comprobante ("DIECIOCHO CON 20/100 SOLES")."""
from decimal import ROUND_HALF_UP, Decimal

_UNIDADES = (
    "CERO", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE",
    "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE", "QUINCE", "DIECISEIS", "DIECISIETE",
    "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIUNO", "VEINTIDOS", "VEINTITRES",
    "VEINTICUATRO", "VEINTICINCO", "VEINTISEIS", "VEINTISIETE", "VEINTIOCHO", "VEINTINUEVE",
)
_DECENAS = ("", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA")
_CENTENAS = (
    "", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS",
    "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS",
)
_MONEDAS = {"PEN": "SOLES", "USD": "DOLARES AMERICANOS", "EUR": "EUROS"}


def _apocope(texto: str) -> str:
    # "VEINTIUNO MIL" -> "VEINTIUN MIL", "UNO MILLONES" no ocurre (se trata aparte)
    if texto.endswith("VEINTIUNO"):
        return texto[:-9] + "VEINTIUN"
    if texto.endswith("UNO"):
        return texto[:-3] + "UN"
    return texto


def _menor_a_mil(n: int) -> str:
    if n == 0:
        return ""
    if n == 100:
        return "CIEN"
    centenas, resto = divmod(n, 100)
    partes = []
    if centenas:
        partes.append(_CENTENAS[centenas])
    if resto:
        if resto < 30:
            partes.append(_UNIDADES[resto])
        else:
            decena, unidad = divmod(resto, 10)
            partes.append(_DECENAS[decena] + (f" Y {_UNIDADES[unidad]}" if unidad else ""))
    return " ".join(partes)


def entero_a_letras(n: int) -> str:
    if n < 0:
        raise ValueError("Solo montos positivos")
    if n == 0:
        return "CERO"
    if n >= 1_000_000_000_000:
        raise ValueError("Monto demasiado grande")
    partes = []
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    if millones:
        partes.append("UN MILLON" if millones == 1 else f"{_apocope(entero_a_letras(millones))} MILLONES")
    if miles:
        partes.append("MIL" if miles == 1 else f"{_apocope(_menor_a_mil(miles))} MIL")
    if unidades:
        partes.append(_menor_a_mil(unidades))
    return " ".join(partes)


def monto_en_letras(monto: Decimal, moneda: str = "PEN") -> str:
    monto = Decimal(monto).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    entero = int(monto)
    centimos = int((monto - entero) * 100)
    return f"{entero_a_letras(entero)} CON {centimos:02d}/100 {_MONEDAS.get(moneda, moneda)}"
