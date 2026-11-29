"""Salas de demo: presencia por sala y selector de sala libre en el dominio raíz.

En el VPS corren N salas (copias completas, cada una con su base): https://salaN.<dominio>. Caddy manda el dominio raíz a
la sala 1, y aquí vive el selector:

    GET /entrar   → pregunta a cada sala si está ocupada, reserva una libre, la reinicia al día 1 y redirige a
                    https://salaN.<dominio>/demo. Una cookie recuerda la sala de cada visitante para que vuelva a la suya.

"Ocupada" = la página del simulador (visible) mandó un latido en los últimos SALA_OCUPADA_SEG segundos (web/sala.js).
Sin SALAS_TOTAL (en local) o desde una salaN, /entrar solo lleva a /demo: nada cambia.
Todo vive en memoria: un solo proceso por sala (uvicorn --workers 1).
"""
import asyncio
import os
import re
import secrets
import threading
import time

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

SALAS_TOTAL = int(os.getenv("SALAS_TOTAL", "0"))
PUERTO_BASE = int(os.getenv("SALAS_PUERTO_BASE", "8000"))  # la sala N escucha en PUERTO_BASE + N
OCUPADA_SEG = int(os.getenv("SALA_OCUPADA_SEG", "120"))
RESERVA_SEG = int(os.getenv("SALA_RESERVA_SEG", "120"))

COOKIE_VISITANTE = "enbelope_v"
COOKIE_SALA = "enbelope_sala"
RE_VISITANTE = r"^[A-Za-z0-9_-]{8,40}$"
_RE_VISITANTE = re.compile(RE_VISITANTE)
_RE_HOST_SALA = re.compile(r"^sala\d+\.", re.IGNORECASE)

router = APIRouter()

# ───────────────────────── presencia (cada sala) ─────────────────────────

_presencia: dict[str, float] = {}  # visitante -> último latido (monotonic)
_ultimo_latido: float | None = None
_lock_presencia = threading.Lock()


def _activos(ahora: float) -> set[str]:
    return {v for v, t in _presencia.items() if ahora - t <= OCUPADA_SEG}


class LatidoIn(BaseModel):
    visitante: str = Field(pattern=RE_VISITANTE)


@router.post("/demo/presencia", include_in_schema=False)
def latido(body: LatidoIn):
    """La página del simulador avisa que sigue abierta y visible."""
    global _ultimo_latido
    ahora = time.monotonic()
    with _lock_presencia:
        _presencia[body.visitante] = ahora
        _ultimo_latido = ahora
        for v in [v for v, t in _presencia.items() if ahora - t > OCUPADA_SEG * 5]:
            del _presencia[v]
        otros = _activos(ahora) - {body.visitante}
    return {"compartida": bool(otros)}


@router.get("/demo/ocupacion", include_in_schema=False)
def ocupacion(visitante: str = ""):
    ahora = time.monotonic()
    with _lock_presencia:
        activos = _activos(ahora)
        inactiva = None if _ultimo_latido is None else int(ahora - _ultimo_latido)
    return {"ocupada": bool(activos - {visitante}), "mia": visitante in activos, "inactiva_seg": inactiva}


# ───────────────────────── selector (dominio raíz → sala 1) ─────────────────────────

_lock_selector = asyncio.Lock()
_reservas: dict[int, tuple[str, float]] = {}  # sala -> (visitante, vence)
_asignada: dict[int, str] = {}  # sala -> último visitante al que se le entregó


def _host(request: Request) -> str:
    return request.headers.get("host", "")


def es_selector(request: Request) -> bool:
    """True en el dominio raíz del VPS (no en salaN.<dominio> ni en local sin SALAS_TOTAL)."""
    return SALAS_TOTAL > 1 and not _RE_HOST_SALA.match(_host(request))


async def _estado_sala(cliente: httpx.AsyncClient, n: int, visitante: str) -> dict | None:
    try:
        r = await cliente.get(f"http://127.0.0.1:{PUERTO_BASE + n}/demo/ocupacion", params={"visitante": visitante}, timeout=2.0)
        r.raise_for_status()
        return r.json()
    except Exception:  # noqa: BLE001 — sala caída o reiniciando: no se ofrece
        return None


async def _reiniciar_sala(cliente: httpx.AsyncClient, n: int) -> None:
    try:
        await cliente.post(f"http://127.0.0.1:{PUERTO_BASE + n}/demo/reset", timeout=15.0)
    except Exception:  # noqa: BLE001 — si falla, la persona entra igual a la sala tal como está
        pass


def _inactividad(e: dict) -> float:
    return float("inf") if e.get("inactiva_seg") is None else float(e["inactiva_seg"])


@router.get("/entrar", include_in_schema=False)
async def entrar(request: Request, forzar: bool = False):
    if not es_selector(request):
        return RedirectResponse("/demo", status_code=303)

    visitante = request.cookies.get(COOKIE_VISITANTE, "")
    if not _RE_VISITANTE.match(visitante):
        visitante = secrets.token_urlsafe(12)
    try:
        preferida = int(request.cookies.get(COOKIE_SALA, "0"))
    except ValueError:
        preferida = 0

    async with _lock_selector:  # dos clics simultáneos nunca reciben la misma sala libre
        async with httpx.AsyncClient() as cliente:
            estados = await asyncio.gather(*(_estado_sala(cliente, n, visitante) for n in range(1, SALAS_TOTAL + 1)))
            est = {n: e for n, e in zip(range(1, SALAS_TOTAL + 1), estados) if e is not None}

            ahora = time.monotonic()
            for n in [n for n, (_, vence) in _reservas.items() if vence < ahora]:
                del _reservas[n]

            def reservada_por_otro(n: int) -> bool:
                r = _reservas.get(n)
                return r is not None and r[0] != visitante

            libres = [n for n, e in est.items() if not e["ocupada"] and not reservada_por_otro(n)]

            elegida, reiniciar = None, False
            # 1) Vuelve a su sala si sigue siendo suya (nadie más la tomó).
            if preferida in est and _asignada.get(preferida) == visitante and (est[preferida]["mia"] or preferida in libres):
                elegida = preferida
            # 2) La sala libre que lleva más tiempo sin uso, reiniciada al día 1.
            elif libres:
                elegida = max(libres, key=lambda n: _inactividad(est[n]))
                reiniciar = True
            # 3) Todas ocupadas y la persona pidió entrar igual: la menos activa, sin reiniciar.
            elif forzar and est:
                elegida = max(est, key=lambda n: _inactividad(est[n]))
            else:
                return _pagina_llenas(est)

            _reservas[elegida] = (visitante, ahora + RESERVA_SEG)
            _asignada[elegida] = visitante
            if reiniciar:
                await _reiniciar_sala(cliente, elegida)

    destino = f"{request.url.scheme}://sala{elegida}.{_host(request)}/demo?v={visitante}"
    resp = RedirectResponse(destino, status_code=303)
    seguro = request.url.scheme == "https"
    for clave, valor in ((COOKIE_VISITANTE, visitante), (COOKIE_SALA, str(elegida))):
        resp.set_cookie(clave, valor, max_age=7 * 86400, httponly=True, samesite="lax", secure=seguro)
    return resp


def _pagina_llenas(est: dict[int, dict]) -> HTMLResponse:
    filas = "".join(
        f"<li><span>Sala {n}</span><b>{'en uso' if e['ocupada'] else 'reservada'}</b></li>" for n, e in sorted(est.items())
    )
    cuerpo = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="10">
<title>Salas ocupadas · enbelope</title><link rel="icon" href="/static/enbelope.webp">
<style>
:root{{--bg:#f6f7f9;--card:#fff;--txt:#14161a;--sub:#5d6470;--acc:#1f9d55;--borde:#e3e6ea}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1113;--card:#181b1f;--txt:#eef0f2;--sub:#9aa3ad;--borde:#2a2f35}}}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--txt);
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:16px;box-sizing:border-box}}
main{{background:var(--card);border:1px solid var(--borde);border-radius:18px;padding:28px;max-width:420px;width:100%}}
h1{{font-size:1.3rem;margin:0 0 8px}} p{{color:var(--sub);margin:0 0 16px;line-height:1.45}}
ul{{list-style:none;padding:0;margin:0 0 20px}} li{{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--borde)}}
li b{{color:var(--sub);font-weight:600}} .fila{{display:flex;gap:10px;flex-wrap:wrap}}
a{{flex:1;text-align:center;padding:12px;border-radius:12px;text-decoration:none;font-weight:600}}
.pri{{background:var(--acc);color:#fff}} .sec{{border:1px solid var(--borde);color:var(--txt)}}
</style></head><body><main>
<h1>Todas las salas están en uso</h1>
<p>Cada persona usa su propia copia de la demo para no pisarse. Esta página revisa cada 10 segundos y te deja entrar
apenas se libere una.</p>
<ul>{filas or "<li><span>Sin salas disponibles</span></li>"}</ul>
<div class="fila"><a class="pri" href="/entrar">Reintentar</a><a class="sec" href="/entrar?forzar=1">Entrar igual</a></div>
</main></body></html>"""
    return HTMLResponse(cuerpo, status_code=200, headers={"Cache-Control": "no-store"})
