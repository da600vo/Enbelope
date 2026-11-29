"""«Pregúntale a Belo» y el verificador de mensajes sospechosos.

Principio: las reglas deciden y los números salen siempre de los datos del sobre. La IA (si hay ANTHROPIC_API_KEY)
solo redacta la explicación en español simple; nunca mueve plata ni inventa montos. Sin clave, todo funciona con
respuestas armadas a partir de los datos, y la respuesta lo dice (`usa_ia: false`).
"""
import os
import re
import unicodedata
from decimal import Decimal
from urllib.parse import urlparse

import httpx

from .limites import permitir_ia


def _norm(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")


def usd(x) -> str:
    return f"${Decimal(str(x)):,.2f} USD₮"


def local(x, moneda: str) -> str:
    x = Decimal(str(x))
    if moneda == "USD":
        return usd(x)
    entero = int(x)
    miles = f"{entero:,}".replace(",", ".")
    return f"R$ {miles}" if moneda == "BRL" else f"${miles} {moneda}"


# ───────────────────────── IA opcional ─────────────────────────

SISTEMA = (
    "Eres el asistente de Belo para personas que nunca han usado dólares digitales. Responde en español colombiano simple, "
    "en máximo 3 frases cortas, sin jerga. Usa SOLO los datos que te doy: no inventes montos, fechas ni comisiones. "
    "Nunca digas que puedes mover plata ni pedir códigos. No des consejos de inversión."
)


def _llm(user: str) -> str | None:
    clave = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not clave or not permitir_ia():  # sin clave o presupuesto agotado: respuesta armada sin IA
        return None
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": clave, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": os.getenv("ASISTENTE_MODELO", "claude-haiku-5-5"), "max_tokens": 300, "system": SISTEMA, "messages": [{"role": "user", "content": user}]},
            timeout=12.0,
        )
        r.raise_for_status()
        return r.json()["content"][0]["text"].strip() or None
    except Exception:  # noqa: BLE001 — sin red, clave inválida o límite: se usa la respuesta armada
        return None


# ───────────────────────── explicación del pago ─────────────────────────


def explicar_aporte(cot: dict, destino: str, riel_nombre: str) -> str:
    """«Vas a pagar 48.000 COP. Llegan como 12 dólares digitales a Ana. Esto quiere decir…»"""
    if cot["moneda_origen"] == "USD":
        return (
            f"Vas a pagar {usd(cot['monto_neto_usd'])} desde tu cuenta Belo. Llegan igual, como dólares digitales, a {destino}. "
            "Entre cuentas Belo no hay comisión."
        )
    return (
        f"Vas a pagar {local(cot['monto_local_pagado'], cot['moneda_origen'])} por {riel_nombre}. "
        f"Llegan como {usd(cot['monto_neto_usd'])} a {destino}. "
        f"Los dólares digitales (USD₮) son dólares que viven dentro de Belo: no se mueven con el peso, así que mantienen su valor. "
        f"El cambio de moneda cuesta {usd(cot['spread_usd'])} y ya está incluido en lo que pagas."
    )


# ───────────────────────── preguntas del destinatario ─────────────────────────

SUGERIDAS = ["¿Qué son los dólares digitales?", "¿Cuánto me llega en pesos?", "¿Cómo saco la plata?", "¿Es seguro?", "¿Me cobran algo?"]


def responder(ctx: dict, pregunta: str) -> dict:
    """`ctx`: quien_envia, moneda, total_usd, boveda_usd, programado_usd, cuotas, opciones (nombres), proxima_cuota (texto), cancelable."""
    q = _norm(pregunta)
    mon = ctx.get("moneda", "COP")
    tasa = Decimal(str(ctx.get("tasa", 1)))
    boveda = Decimal(str(ctx.get("boveda_usd", 0)))
    total = Decimal(str(ctx.get("total_usd", 0)))
    quien = ctx.get("quien_envia", "quien te lo envió")

    if re.search(r"que (es|son)|dolar(es)? digital|usdt|stable|que significa", q):
        base = (
            "Los dólares digitales (USD₮) son dólares que se guardan dentro de tu sobre en Belo. "
            "Valen lo mismo que un dólar y no suben ni bajan con el peso, por eso protegen tu plata cuando el peso pierde valor. "
            "Puedes sacarlos a pesos cuando los necesites."
        )
    elif re.search(r"cuanto|monto|llega|en pesos|equivale|vale", q):
        base = (
            f"En tu sobre tienes {usd(boveda)}, que son más o menos {local(boveda * tasa, mon)} hoy. "
            f"{quien} te envió en total {usd(total)}."
        )
        if Decimal(str(ctx.get("programado_usd", 0))) > 0:
            base += f" Faltan {usd(ctx['programado_usd'])} por liberarse; {ctx.get('proxima_cuota', 'llegan cada semana')}."
    elif re.search(r"saco|sacar|retir|cobrar|efectivo|recibir|recoger", q):
        base = f"Puedes sacar lo que necesites cuando quieras y dejar el resto guardado en dólares. Opciones para ti: {', '.join(ctx.get('opciones', [])) or 'efectivo en un corresponsal'}."
    elif re.search(r"cobr|comision|costo|gratis|cuesta|pagar", q):
        base = "Tener el sobre y recibir las cuotas no cuesta nada. Al sacar a efectivo en un corresponsal se descuenta 1 %. Con una cuenta Belo, sacar a tu llave Bre-B no tiene comisión."
    elif re.search(r"seguro|estafa|confiar|real|robar|fraude|verdad|falso", q):
        base = (
            "El sobre solo se abre con el código que llega al celular que indicó quien te lo envió y con tu cédula. "
            "Aunque alguien tenga el link, no puede entrar. "
            "Belo nunca te pide códigos por llamada ni por mensaje: si alguien te los pide, es una estafa."
        )
    elif re.search(r"cuota|semana|cuando|proxima|siguiente|programad", q):
        base = f"{ctx.get('proxima_cuota', 'Las cuotas se liberan cada semana')}. Cada cuota que se libera ya es tuya y no se pierde, aunque no la retires."
    elif re.search(r"cancel|devuelv|vence|perder|pierdo|quitar|quitan", q):
        base = (
            "Lo que ya se liberó es tuyo y no vence. "
            + ("Quien te lo envió solo puede cancelar las cuotas que todavía no se han liberado." if ctx.get("cancelable", True) else "Este sobre es garantizado: nadie puede quitarte nada.")
        )
    elif re.search(r"quien|envio|mando|remitente", q):
        base = f"Te lo envió {quien}. Revisa que el código de seguridad de la pantalla sea igual al que esa persona te dijo."
    else:
        return {"respuesta": "Puedo explicarte qué son los dólares digitales, cuánto tienes, cómo sacar la plata o si es seguro. ¿Cuál quieres saber?", "sugeridas": SUGERIDAS, "usa_ia": False}

    texto_ia = _llm(f"Datos: {ctx}. Pregunta de la persona: «{pregunta}». Respuesta base verificada: {base}\nReescríbela de forma más cálida y simple, sin cambiar ningún dato.")
    return {"respuesta": texto_ia or base, "sugeridas": SUGERIDAS, "usa_ia": bool(texto_ia)}


# ───────────────────────── verificador de mensajes ─────────────────────────

_PATRONES = [
    (r"\b(urgente|ya mismo|ahora mismo|rapido|de inmediato|hoy mismo|ultima oportunidad|no le cuentes)\b", 2, "Te apura para que no pienses"),
    (r"(codigo|clave|pin|token|contrasena|otp)", 0, ""),  # se evalúa junto con el verbo
    (r"(premio|ganaste|herencia|reembolso|desbloque|liberar|comision para|paga para|deposito para)", 3, "Te pide pagar para poder recibir algo"),
    (r"(cambie de numero|nuevo numero|este es mi nuevo|se me (dano|daño|perdio|rompio) (el )?celular|mama,? soy yo|papa,? soy yo)", 3, "Dice que cambió de número, el cuento más usado para suplantar a un familiar"),
    (r"(mandame|enviame|transfier|prestame|consigname|girame|necesito que (me )?(mandes|envies|transfieras)).{0,50}(plata|dinero|dolares|pesos|\$|mil|lucas)", 3, "Te pide plata con prisa"),
    (r"(accidente|hospital|secuestr|detenid|policia|emergencia|urgencia medica|me robaron)", 2, "Usa una emergencia para asustarte"),
]
_DOMINIOS_OK = {"localhost", "127.0.0.1", "belo.app", "www.belo.app", "help.belo.app"}


def verificar_mensaje(texto: str) -> dict:
    t = _norm(texto)
    puntos, razones = 0, []
    for patron, peso, razon in _PATRONES:
        if peso and re.search(patron, t):
            puntos += peso
            razones.append(razon)
    if re.search(r"(codigo|clave|pin|token|contrasena|otp)", t) and re.search(r"(dame|damelo|enviame|mandame|pasame|dime|comparte|reenvia|necesito)", t):
        puntos += 4
        razones.append("Te pide un código o una clave: Belo nunca lo hace por mensaje")
    for url in re.findall(r"https?://[^\s]+|www\.[^\s]+", texto or ""):
        host = urlparse(url if url.startswith("http") else "http://" + url).hostname or ""
        if host not in _DOMINIOS_OK and not host.endswith(".belo.app"):
            puntos += 3
            razones.append(f"El link no es de Belo ({host})")
            break
    nivel = "alto" if puntos >= 6 else "medio" if puntos >= 3 else "bajo"
    consejo = {
        "alto": "No hagas nada de lo que te piden. Llama al número de siempre de esa persona y pídele la palabra de tu familia. Si no la sabe, es una estafa.",
        "medio": "Ten cuidado. Antes de responder, llama a la persona al número que ya tenías guardado y confirma.",
        "bajo": "No vimos señales claras de estafa, pero nunca compartas códigos ni claves con nadie.",
    }[nivel]
    ia = _llm(f"Mensaje recibido: «{texto}». Señales detectadas: {razones or 'ninguna'}. Nivel: {nivel}. Explica en 2 frases por qué debería o no desconfiar.") if nivel != "bajo" else None
    return {"nivel": nivel, "puntos": puntos, "razones": razones, "consejo": ia or consejo, "usa_ia": bool(ia)}
