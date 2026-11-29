"""Tasas, rieles y cotizaciones.

Fuente viva: API pública de Belo (https://api.belo.app/public/price), con bid / ask por par. Reglas:
- Caché de servidor de 90 s (la API devuelve 429 si se le insiste) y respaldo a la última tasa conocida o, si nunca
  hubo, a tasas fijas de demostración. La fuente de cada tasa se muestra en la interfaz.
- El costo real de cambiar moneda ya viene en el bid / ask: quien compra USD₮ paga el ask y quien los vende recibe el bid.
  La comisión de cambio que se muestra es la diferencia entre ese precio y el punto medio.
- Las monedas sin par en Belo (euro) y el modo de pruebas (TASAS_MODO=fijas) usan una comisión fija de 0,8 %.
- Una cotización se congela 15 minutos (token de cotización) para que el precio que ves es el que pagas.
"""
import os
import secrets
import threading
import time
from decimal import ROUND_HALF_UP, Decimal

import httpx

CENT = Decimal("0.01")
MODO = os.getenv("TASAS_MODO", "vivas").strip().lower()  # "vivas" | "fijas"
URL_PRECIOS = "https://api.belo.app/public/price"
TTL_CACHE_SEG = 90
REINTENTO_SEG = 20
VIGENCIA_COTIZACION_SEG = 15 * 60
COMISION_FIJA = Decimal("0.008")


def q(x: Decimal) -> Decimal:
    """Redondeo contable al centavo (half-up)."""
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


# código: (nombre, país ISO (bandera), par en la API de Belo, tasa fija de demo por 1 USD₮, token puente)
MONEDAS: dict[str, tuple] = {
    "USD": ("Dólares", "US", None, Decimal("1"), "USDT"),
    "COP": ("Pesos colombianos", "CO", "USDT/COLt", Decimal("4150"), "COLT"),
    "BRL": ("Reales", "BR", "USDT/BRAt", Decimal("5.80"), "BRAT"),
    "EUR": ("Euros", "EU", None, Decimal("0.92"), "EURT"),
    "ARS": ("Pesos argentinos", "AR", "USDT/ARGt", Decimal("1750"), "ARGT"),
    "MXN": ("Pesos mexicanos", "MX", "USDT/MEXt", Decimal("18.5"), "MEXT"),
    "CLP": ("Pesos chilenos", "CL", "USDT/CHLt", Decimal("940"), "CHLT"),
    "PEN": ("Soles", "PE", "USDT/PERt", Decimal("3.72"), "PERT"),
    "BOB": ("Bolivianos", "BO", "USDT/BOLt", Decimal("6.96"), "BOLT"),
}
PRINCIPALES = ["USD", "COP", "BRL", "EUR", "ARS"]  # en este orden; el resto va en «Más monedas»

# Rieles de ENTRADA (aportes). Los marcados como genéricos son medios simulados.
RIELES_ENTRADA: dict[str, dict] = {
    "BELOTAG": {"moneda": "USD", "nombre": "$belotag", "marca": "BELO", "generico": False,
                "detalle": "USD₮ entre cuentas Belo. Instantáneo y sin comisión."},
    "BRE_B": {"moneda": "COP", "nombre": "Llave Bre-B", "marca": "BRE-B", "generico": False,
              "detalle": "COP a COLt (1:1) y de ahí a USD₮."},
    "PIX": {"moneda": "BRL", "nombre": "Pix", "marca": "PIX", "generico": False,
            "detalle": "BRL a BRAt (1:1) y de ahí a USD₮."},
    "TRANSF_ARS": {"moneda": "ARS", "nombre": "Transferencia en pesos argentinos", "marca": "TRANSF", "generico": True,
                   "detalle": "Medio genérico simulado. ARS a ARGt y de ahí a USD₮."},
    "SEPA_EUR": {"moneda": "EUR", "nombre": "Transferencia en euros", "marca": "SEPA", "generico": True,
                 "detalle": "Medio genérico simulado. Sin par de mercado: tasa de demostración."},
    "SPEI_MXN": {"moneda": "MXN", "nombre": "Transferencia en pesos mexicanos", "marca": "SPEI", "generico": True,
                 "detalle": "Medio genérico simulado. MXN a MEXt y de ahí a USD₮."},
    "TRANSF_CLP": {"moneda": "CLP", "nombre": "Transferencia en pesos chilenos", "marca": "TRANSF", "generico": True,
                   "detalle": "Medio genérico simulado. CLP a CHLt y de ahí a USD₮."},
    "TRANSF_PEN": {"moneda": "PEN", "nombre": "Transferencia en soles", "marca": "TRANSF", "generico": True,
                   "detalle": "Medio genérico simulado. PEN a PERt y de ahí a USD₮."},
    "TRANSF_BOB": {"moneda": "BOB", "nombre": "Transferencia en bolivianos", "marca": "TRANSF", "generico": True,
                   "detalle": "Medio genérico simulado. BOB a BOLt y de ahí a USD₮."},
}
RIEL_DE_MONEDA = {v["moneda"]: k for k, v in RIELES_ENTRADA.items()}

# Rieles de SALIDA (retiros desde la bóveda).
RIELES_SALIDA: dict[str, dict] = {
    "LLAVE_BRE_B": {"moneda": "COP", "comision": Decimal("0.000"), "nombre": "Llave Bre-B", "marca": "BRE-B",
                    "detalle": "A tu llave Bre-B. Sin comisión."},
    "PIX": {"moneda": "BRL", "comision": Decimal("0.000"), "nombre": "Pix", "marca": "PIX",
            "detalle": "A tu clave Pix. Sin comisión."},
    "EFECTIVO_CORRESPONSAL": {"moneda": "COP", "comision": Decimal("0.010"), "nombre": "Efectivo en corresponsal", "marca": "EFECTIVO",
                              "detalle": "Un PIN para cobrar en ventanilla. Comisión de 1 %."},
    "A_MI_BELOTAG": {"moneda": "USD", "comision": Decimal("0.000"), "nombre": "Mi $belotag", "marca": "BELO",
                     "detalle": "A tu cuenta Belo. Sin comisión."},
}

# ───────────────────────── tasas ─────────────────────────

_lock = threading.Lock()
_cache: dict = {"ts": 0.0, "datos": None, "fuente": ""}


def _tasa(mid: Decimal, bid: Decimal, ask: Decimal, fuente: str, costo: str, ts: float) -> dict:
    return {"mid": mid, "bid": bid, "ask": ask, "fuente": fuente, "costo": costo, "ts": ts}


def _fijas(fuente: str) -> dict[str, dict]:
    ts = time.time()
    return {m: _tasa(v[3], v[3], v[3], fuente, "fraccion", ts) for m, v in MONEDAS.items()}


def _cargar_vivas() -> dict[str, dict]:
    r = httpx.get(URL_PRECIOS, timeout=4.0)
    r.raise_for_status()
    pares = {p["pairCode"]: p for p in r.json()}
    ts = time.time()
    out: dict[str, dict] = {}
    for moneda, (_n, _p, par, fijo, _t) in MONEDAS.items():
        p = pares.get(par) if par else None
        if p:
            bid, ask = Decimal(str(p["bid"])), Decimal(str(p["ask"]))
            out[moneda] = _tasa((bid + ask) / 2, bid, ask, "Belo", "bidask", ts)
        else:
            out[moneda] = _tasa(fijo, fijo, fijo, "simulada" if moneda != "USD" else "Belo", "fraccion", ts)
    return out


def tasas() -> dict[str, dict]:
    if MODO == "fijas":
        return _fijas("fijas")
    with _lock:
        ahora = time.time()
        if _cache["datos"] and ahora - _cache["ts"] < TTL_CACHE_SEG:
            return _cache["datos"]
        try:
            datos = _cargar_vivas()
            _cache.update(ts=ahora, datos=datos, fuente="Belo")
        except Exception:  # noqa: BLE001 — 429, sin red, JSON inesperado: seguimos con lo último conocido
            if _cache["datos"]:
                _cache["ts"] = ahora - TTL_CACHE_SEG + REINTENTO_SEG
            else:
                _cache.update(ts=ahora - TTL_CACHE_SEG + REINTENTO_SEG, datos=_fijas("respaldo"), fuente="respaldo")
        return _cache["datos"]


def tasa_de(moneda: str, override: dict | None = None) -> dict:
    return override or tasas()[moneda]


def mid(moneda: str) -> Decimal:
    return tasa_de(moneda)["mid"]


# ───────────────────────── cotizaciones ─────────────────────────


def cotizar_aporte(riel: str, modo_monto: str, monto: Decimal, tasa: dict | None = None) -> dict:
    """Cuánto paga el aportante en su moneda y cuántos USD₮ netos entran al sobre.

    USD_EXACTO: `monto` son los USD₮ netos que deben llegar. MONEDA_LOCAL: `monto` es lo que la persona paga.
    """
    r = RIELES_ENTRADA[riel]
    moneda = r["moneda"]
    t = tasa_de(moneda, tasa)
    monto = Decimal(monto)
    if moneda == "USD":
        neto = q(monto)
        spread, local, bruto = Decimal("0.00"), neto, neto
    elif t["costo"] == "fraccion":
        if modo_monto == "USD_EXACTO":
            neto = q(monto)
            spread = q(neto * COMISION_FIJA)
            bruto = neto + spread
            local = q(bruto * t["mid"])
        elif modo_monto == "MONEDA_LOCAL":
            local = q(monto)
            bruto = q(local / t["mid"])
            spread = q(bruto * COMISION_FIJA)
            neto = bruto - spread
        else:
            raise ValueError("modo_monto inválido")
    else:  # bid / ask de Belo: pagas el ask, y la comisión es lo que ese precio se aleja del punto medio
        if modo_monto == "USD_EXACTO":
            neto = q(monto)
            local = q(neto * t["ask"])
        elif modo_monto == "MONEDA_LOCAL":
            local = q(monto)
            neto = q(local / t["ask"])
        else:
            raise ValueError("modo_monto inválido")
        spread = max(Decimal("0.00"), q(local / t["mid"] - neto))
        bruto = neto + spread
    return {
        "riel": riel,
        "moneda_origen": moneda,
        "token_puente": MONEDAS[moneda][4],
        "tasa_base": t["mid"],
        "tasa_aplicada": t["ask"] if t["costo"] == "bidask" else t["mid"],
        "fuente": t["fuente"],
        "monto_local_pagado": local,
        "usd_bruto": bruto,
        "spread_usd": spread,
        "monto_neto_usd": neto,
    }


def cotizar_retiro(riel_salida: str, monto_usd: Decimal, tasa: dict | None = None) -> dict:
    """Retiro desde la bóveda: descuenta `monto_usd` y entrega moneda local (a precio bid) menos comisión."""
    r = RIELES_SALIDA[riel_salida]
    moneda = r["moneda"]
    t = tasa_de(moneda, tasa)
    monto_usd = q(monto_usd)
    comision = q(monto_usd * r["comision"])
    neto = monto_usd - comision
    precio = t["bid"] if t["costo"] == "bidask" else t["mid"]
    return {
        "riel_salida": riel_salida,
        "moneda_destino": moneda,
        "tasa_aplicada": precio,
        "tasa_base": t["mid"],
        "fuente": t["fuente"],
        "monto_usd_descontado": monto_usd,
        "comision_usd": comision,
        "monto_local_entregado": q(neto * precio),
    }


# Cotizaciones congeladas: token -> {datos, expira}. Un solo proceso (uvicorn --workers 1).
_cotizaciones: dict[str, dict] = {}


def congelar(tipo: str, clave: str, moneda: str) -> tuple[str, int]:
    ahora = time.time()
    for k in [k for k, v in _cotizaciones.items() if v["expira"] < ahora]:
        _cotizaciones.pop(k, None)
    token = secrets.token_urlsafe(10)
    _cotizaciones[token] = {"tipo": tipo, "clave": clave, "tasa": dict(tasa_de(moneda)), "expira": ahora + VIGENCIA_COTIZACION_SEG}
    return token, VIGENCIA_COTIZACION_SEG


def leer_congelada(token: str | None, tipo: str, clave: str) -> dict | None:
    """La tasa congelada si el token sirve para esta operación; None si no hay token. Vencida: ValueError."""
    if not token:
        return None
    c = _cotizaciones.get(token)
    if c is None or c["tipo"] != tipo or c["clave"] != clave:
        return None
    if c["expira"] < time.time():
        raise ValueError("La cotización venció. Pide una nueva para ver el precio de ahora.")
    return c["tasa"]


def todas() -> dict:
    t = tasas()
    orden = PRINCIPALES + [m for m in MONEDAS if m not in PRINCIPALES]
    return {
        "base": "USD₮",
        "actualizado": max(v["ts"] for v in t.values()),
        "modo": MODO,
        "principales": PRINCIPALES,
        "monedas": [
            {
                "codigo": m,
                "nombre": MONEDAS[m][0],
                "pais": MONEDAS[m][1],
                "token": MONEDAS[m][4],
                "mid": float(t[m]["mid"]),
                "bid": float(t[m]["bid"]),
                "ask": float(t[m]["ask"]),
                "fuente": t[m]["fuente"],
                "riel": RIEL_DE_MONEDA.get(m),
            }
            for m in orden
        ],
        "entrada": {k: {**v, "comision": None} for k, v in RIELES_ENTRADA.items()},
        "salida": {k: {**v, "comision": float(v["comision"])} for k, v in RIELES_SALIDA.items()},
    }
