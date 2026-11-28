"""Tasas de cambio SIMULADAS contra USDT, con una pequeña oscilación para que se vean "en vivo".

La tasa es "cuántas unidades de moneda local equivalen a 1 USDT".
"""
import math
import time
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal

MONEDAS = {
    # código: (nombre, país, tasa base por 1 USDT, métodos de pago simulados)
    "COP": ("Peso colombiano", "Colombia", 3900, ["Bre-B", "Nequi", "PSE"]),
    "BRL": ("Real brasileño", "Brasil", 5.40, ["Pix"]),
    "ARS": ("Peso argentino", "Argentina", 1450, ["QR interoperable", "Transferencia 3.0"]),
    "MXN": ("Peso mexicano", "México", 18.50, ["SPEI", "CoDi"]),
    "CLP": ("Peso chileno", "Chile", 940, ["Transferencia", "Mach"]),
    "PEN": ("Sol peruano", "Perú", 3.72, ["Yape", "Plin"]),
    "BOB": ("Boliviano", "Bolivia", 6.96, ["QR Simple"]),
    "PYG": ("Guaraní", "Paraguay", 7350, ["Transferencia SIPAP"]),
    "USD": ("Dólar estadounidense", "EE. UU.", 1.0, ["Tarjeta", "Zelle"]),
    "EUR": ("Euro", "España", 0.92, ["Bizum", "SEPA Instant"]),
}

OSCILACION = 0.004  # ±0.4 %


def tasa(moneda: str, t: float | None = None) -> Decimal:
    """Tasa actual de `moneda` (unidades por 1 USDT)."""
    nombre, pais, base, _ = MONEDAS[moneda]
    if moneda == "USD":
        return Decimal("1")
    t = time.time() if t is None else t
    fase = (sum(map(ord, moneda)) % 17) / 17 * 2 * math.pi
    factor = 1 + OSCILACION * math.sin(t / 30 + fase)
    return Decimal(str(round(base * factor, 6)))


def a_usd(monto_local: Decimal, tasa_actual: Decimal) -> Decimal:
    return (monto_local / tasa_actual).quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def todas() -> dict:
    t = time.time()
    return {
        "base": "USDT",
        "simuladas": True,
        "actualizado_en": datetime.now(timezone.utc).isoformat(),
        "monedas": {
            codigo: {
                "nombre": nombre,
                "pais": pais,
                "por_usdt": float(tasa(codigo, t)),
                "metodos": metodos,
            }
            for codigo, (nombre, pais, _, metodos) in MONEDAS.items()
        },
    }
