"""Tasas determinísticas y rieles (alineados con la operación de Belo en LATAM).

Todas las cuentas se hacen con Decimal y se redondean al centavo para que la demo y los tests
cuadren exactamente. La tasa es "cuántas unidades de moneda local equivalen a 1 USD₮".
"""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def q(x: Decimal) -> Decimal:
    """Redondeo contable al centavo (half-up)."""
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


TASAS = {"USD": Decimal("1.00"), "COP": Decimal("4150.00"), "BRL": Decimal("5.80")}

# Rieles de ENTRADA (aportes a una vaca o sobre).
RIELES_ENTRADA = {
    "BELOTAG": {
        "moneda": "USD",
        "puente": "USDT",
        "spread": Decimal("0.000"),
        "nombre": "$belotag",
        "detalle": "USD₮ → USD₮ entre cuentas Belo. Instantáneo y sin comisión.",
    },
    "BRE_B": {
        "moneda": "COP",
        "puente": "COLT",
        "spread": Decimal("0.008"),
        "nombre": "Llave Bre-B",
        "detalle": "COP → COLt (1:1, sin costo) → USD₮ con 0,8 % de spread cambiario.",
    },
    "PIX": {
        "moneda": "BRL",
        "puente": "BRAT",
        "spread": Decimal("0.008"),
        "nombre": "Pix",
        "detalle": "BRL → BRAt (1:1) → USD₮ con 0,8 % de spread cambiario.",
    },
}

# Rieles de SALIDA (retiros parciales desde la bóveda).
RIELES_SALIDA = {
    "LLAVE_BRE_B": {
        "moneda": "COP",
        "comision": Decimal("0.000"),
        "nombre": "Llave Bre-B",
        "detalle": "USD₮ → COLt → COP a cualquier llave Bre-B. Sin comisión.",
    },
    "PIX": {
        "moneda": "BRL",
        "comision": Decimal("0.000"),
        "nombre": "Pix",
        "detalle": "USD₮ → BRAt → BRL a tu clave Pix. Sin comisión.",
    },
    "EFECTIVO_CORRESPONSAL": {
        "moneda": "COP",
        "comision": Decimal("0.010"),
        "nombre": "Efectivo en corresponsal",
        "detalle": "PIN de 6 dígitos para cobrar en ventanilla sin banco. Comisión 1 %.",
    },
    "A_MI_BELOTAG": {
        "moneda": "USD",
        "comision": Decimal("0.000"),
        "nombre": "Mi $belotag",
        "detalle": "Pasa tus USD₮ a tu cuenta Belo (se crea gratis si no la tienes).",
    },
}


def cotizar_aporte(riel: str, modo_monto: str, monto: Decimal) -> dict:
    """Calcula cuánto paga el aportante en su moneda y cuántos USD₮ netos entran al sobre.

    USD_EXACTO: `monto` son los USD₮ netos que deben llegar al sobre (la vaca recibe exacto).
    MONEDA_LOCAL: `monto` es lo que la persona paga en su moneda.
    """
    r = RIELES_ENTRADA[riel]
    tasa = TASAS[r["moneda"]]
    monto = Decimal(monto)
    if modo_monto == "USD_EXACTO":
        neto = q(monto)
        spread = q(neto * r["spread"])
        bruto = neto + spread
        local = q(bruto * tasa)
    elif modo_monto == "MONEDA_LOCAL":
        local = q(monto)
        bruto = q(local / tasa)
        spread = q(bruto * r["spread"])
        neto = bruto - spread
    else:
        raise ValueError("modo_monto inválido")
    return {
        "riel": riel,
        "moneda_origen": r["moneda"],
        "token_puente": r["puente"],
        "tasa_base": tasa,
        "monto_local_pagado": local,
        "usd_bruto": bruto,
        "spread_usd": spread,
        "monto_neto_usd": neto,
    }


def cotizar_retiro(riel_salida: str, monto_usd: Decimal) -> dict:
    """Retiro desde la bóveda: descuenta `monto_usd` y entrega moneda local menos comisión."""
    r = RIELES_SALIDA[riel_salida]
    monto_usd = q(monto_usd)
    comision = q(monto_usd * r["comision"])
    neto = monto_usd - comision
    tasa = TASAS[r["moneda"]]
    return {
        "riel_salida": riel_salida,
        "moneda_destino": r["moneda"],
        "tasa_aplicada": tasa,
        "monto_usd_descontado": monto_usd,
        "comision_usd": comision,
        "monto_local_entregado": q(neto * tasa),
    }


def todas() -> dict:
    return {
        "base": "USD₮",
        "simuladas": True,
        "deterministicas": True,
        "tasas": {m: float(t) for m, t in TASAS.items()},
        "entrada": {
            k: {**{kk: vv for kk, vv in v.items() if kk != "spread"}, "spread": float(v["spread"])}
            for k, v in RIELES_ENTRADA.items()
        },
        "salida": {
            k: {**{kk: vv for kk, vv in v.items() if kk != "comision"}, "comision": float(v["comision"])}
            for k, v in RIELES_SALIDA.items()
        },
    }
