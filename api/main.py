"""Belo sin Fronteras — API (FastAPI) + páginas estáticas en el mismo origen.

Producto:
    GET  /tasas, /cotizar/aporte, /cotizar/retiro   tasas de Belo (bid/ask), cotización congelada 15 min
    POST /auth/otp, /auth/verificar                 login de cuentas Belo ($belotag) con OTP al celular registrado
    GET  /me, /me/sobres, /me/pagos                 sesión, sobres y pagos anteriores (para dividir cuenta)
    GET  /destinatarios/consultar                   confirmación del destinatario antes de enviar
    POST /sobres                                    sobre (solo o entre varios) o fondo común (solicitar / dividir cuenta)
    GET  /sobres/{token}                            ver por link; el link de cobro NO muestra montos hasta confirmar identidad
    POST /sobres/{token}/aportes                    aporte multimoneda
    POST /sobres/{token}/cerrar | /cancelar         cerrar el fondo antes de la meta / cancelar y devolver a quien aportó
    POST /sobres/{token}/otp | /verificar           paso 1 del cobro: código al celular fijado (+ palabra familiar si hay riesgo)
    GET|POST /sobres/{token}/identidad              paso 2 del cobro: confirmar quién eres (15 min de sesión)
    POST /sobres/{token}/retirar | /abrir-cuenta-belo  retiros parciales; $belotag abre la cuenta con un toque
    POST /asistente/preguntar | /estafa             explicaciones en lenguaje simple y verificador de mensajes
Orquestación del simulador (DEMO_MODE): /demo/estado, /demo/avanzar-tiempo, /demo/compartir, /demo/chat, /demo/leer, /demo/reset, /demo/red.
"""
import asyncio
import logging
import socket
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from . import asistente, limites, rates, salas
from .auth import (
    Contexto,
    _contexto,
    contexto_opcional,
    crear_sesion,
    emitir_otp,
    enmascarar_telefono,
    normalizar_documento,
    normalizar_telefono,
    requiere_belo_app,
    requiere_sesion,
    validar_otp,
)
from .config import CORS_ORIGINS, DEMO_MODE, PUERTO, VENCIMIENTO_INTERVALO_SEG, WEB_DIR
from .db import SessionLocal, engine, get_db
from .logica import (
    CERO,
    ErrorNegocio,
    ahora,
    avanzar_reloj,
    bloquear_sobre,
    bloquear_usuario,
    cancelar_sobre,
    completar_vaca,
    compartir,
    configurar_recordatorios,
    confirmar_identidad,
    convertir_a_belo,
    crear_sobre,
    cuadre_sobre,
    desglose_tramos,
    enviar_mensaje,
    hay_riesgo,
    info_destinatario,
    info_reloj,
    opciones_retiro,
    palabra_correcta,
    participantes_de,
    procesar_reloj_sobre,
    registrar_aporte,
    requiere_procesar_reloj,
    retirar_de_boveda,
    tramos_de,
    vencer_y_habilitar_pendientes,
)
from .models import (
    Aporte,
    Canal,
    Destino,
    Estado,
    EstadoSistema,
    EstadoTramo,
    MensajeDemo,
    ModoFondeo,
    Movimiento,
    Otp,
    ParticipanteSobre,
    RetiroBoveda,
    Sobre,
    Usuario,
)
from .rates import q
from .seed import ACTORES, asegurar_esquema_actualizado, reset_demo, tokens_demo

log = logging.getLogger("sobre_belo")


# ───────────────────────── arranque ─────────────────────────


async def _loop_vencimientos():
    """Libera cuotas, avisa y devuelve lo vencido aunque nadie mire la página."""
    while True:
        await asyncio.sleep(VENCIMIENTO_INTERVALO_SEG)
        try:
            with SessionLocal() as db:
                vencer_y_habilitar_pendientes(db)
                db.commit()
        except Exception:  # noqa: BLE001 — el loop no debe morir
            log.exception("Error procesando el reloj")


@asynccontextmanager
async def lifespan(app: FastAPI):
    asegurar_esquema_actualizado(engine, DEMO_MODE)
    tarea = asyncio.create_task(_loop_vencimientos())
    yield
    tarea.cancel()


app = FastAPI(title="Belo sin Fronteras API", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
app.include_router(salas.router)  # /entrar (selector de salas) y presencia por sala


@app.exception_handler(ErrorNegocio)
async def _error_negocio(request: Request, exc: ErrorNegocio):
    return JSONResponse(status_code=exc.codigo, content={"detail": exc.mensaje, **exc.extra})


# ───────────────────────── serialización ─────────────────────────


def f(x) -> float:
    return float(q(x if x is not None else CERO))


def iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def _portador(ctx: Contexto | None, sobre: Sobre, nivel: int) -> bool:
    return bool(
        ctx and ctx.alcance == "PORTADOR_BOVEDA" and ctx.sobre_id_acotado == sobre.id
        and ctx.usuario.telefono == sobre.destinatario_telefono and ctx.nivel >= nivel
    )


def es_receptor(ctx: Contexto | None, sobre: Sobre) -> bool:
    """Receptor confirmado: pasó el código SMS y confirmó su identidad."""
    return _portador(ctx, sobre, 2)


def tramo_json(tr, t) -> dict:
    return {
        "id": tr.id, "indice_semana": tr.indice_semana, "monto_usd": f(tr.monto_usd), "estado": tr.estado,
        "habilitado_en": iso(tr.habilitado_en), "segundos_para_habilitar": max(0, int((tr.habilitado_en - t).total_seconds())),
        "procesado_en": iso(tr.procesado_en),
    }


def aporte_json(a: Aporte) -> dict:
    return {
        "id": a.id, "nombre_pagador": a.nombre_pagador, "riel": a.riel, "identificador_origen": a.identificador_origen,
        "moneda_origen": a.moneda_origen, "token_puente": a.token_puente, "monto_local_pagado": f(a.monto_local_pagado),
        "tasa_base": float(a.tasa_base), "spread_usd": f(a.spread_usd), "monto_neto_usd": f(a.monto_neto_usd),
        "reembolsado_usd": f(a.reembolsado_usd), "referencia": a.referencia, "convirtio_a_belotag": a.convirtio_a_belotag,
        "creado_en": iso(a.creado_en), "es_host": False,
    }


def retiro_json(r: RetiroBoveda, con_pin: bool) -> dict:
    return {
        "id": r.id, "riel_salida": r.riel_salida,
        "destino_detalle": r.destino_detalle if con_pin or not r.pin_efectivo else "PIN de efectivo (oculto)",
        "monto_usd_descontado": f(r.monto_usd_descontado), "comision_usd": f(r.comision_usd), "moneda_destino": r.moneda_destino,
        "tasa_aplicada": float(r.tasa_aplicada), "monto_local_entregado": f(r.monto_local_entregado),
        "pin_efectivo": r.pin_efectivo if con_pin else None, "creado_en": iso(r.creado_en),
    }


def usuario_json(u: Usuario) -> dict:
    return {
        "id": u.id, "slug_demo": u.slug_demo, "nombre": u.nombre, "nombres": u.nombres, "apellidos": u.apellidos,
        "telefono": u.telefono, "tipo_documento": u.tipo_documento, "documento": u.documento, "correo": u.correo,
        "perfil_verificado": u.perfil_verificado, "tiene_cuenta_belo": u.tiene_cuenta_belo, "belotag": u.belotag,
        "pais_iso": u.pais_iso, "moneda_local": u.moneda_local, "riel_preferido": u.riel_preferido,
        "identificador_riel": u.identificador_riel, "saldo_usd": f(u.saldo_usd), "saldo_local": f(u.saldo_local),
        "saldo_efectivo_cop": f(u.saldo_efectivo_cop),
    }


def sobre_json(db: Session, sobre: Sobre, vista: str, ctx: Contexto | None = None, t=None) -> dict:
    t = t or ahora(db)
    host = db.get(Usuario, sobre.creador_id)
    es_creador = bool(ctx and ctx.alcance == "BELO_APP" and ctx.usuario.id == sobre.creador_id) or (vista == "creador" and ctx is None)  # sin ctx: el simulador pinta la vista del creador
    receptor = es_receptor(ctx, sobre)
    pendiente = _portador(ctx, sobre, 1) and not receptor
    riesgo = bool(sobre.token_reclamo and hay_riesgo(db, sobre, t))
    base = {
        "id": sobre.id, "vista": vista, "estado": sobre.estado, "es_receptor": receptor, "es_creador": es_creador, "ahora_iso": t.isoformat(),
        "creador": {"nombre": host.nombre, "belotag": host.belotag, "slug_demo": host.slug_demo},
    }
    # El link de cobro no muestra montos, título ni mensaje hasta que la persona confirme su identidad.
    if vista == "reclamo" and not receptor and not es_creador:
        base.update(
            protegido=True, necesita_identidad=pendiente, requiere_palabra=riesgo,
            codigo_seguridad=None if riesgo else sobre.codigo_seguridad,
            destinatario_telefono_mask=enmascarar_telefono(sobre.destinatario_telefono) if sobre.destinatario_telefono else None,
            requiere_documento=bool(sobre.destinatario_documento),
            sesion_segundos=max(0, int((ctx.sesion.expira_en - t).total_seconds())) if pendiente and ctx.sesion else 0,
            abierto=sobre.reclamado_en is not None,
        )
        return base

    tramos = tramos_de(db, sobre.id)
    d = desglose_tramos(tramos)
    meta = sobre.meta_usd or CERO
    parts = participantes_de(db, sobre.id)
    slugs = {u.telefono: u.slug_demo for u in db.execute(select(Usuario).where(Usuario.telefono.in_([p.telefono for p in parts] or [""]))).scalars()}
    puede_cancelar = es_creador and (
        sobre.estado == Estado.FONDEANDO
        or (sobre.estado == Estado.ACTIVO and (sobre.reclamado_en is None or (sobre.cancelable and d["programado"] > 0)))
    )
    base.update(
        protegido=False,
        modo_fondeo=sobre.modo_fondeo, destino_fondos=sobre.destino_fondos, modo_entrega=sobre.modo_entrega,
        titulo=sobre.titulo, mensaje=sobre.mensaje, codigo_seguridad=sobre.codigo_seguridad,
        cancelable=sobre.cancelable, reparto=sobre.reparto, tipo_reunion=sobre.tipo_reunion, origen_gasto=sobre.origen_gasto,
        monto_gasto_usd=f(sobre.monto_gasto_usd) if sobre.monto_gasto_usd is not None else None,
        meta_usd=f(meta), total_recaudado_usd=f(sobre.total_recaudado_usd), faltante_usd=f(max(CERO, meta - sobre.total_recaudado_usd)),
        porcentaje_reunido=float(q(sobre.total_recaudado_usd / meta * 100)) if meta else 0.0,
        acepta_aportes=sobre.acepta_aportes, vence_fondeo_en=iso(sobre.vence_fondeo_en),
        segundos_para_vencer_fondeo=max(0, int((sobre.vence_fondeo_en - t).total_seconds())), activado_en=iso(sobre.activado_en),
        num_semanas=sobre.num_semanas, dias_gracia_reclamo=sobre.dias_gracia_reclamo, destinatario_nombre=sobre.destinatario_nombre,
        destinatario_telefono_mask=enmascarar_telefono(sobre.destinatario_telefono) if sobre.destinatario_telefono else None,
        requiere_documento=bool(sobre.destinatario_documento), abierto=sobre.reclamado_en is not None,
        reclamado_en=iso(sobre.reclamado_en), vence_reclamo_en=iso(sobre.vence_reclamo_en),
        recordatorio_host_activo=sobre.recordatorio_host_activo, recordatorio_receptor_activo=sobre.recordatorio_receptor_activo,
        boveda={
            "saldo_boveda_usd": f(sobre.saldo_boveda_usd), "programado_futuro_usd": f(d["programado"]),
            "total_retirado_usd": f(sobre.total_retirado_usd), "total_devuelto_host_usd": f(sobre.total_devuelto_host_usd),
            "total_liquidado_host_usd": f(sobre.total_liquidado_host_usd),
            "devuelto_a_creador_usd": f(db.execute(select(func.coalesce(func.sum(Aporte.reembolsado_usd), 0)).where(Aporte.sobre_id == sobre.id, Aporte.usuario_id == sobre.creador_id)).scalar()),
        },
        tramos=[tramo_json(tr, t) for tr in tramos],
        participantes=[
            {"nombre": p.nombre, "slug": slugs.get(p.telefono), "cuota_usd": f(p.cuota_usd) if p.cuota_usd is not None else None,
             "porcentaje": float(p.porcentaje) if p.porcentaje is not None else None, "aportado_usd": f(p.aportado_usd), "estado": p.estado}
            for p in parts
        ],
        puede_cancelar=puede_cancelar, cuadre=cuadre_sobre(sobre, tramos),
    )
    if receptor and ctx.sesion:
        base["sesion_segundos"] = max(0, int((ctx.sesion.expira_en - t).total_seconds()))
        base["opciones_retiro"] = opciones_retiro(ctx.usuario)
    if vista in ("creador", "aporte") or es_creador:
        aportes = db.execute(select(Aporte).where(Aporte.sobre_id == sobre.id).order_by(Aporte.id)).scalars().all()
        base["aportes"] = [aporte_json(a) | {"es_host": a.usuario_id == sobre.creador_id} for a in aportes]
        base["token_aporte"] = sobre.token_aporte
        if sobre.token_aporte:
            invitados = db.execute(
                select(func.count(func.distinct(MensajeDemo.destinatario_telefono))).where(MensajeDemo.url_accion == f"/a/{sobre.token_aporte}")
            ).scalar() or 0
            pagado_host = sum((a.monto_neto_usd for a in aportes if a.usuario_id == sobre.creador_id), CERO)
            faltan = max(CERO, meta - sobre.total_recaudado_usd)
            base["invitados"] = invitados
            base["aporte_host_usd"] = f(pagado_host)
            base["monto_sugerido_usd"] = f(min(faltan, (meta - pagado_host) / invitados)) if invitados else f(faltan)
    if vista in ("creador", "reclamo") or es_creador:
        base["token_reclamo"] = sobre.token_reclamo
    if receptor or es_creador:
        retiros = db.execute(select(RetiroBoveda).where(RetiroBoveda.sobre_id == sobre.id).order_by(RetiroBoveda.id)).scalars().all()
        base["retiros"] = [retiro_json(r, con_pin=receptor) for r in retiros]
    return base


def buscar_sobre(db: Session, token: str) -> tuple[Sobre, str]:
    sobre = db.execute(select(Sobre).where(or_(Sobre.token_reclamo == token, Sobre.token_aporte == token))).scalar_one_or_none()
    if sobre is None:
        raise HTTPException(404, "Este link no existe o fue mal copiado")
    return sobre, ("reclamo" if sobre.token_reclamo == token else "aporte")


def sobre_al_dia(db: Session, token: str) -> tuple[Sobre, str]:
    """Lectura sin lock; solo bloquea y procesa si el reloj movió algo (vencimiento, liberación, alerta)."""
    sobre, vista = buscar_sobre(db, token)
    t = ahora(db)
    if requiere_procesar_reloj(sobre, tramos_de(db, sobre.id), t):
        sobre = bloquear_sobre(db, sobre.id)
        procesar_reloj_sobre(db, sobre, t)
        db.commit()
    return sobre, vista


def sobre_bloqueado(db: Session, token: str) -> tuple[Sobre, str]:
    """Para escrituras: bloquea el sobre y aplica primero lo que el reloj haya disparado."""
    sobre, vista = buscar_sobre(db, token)
    sobre = bloquear_sobre(db, sobre.id)
    procesar_reloj_sobre(db, sobre, ahora(db))
    return sobre, vista


# ───────────────────────── tasas y cotizaciones ─────────────────────────


@app.get("/tasas")
def ver_tasas():
    return rates.todas()


def _num(c: dict) -> dict:
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in c.items()}


@app.get("/cotizar/aporte")
def cotizar_aporte(
    riel: str,
    monto: Decimal = Query(gt=0, le=Decimal("100000000")),
    modo_monto: Literal["USD_EXACTO", "MONEDA_LOCAL"] = "USD_EXACTO",
    destino: str = "la persona",
):
    if riel not in rates.RIELES_ENTRADA:
        raise HTTPException(422, "Ese medio de pago no existe")
    c = rates.cotizar_aporte(riel, modo_monto, monto)
    token, valida = rates.congelar("aporte", riel, c["moneda_origen"])
    return _num(c) | {
        "cotizacion": token, "valida_seg": valida,
        "explicacion": asistente.explicar_aporte(c, destino, rates.RIELES_ENTRADA[riel]["nombre"]),
    }


@app.get("/cotizar/retiro")
def cotizar_retiro(riel_salida: Literal["LLAVE_BRE_B", "PIX", "EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG"], monto_usd: Decimal = Query(gt=0, le=Decimal("10000"))):
    c = rates.cotizar_retiro(riel_salida, monto_usd)
    token, valida = rates.congelar("retiro", riel_salida, c["moneda_destino"])
    return _num(c) | {"cotizacion": token, "valida_seg": valida}


def _tasa_congelada(token: str | None, tipo: str, clave: str):
    try:
        return rates.leer_congelada(token, tipo, clave)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


# ───────────────────────── cuentas Belo ─────────────────────────


class LoginIn(BaseModel):
    belotag_o_telefono: str = Field(min_length=3, max_length=40)


class LoginVerificarIn(LoginIn):
    codigo: str = Field(min_length=6, max_length=6)


def _usuario_belo(db: Session, ident: str) -> Usuario:
    ident = ident.strip().lower()
    if ident.startswith("$"):
        u = db.execute(select(Usuario).where(Usuario.belotag == ident)).scalar_one_or_none()
    else:
        u = db.execute(select(Usuario).where(Usuario.telefono == normalizar_telefono(ident))).scalar_one_or_none()
    if u is None or not u.tiene_cuenta_belo:
        raise HTTPException(404, "No encontramos una cuenta Belo con ese $belotag o celular")
    return u


@app.post("/auth/otp")
def login_otp(body: LoginIn, db: Session = Depends(get_db)):
    """Login de una cuenta Belo existente: el código llega SOLO al celular registrado de esa cuenta."""
    u = _usuario_belo(db, body.belotag_o_telefono)
    codigo = emitir_otp(db, u.telefono, None, guardar_visible=DEMO_MODE)
    enviar_mensaje(db, u.telefono, "Belo", Canal.SMS_OTP, f"Belo: tu código para entrar es {codigo}. No lo compartas con nadie.", ahora(db),
                   codigo_otp=codigo if DEMO_MODE else None)
    db.commit()
    return {"enviado": True, "telefono_mask": enmascarar_telefono(u.telefono), "slug_destino": u.slug_demo}


@app.post("/auth/verificar")
def login_verificar(body: LoginVerificarIn, db: Session = Depends(get_db)):
    u = _usuario_belo(db, body.belotag_o_telefono)
    validar_otp(db, u.telefono, None, body.codigo)
    token = crear_sesion(db, u, "BELO_APP")
    db.commit()
    return {"token": token, "alcance": "BELO_APP", "usuario": usuario_json(u)}


@app.get("/me")
def yo(ctx: Contexto = Depends(requiere_sesion)):
    return {"alcance": ctx.alcance, "nivel": ctx.nivel, "sobre_id_acotado": ctx.sobre_id_acotado, "usuario": usuario_json(ctx.usuario)}


@app.get("/me/sobres")
def mis_sobres(ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    sobres = db.execute(select(Sobre).where(Sobre.creador_id == ctx.usuario.id).order_by(Sobre.id.desc())).scalars().all()
    return [sobre_json(db, s, "creador", ctx) for s in sobres]


@app.get("/me/pagos")
def mis_pagos(ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    """Pagos que hiciste antes: de aquí eliges cuál dividir con otras personas."""
    ms = db.execute(
        select(Movimiento).where(Movimiento.usuario_id == ctx.usuario.id, Movimiento.tipo == "pago").order_by(Movimiento.creado_en.desc())
    ).scalars().all()
    usados = {s for (s,) in db.execute(select(Sobre.origen_gasto).where(Sobre.creador_id == ctx.usuario.id, Sobre.origen_gasto.is_not(None)))}
    return [{"id": m.id, "descripcion": m.descripcion, "monto_usd": f(abs(m.monto)), "creado_en": iso(m.creado_en), "ya_dividido": m.descripcion in usados} for m in ms]


@app.get("/destinatarios/consultar")
def consultar_destinatario(telefono: str, ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    tel = normalizar_telefono(telefono)
    if not tel:
        raise HTTPException(422, "Escribe un número válido")
    return info_destinatario(db, ctx.usuario, tel)


# ───────────────────────── sobres y fondos ─────────────────────────


class ParticipanteIn(BaseModel):
    slug: Optional[str] = Field(default=None, max_length=32)
    telefono: Optional[str] = Field(default=None, max_length=32)
    nombre: Optional[str] = Field(default=None, max_length=80)
    cuota_usd: Optional[Decimal] = Field(default=None, ge=0, le=10000)


class CrearSobreIn(BaseModel):
    modo_fondeo: Literal["INDIVIDUAL", "VACA"]
    destino_fondos: Literal["COBRO_HOST", "BOVEDA_RECEPTOR"]
    modo_entrega: Literal["INMEDIATO", "SEMANAL"] = "INMEDIATO"
    titulo: str = Field(default="", max_length=80)
    mensaje: Optional[str] = Field(default=None, max_length=280)
    monto_inicial_usd: Decimal = Field(default=Decimal("0"), ge=0, le=10000)
    meta_usd: Optional[Decimal] = Field(default=None, gt=0, le=10000)
    num_semanas: int = Field(default=1, ge=1, le=12)
    dias_gracia_reclamo: Literal[7, 14, 30] = 14
    vence_fondeo_minutos: int = Field(default=60 * 24 * 3, ge=1, le=60 * 24 * 60)
    cancelable: bool = True
    reparto: Literal["EQUITATIVO", "PORCENTAJE", "MONTO", "ABIERTO"] = "EQUITATIVO"
    tipo_reunion: Optional[Literal["SOLICITAR", "DIVIDIR"]] = None
    origen_pago_id: Optional[int] = None
    participantes: list[ParticipanteIn] = Field(default_factory=list, max_length=12)
    destinatario_slug: Optional[str] = Field(default=None, max_length=32)
    destinatario_nombre: Optional[str] = Field(default=None, max_length=80)
    destinatario_telefono: Optional[str] = Field(default=None, max_length=32)
    destinatario_documento: Optional[str] = Field(default=None, max_length=32)
    recordatorio_host_activo: bool = True
    compartir_con_slugs: list[str] = Field(default_factory=list, max_length=12)


def _por_slug(db: Session, slug: str) -> Usuario:
    if not DEMO_MODE:
        raise HTTPException(403, "Los contactos demo solo existen en modo demo")
    u = db.execute(select(Usuario).where(Usuario.slug_demo == slug)).scalar_one_or_none()
    if u is None:
        raise HTTPException(404, f"Contacto desconocido: {slug}")
    return u


@app.post("/sobres", status_code=201)
def crear(body: CrearSobreIn, ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    host = bloquear_usuario(db, ctx.usuario.id)
    datos = body.model_dump()
    datos["destinatario_telefono"] = normalizar_telefono(body.destinatario_telefono)
    datos["destinatario_documento"] = normalizar_documento(body.destinatario_documento)
    if body.destinatario_slug:
        dest = _por_slug(db, body.destinatario_slug)
        datos.update(destinatario_telefono=dest.telefono, destinatario_nombre=body.destinatario_nombre or dest.nombre,
                     destinatario_documento=datos["destinatario_documento"] or dest.documento)
    elif body.destino_fondos == Destino.BOVEDA_RECEPTOR and datos["destinatario_telefono"] and not body.destinatario_nombre:
        dest = db.execute(select(Usuario).where(Usuario.telefono == datos["destinatario_telefono"])).scalar_one_or_none()
        if dest:
            datos["destinatario_nombre"] = dest.nombre
            datos["destinatario_documento"] = datos["destinatario_documento"] or dest.documento
    partes, slugs_invitados = [], []
    for p in body.participantes:
        if p.slug:
            u = _por_slug(db, p.slug)
            partes.append({"telefono": u.telefono, "nombre": p.nombre or u.nombre, "usuario_id": u.id, "cuota_usd": p.cuota_usd})
            slugs_invitados.append(p.slug)
        elif p.telefono and p.nombre:
            partes.append({"telefono": normalizar_telefono(p.telefono), "nombre": p.nombre, "usuario_id": None, "cuota_usd": p.cuota_usd})
        else:
            raise HTTPException(422, "Cada participante necesita un contacto o un nombre y un celular")
    datos["participantes"] = partes
    if body.tipo_reunion == "DIVIDIR":
        m = db.get(Movimiento, body.origen_pago_id) if body.origen_pago_id else None
        if m is None or m.usuario_id != host.id or m.tipo != "pago":
            raise HTTPException(422, "Elige el pago que quieres dividir")
        datos["origen_pago"] = {"descripcion": m.descripcion, "monto": abs(m.monto)}
    t = ahora(db)
    sobre = crear_sobre(db, host, datos, t)
    invitar = body.compartir_con_slugs or slugs_invitados
    if invitar and sobre.token_aporte:
        usuarios = db.execute(select(Usuario).where(Usuario.slug_demo.in_(invitar))).scalars().all()
        compartir(db, sobre, "aporte", list(usuarios), t)
    db.commit()
    return sobre_json(db, sobre, "creador", ctx)


@app.get("/sobres/{token}")
def ver_sobre(token: str, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre, vista = sobre_al_dia(db, token)
    if ctx and ctx.alcance == "BELO_APP" and ctx.usuario.id == sobre.creador_id:
        vista = "creador"
    return sobre_json(db, sobre, vista, ctx)


class AporteIn(BaseModel):
    nombre_pagador: Optional[str] = Field(default=None, max_length=80)
    riel: str = Field(max_length=24)
    identificador_origen: Optional[str] = Field(default=None, max_length=64)
    modo_monto: Literal["USD_EXACTO", "MONEDA_LOCAL"] = "USD_EXACTO"
    monto: Decimal = Field(gt=0, le=Decimal("100000000"))
    cotizacion: Optional[str] = Field(default=None, max_length=40)
    actor_slug_demo: Optional[str] = Field(default=None, max_length=32)


@app.post("/sobres/{token}/aportes", status_code=201)
def aportar(token: str, body: AporteIn, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre, vista = sobre_bloqueado(db, token)
    if vista != "aporte":
        raise HTTPException(404, "Este link no es de aportes")
    if sobre.estado != Estado.FONDEANDO:
        db.commit()  # persiste un vencimiento recién procesado
        raise HTTPException(409, "Ya no se reciben aportes")
    pagador = None
    if body.actor_slug_demo:
        pagador = bloquear_usuario(db, _por_slug(db, body.actor_slug_demo).id)
    elif body.riel == "BELOTAG" and ctx and ctx.alcance == "BELO_APP":
        pagador = bloquear_usuario(db, ctx.usuario.id)
    datos = body.model_dump()
    datos["tasa"] = _tasa_congelada(body.cotizacion, "aporte", body.riel)
    aporte = registrar_aporte(db, sobre, datos, pagador, ahora(db))
    db.commit()
    return {
        "aporte": aporte_json(aporte), "claim_belotag_token": aporte.claim_belotag_token, "ahorro_con_belotag_usd": f(aporte.spread_usd),
        "pagador": usuario_json(pagador) if pagador else None, "sobre": sobre_json(db, sobre, "aporte", ctx),
    }


class CrearBelotagIn(BaseModel):
    claim_token: str = Field(min_length=8, max_length=40)
    belotag_deseado: Optional[str] = Field(default=None, max_length=31)
    telefono: Optional[str] = Field(default=None, max_length=32)
    nombre: Optional[str] = Field(default=None, max_length=80)


@app.post("/aportes/{aporte_id}/crear-belotag")
def crear_belotag(aporte_id: int, body: CrearBelotagIn, db: Session = Depends(get_db)):
    aporte = db.execute(select(Aporte).where(Aporte.id == aporte_id).with_for_update()).scalar_one_or_none()
    if aporte is None or not aporte.claim_belotag_token or aporte.claim_belotag_token != body.claim_token:
        raise HTTPException(404, "Este botón ya no es válido")
    if aporte.convirtio_a_belotag:
        raise HTTPException(409, "Ya creaste tu $belotag con este aporte")
    t = ahora(db)
    if aporte.usuario_id:
        usuario = bloquear_usuario(db, aporte.usuario_id)
    else:
        tel = normalizar_telefono(body.telefono)
        if not tel:
            raise HTTPException(422, "Indica tu celular para abrir tu cuenta Belo")
        usuario = db.execute(select(Usuario).where(Usuario.telefono == tel).with_for_update()).scalar_one_or_none()
        if usuario is None:
            moneda = aporte.moneda_origen if aporte.moneda_origen != "USD" else "COP"
            usuario = Usuario(
                nombre=(body.nombre or aporte.nombre_pagador)[:80], telefono=tel, pais_iso="BR" if moneda == "BRL" else "CO",
                moneda_local=moneda, riel_preferido="PIX" if moneda == "BRL" else "BRE_B",
                identificador_riel=aporte.identificador_origen, creado_en=t,
            )
            db.add(usuario)
            db.flush()
        aporte.usuario_id = usuario.id
    if usuario.tiene_cuenta_belo:
        raise HTTPException(409, f"Ya tienes cuenta Belo: {usuario.belotag}")
    convertir_a_belo(db, usuario, t, body.belotag_deseado)
    aporte.convirtio_a_belotag = True
    nuevos = db.get(EstadoSistema, 1).nuevos_belotags_captados
    db.commit()
    return {"belotag": usuario.belotag, "usuario": usuario_json(usuario), "nuevos_belotags_captados": nuevos}


@app.post("/sobres/{token}/cerrar")
def cerrar(token: str, ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    sobre, _ = sobre_bloqueado(db, token)
    if sobre.creador_id != ctx.usuario.id:
        raise HTTPException(403, "Solo quien lo creó puede cerrarlo")
    if sobre.modo_fondeo != ModoFondeo.VACA or sobre.estado != Estado.FONDEANDO:
        db.commit()
        raise HTTPException(409, "Solo se puede cerrar un fondo que sigue recibiendo aportes")
    completar_vaca(db, sobre, ahora(db), "Cerrado por quien lo creó")
    db.commit()
    return sobre_json(db, sobre, "creador", ctx)


@app.post("/sobres/{token}/cancelar")
def cancelar(token: str, ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    sobre, _ = sobre_bloqueado(db, token)
    if sobre.creador_id != ctx.usuario.id:
        raise HTTPException(403, "Solo quien lo creó puede cancelarlo")
    try:
        resultado = cancelar_sobre(db, sobre, ahora(db))
    except ErrorNegocio:
        db.commit()
        raise
    db.commit()
    return {"devuelto_usd": f(resultado["devuelto_usd"]), "alcance": resultado["alcance"], "sobre": sobre_json(db, sobre, "creador", ctx)}


# ───────────────────────── cobro seguro ─────────────────────────


def _sobre_reclamo(db: Session, token: str, lock: bool) -> Sobre:
    sobre, vista = sobre_bloqueado(db, token) if lock else sobre_al_dia(db, token)
    if vista != "reclamo":
        raise HTTPException(404, "Este link no es de un sobre para recibir")
    return sobre


@app.post("/sobres/{token}/otp")
def pedir_otp_sobre(token: str, db: Session = Depends(get_db)):
    """No acepta teléfono del cliente: el SMS va SOLO al celular que fijó quien envía el sobre."""
    sobre = _sobre_reclamo(db, token, lock=False)
    if sobre.estado in (Estado.CREADO, Estado.FONDEANDO):
        raise HTTPException(409, "Este sobre todavía se está llenando. Te avisaremos por WhatsApp.")
    if sobre.estado in (Estado.DEVUELTO_TOTAL, Estado.FINALIZADO):
        raise HTTPException(409, "Este sobre ya no está disponible")
    tel = sobre.destinatario_telefono
    t = ahora(db)
    pedidos = db.execute(select(func.count()).select_from(Otp).where(Otp.sobre_id == sobre.id, Otp.creado_en >= t - timedelta(minutes=10))).scalar()
    if pedidos >= 5:
        raise HTTPException(429, "Pediste demasiados códigos. Espera unos minutos.")
    codigo = emitir_otp(db, tel, sobre.id, guardar_visible=DEMO_MODE)
    enviar_mensaje(
        db, tel, "Belo", Canal.SMS_OTP,
        f"Belo: tu código para abrir el sobre es {codigo}. Nadie de Belo te lo pedirá nunca, ni por llamada ni por mensaje.",
        t, codigo_otp=codigo if DEMO_MODE else None, sobre_token=sobre.token_reclamo,
    )
    db.commit()
    slug = db.execute(select(Usuario.slug_demo).where(Usuario.telefono == tel)).scalar()
    return {
        "enviado": True, "telefono_mask": enmascarar_telefono(tel), "slug_destino_demo": slug if DEMO_MODE else None,
        "requiere_palabra": hay_riesgo(db, sobre, t),
    }


class VerificarSobreIn(BaseModel):
    codigo: str = Field(min_length=6, max_length=6)
    palabra: Optional[str] = Field(default=None, max_length=40)


@app.post("/sobres/{token}/verificar")
def verificar_sobre(token: str, body: VerificarSobreIn, db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=True)
    tel = sobre.destinatario_telefono
    t = ahora(db)
    if hay_riesgo(db, sobre, t):
        # Algo se ve raro (varios códigos o intentos fallidos): además del SMS se pide la palabra de la familia.
        if not palabra_correcta(db, sobre, body.palabra):
            if body.palabra:
                otp = db.execute(select(Otp).where(Otp.telefono == tel, Otp.sobre_id == sobre.id, Otp.usado.is_(False)).order_by(Otp.id.desc()).limit(1)).scalar_one_or_none()
                if otp:
                    otp.intentos += 1
            db.commit()
            raise ErrorNegocio("Por seguridad, escribe la palabra de tu familia.", 403, requiere_palabra=True)
    validar_otp(db, tel, sobre.id, body.codigo)
    receptor = db.execute(select(Usuario).where(Usuario.telefono == tel).with_for_update()).scalar_one()
    if sobre.receptor_usuario_id is None:
        sobre.receptor_usuario_id = receptor.id
    # Quien ya confirmó su identidad en este sobre no repite el paso 2: vuelve con código (y palabra si hay riesgo).
    token_sesion = crear_sesion(db, receptor, "PORTADOR_BOVEDA", sobre.id, nivel=2 if sobre.reclamado_en else 1)
    db.commit()
    ctx = _contexto(db, f"Bearer {token_sesion}")
    return {"token": token_sesion, "alcance": "PORTADOR_BOVEDA", "nivel": ctx.nivel, "sobre": sobre_json(db, sobre, "reclamo", ctx)}


def _portador_pendiente(ctx: Contexto | None, sobre: Sobre) -> Contexto:
    if not _portador(ctx, sobre, 1):
        raise HTTPException(403, "Valida primero el código que llegó al celular del destinatario")
    return ctx


@app.get("/sobres/{token}/identidad")
def datos_identidad(token: str, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=False)
    c = _portador_pendiente(ctx, sobre)
    u = c.usuario
    return {
        "nombres": u.nombres, "apellidos": u.apellidos, "tipo_documento": u.tipo_documento, "documento": u.documento,
        "telefono": u.telefono, "correo": u.correo, "pais_iso": u.pais_iso,
    }


class IdentidadIn(BaseModel):
    nombres: str = Field(min_length=1, max_length=60)
    apellidos: str = Field(min_length=1, max_length=60)
    tipo_documento: Literal["CC", "CE", "CPF", "DNI", "PASAPORTE"] = "CC"
    documento: str = Field(min_length=1, max_length=32)
    correo: Optional[str] = Field(default=None, max_length=80)


@app.post("/sobres/{token}/identidad")
def confirmar(token: str, body: IdentidadIn, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=True)
    c = _portador_pendiente(ctx, sobre)
    receptor = bloquear_usuario(db, c.usuario.id)
    ok, mensaje = confirmar_identidad(db, sobre, receptor, c.sesion, body.model_dump(), ahora(db))
    db.commit()
    if not ok:
        raise HTTPException(403, mensaje)
    c.nivel = 2
    return {"ok": True, "usuario": usuario_json(receptor), "sobre": sobre_json(db, sobre, "reclamo", c)}


def _receptor_del_sobre(ctx: Contexto | None, sobre: Sobre) -> Contexto:
    if not es_receptor(ctx, sobre):
        raise HTTPException(403, "Confirma primero tu código y tu identidad")
    return ctx


class RetiroIn(BaseModel):
    monto_usd: Decimal = Field(gt=0, le=10000)
    riel_salida: Literal["LLAVE_BRE_B", "PIX", "EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG"]
    destino_detalle: Optional[str] = Field(default=None, max_length=80)
    cotizacion: Optional[str] = Field(default=None, max_length=40)


@app.post("/sobres/{token}/retirar")
def retirar(token: str, body: RetiroIn, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=True)
    c = _receptor_del_sobre(ctx, sobre)
    receptor = bloquear_usuario(db, c.usuario.id)
    tasa = _tasa_congelada(body.cotizacion, "retiro", body.riel_salida)
    retiro = retirar_de_boveda(db, sobre, receptor, body.monto_usd, body.riel_salida, body.destino_detalle, ahora(db), tasa)
    db.commit()
    return {"retiro": retiro_json(retiro, con_pin=True), "usuario": usuario_json(receptor), "sobre": sobre_json(db, sobre, "reclamo", c)}


@app.post("/sobres/{token}/abrir-cuenta-belo")
def abrir_cuenta_belo(token: str, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    """Abre la cuenta Belo gratis de quien recibe (habilita sacar a su $belotag y, en Colombia, a Bre-B)."""
    sobre = _sobre_reclamo(db, token, lock=True)
    c = _receptor_del_sobre(ctx, sobre)
    receptor = bloquear_usuario(db, c.usuario.id)
    if not convertir_a_belo(db, receptor, ahora(db)):
        raise HTTPException(409, f"Ya tienes cuenta Belo: {receptor.belotag}")
    db.commit()
    return {"belotag": receptor.belotag, "usuario": usuario_json(receptor), "sobre": sobre_json(db, sobre, "reclamo", c)}


class RecordatorioIn(BaseModel):
    actor: Literal["HOST", "RECEPTOR"]
    activo: Optional[bool] = None
    enviar_ahora: bool = False


@app.post("/sobres/{token}/recordatorios")
def recordatorios(token: str, body: RecordatorioIn, ctx: Contexto = Depends(requiere_sesion), db: Session = Depends(get_db)):
    sobre, _ = sobre_bloqueado(db, token)
    if not sobre.token_reclamo:
        raise HTTPException(409, "Este sobre no tiene destinatario")
    if body.actor == "HOST":
        if ctx.alcance != "BELO_APP" or ctx.usuario.id != sobre.creador_id:
            raise HTTPException(403, "Solo quien lo creó")
    else:
        _receptor_del_sobre(ctx, sobre)
    enviado = configurar_recordatorios(db, sobre, body.actor, body.activo, body.enviar_ahora, ahora(db))
    db.commit()
    return {"enviado": enviado, "sobre": sobre_json(db, sobre, "creador" if body.actor == "HOST" else "reclamo", ctx)}


# ───────────────────────── asistente ─────────────────────────


class PreguntaIn(BaseModel):
    token: str = Field(max_length=40)
    pregunta: str = Field(min_length=1, max_length=300)


def _limite_asistente(request: Request):
    """Frena a una misma IP que llama demasiado al asistente (detrás de Caddy, uvicorn usa --proxy-headers)."""
    ip = request.client.host if request.client else "?"
    if not (limites.ASISTENTE_POR_IP_MIN.permitir(ip) and limites.ASISTENTE_POR_IP_HORA.permitir(ip)):
        raise HTTPException(429, "Hiciste muchas preguntas seguidas. Espera un minuto y vuelve a intentar.")


@app.post("/asistente/preguntar", dependencies=[Depends(_limite_asistente)])
def preguntar(body: PreguntaIn, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, body.token, lock=False)
    c = _receptor_del_sobre(ctx, sobre)
    t = ahora(db)
    d = desglose_tramos(tramos_de(db, sobre.id))
    host = db.get(Usuario, sobre.creador_id)
    moneda = c.usuario.moneda_local if c.usuario.moneda_local in rates.MONEDAS else "COP"
    proxima = next((tr for tr in tramos_de(db, sobre.id) if tr.estado == EstadoTramo.PROGRAMADO), None)
    ctx_ia = {
        "quien_envia": host.nombre, "moneda": moneda, "tasa": float(rates.mid(moneda)), "total_usd": float(sobre.total_recaudado_usd),
        "boveda_usd": float(sobre.saldo_boveda_usd), "programado_usd": float(d["programado"]), "cancelable": sobre.cancelable,
        "opciones": [rates.RIELES_SALIDA[o]["nombre"] for o in opciones_retiro(c.usuario)],
        "proxima_cuota": f"La próxima cuota de {f(proxima.monto_usd)} dólares se libera el {proxima.habilitado_en.date().isoformat()}" if proxima else "No quedan cuotas por liberar",
    }
    return asistente.responder(ctx_ia, body.pregunta)


class TextoIn(BaseModel):
    texto: str = Field(min_length=1, max_length=1000)


@app.post("/asistente/estafa", dependencies=[Depends(_limite_asistente)])
def verificar_estafa(body: TextoIn):
    return asistente.verificar_mensaje(body.texto)


# ───────────────────────── orquestación del simulador ─────────────────────────


def _metricas(db: Session) -> dict:
    activos = db.execute(select(Sobre).where(Sobre.estado == Estado.ACTIVO)).scalars().all()
    tvl = CERO
    for s_ in activos:
        d = desglose_tramos(tramos_de(db, s_.id))
        tvl += s_.saldo_boveda_usd + d["programado"]
    escalar = lambda stmt: db.execute(stmt).scalar() or 0  # noqa: E731
    volumen = escalar(select(func.coalesce(func.sum(Aporte.monto_neto_usd), 0)))
    spread = escalar(select(func.coalesce(func.sum(Aporte.spread_usd), 0)))
    comisiones = escalar(select(func.coalesce(func.sum(RetiroBoveda.comision_usd), 0)))
    retirado = escalar(select(func.coalesce(func.sum(RetiroBoveda.monto_usd_descontado), 0)))
    devuelto = escalar(select(func.coalesce(func.sum(Sobre.total_devuelto_host_usd), 0)))
    receptores = db.execute(
        select(Sobre.receptor_usuario_id, func.sum(Sobre.saldo_boveda_usd), func.sum(Sobre.total_retirado_usd))
        .where(Sobre.receptor_usuario_id.is_not(None), Sobre.reclamado_en.is_not(None)).group_by(Sobre.receptor_usuario_id)
    ).all()
    guardado = sum((Decimal(r[1] or 0) for r in receptores), CERO)
    llego = sum((Decimal(r[1] or 0) + Decimal(r[2] or 0) for r in receptores), CERO)
    est = db.get(EstadoSistema, 1)
    ingresos = Decimal(spread) + Decimal(comisiones)
    return {
        "volumen_total_usd": f(volumen), "tvl_en_bovedas_usd": f(tvl), "total_retirado_usd": f(retirado), "total_clawback_usd": f(devuelto),
        "ingresos_spread_usd": f(spread), "ingresos_comisiones_usd": f(comisiones), "ingresos_belo_usd": f(ingresos),
        "comision_promedio_pct": float(q(ingresos / Decimal(volumen) * 100)) if volumen else 0.0,
        "receptores_por_link": len(receptores), "guardado_por_receptores_usd": f(guardado), "llego_a_receptores_usd": f(llego),
        "sobres_activos": len(activos), "nuevos_belotags": est.nuevos_belotags_captados if est else 0,
    }


def _mensaje_json(m: MensajeDemo) -> dict:
    return {
        "id": m.id, "canal": m.canal, "de": m.remitente_slug, "para": m.destinatario_slug, "remitente_nombre": m.remitente_nombre,
        "texto": m.texto, "url_accion": m.url_accion, "codigo_otp": m.codigo_otp, "sobre_token": m.sobre_token, "leido": m.leido,
        "creado_en": iso(m.creado_en),
    }


def _mov_json(m: Movimiento) -> dict:
    return {
        "id": m.id, "bolsillo": m.bolsillo, "moneda": m.moneda, "tipo": m.tipo, "monto": f(m.monto), "saldo_resultante": f(m.saldo_resultante),
        "descripcion": m.descripcion, "sobre_id": m.sobre_id, "creado_en": iso(m.creado_en),
    }


def estado_completo(db: Session) -> dict:
    t = ahora(db)
    tokens = tokens_demo(db)
    sobres = db.execute(select(Sobre).order_by(Sobre.id.desc())).scalars().all()
    sobres_json = [sobre_json(db, s, "creador", None, t) for s in sobres]
    perfiles = {}
    for u in db.execute(select(Usuario).where(Usuario.slug_demo.is_not(None)).order_by(Usuario.id)).scalars():
        movs = db.execute(select(Movimiento).where(Movimiento.usuario_id == u.id).order_by(Movimiento.id.desc()).limit(10)).scalars().all()
        mensajes = db.execute(select(MensajeDemo).where(MensajeDemo.destinatario_telefono == u.telefono).order_by(MensajeDemo.id.desc()).limit(40)).scalars().all()
        enviados = db.execute(select(MensajeDemo).where(MensajeDemo.remitente_telefono == u.telefono).order_by(MensajeDemo.id.desc()).limit(60)).scalars().all()
        no_leidos = db.execute(select(func.count()).select_from(MensajeDemo).where(MensajeDemo.destinatario_telefono == u.telefono, MensajeDemo.leido.is_(False))).scalar()
        en_bovedas = db.execute(select(func.coalesce(func.sum(Sobre.saldo_boveda_usd), 0)).where(Sobre.receptor_usuario_id == u.id)).scalar()
        propios = [s for s in sobres if s.creador_id == u.id]
        reservado = CERO
        for s in propios:
            if s.estado == Estado.FONDEANDO:
                reservado += s.total_recaudado_usd
            elif s.estado == Estado.ACTIVO:
                reservado += desglose_tramos(tramos_de(db, s.id))["programado"] + s.saldo_boveda_usd
        pines = db.execute(select(RetiroBoveda).where(RetiroBoveda.usuario_id == u.id, RetiroBoveda.pin_efectivo.is_not(None)).order_by(RetiroBoveda.id.desc())).scalars().all()
        para_mi = [
            {"token_reclamo": s.token_reclamo, "titulo": s.titulo, "estado": s.estado, "remitente": db.get(Usuario, s.creador_id).nombre}
            for s in sobres if s.destinatario_telefono == u.telefono and s.token_reclamo
        ]
        fondos = []
        for p in db.execute(select(ParticipanteSobre).where(ParticipanteSobre.telefono == u.telefono)).scalars():
            s = db.get(Sobre, p.sobre_id)
            if s.token_aporte:
                fondos.append({"token_aporte": s.token_aporte, "titulo": s.titulo, "estado": s.estado, "cuota_usd": f(p.cuota_usd) if p.cuota_usd is not None else None,
                               "porcentaje": float(p.porcentaje) if p.porcentaje is not None else None, "participacion": p.estado, "remitente": db.get(Usuario, s.creador_id).nombre})
        perfiles[u.slug_demo] = {
            **usuario_json(u),
            "token_sesion_demo": tokens.get(u.slug_demo),
            "saldo_en_bovedas_usd": f(en_bovedas),
            "reservado_en_sobres_usd": f(reservado),
            "recuperado_vencidos_usd": f(db.execute(select(func.coalesce(func.sum(Aporte.reembolsado_usd), 0)).where(Aporte.usuario_id == u.id, Aporte.sobre_id.in_([s.id for s in propios] or [0]))).scalar()),
            "movimientos": [_mov_json(m) for m in movs],
            "mensajes": [_mensaje_json(m) for m in mensajes],
            "enviados": [_mensaje_json(m) for m in enviados],
            "no_leidos": no_leidos,
            "pines_efectivo": [retiro_json(r, con_pin=True) for r in pines],
            "sobres_para_mi": para_mi,
            "fondos_para_mi": fondos,
        }
    return {
        "reloj": info_reloj(db), "metricas_belo": _metricas(db), "perfiles": perfiles, "sobres": sobres_json,
        "ultimo_mensaje_id": db.execute(select(func.coalesce(func.max(MensajeDemo.id), 0))).scalar(),
        "tasas": {m: {"mid": float(v["mid"]), "fuente": v["fuente"]} for m, v in rates.tasas().items()},
    }


def _solo_demo():
    if not DEMO_MODE:
        raise HTTPException(404, "Solo disponible en modo demo")


@app.get("/demo/estado")
def demo_estado(db: Session = Depends(get_db), _=Depends(_solo_demo)):
    vencer_y_habilitar_pendientes(db)
    datos = estado_completo(db)
    db.commit()
    return datos


class AvanzarIn(BaseModel):
    dias: int = Field(ge=1, le=60)


@app.post("/demo/avanzar-tiempo")
def demo_avanzar(body: AvanzarIn, db: Session = Depends(get_db), _=Depends(_solo_demo)):
    avanzar_reloj(db, body.dias)
    db.flush()
    eventos = vencer_y_habilitar_pendientes(db, ahora(db))
    db.commit()
    return {"eventos_disparados": eventos, "reloj": info_reloj(db)}


class CompartirIn(BaseModel):
    sobre_token: str
    tipo_link: Literal["aporte", "reclamo"]
    destinatarios_slugs: list[str] = Field(min_length=1, max_length=10)


@app.post("/demo/compartir")
def demo_compartir(body: CompartirIn, db: Session = Depends(get_db), _=Depends(_solo_demo)):
    sobre, _v = buscar_sobre(db, body.sobre_token)
    usuarios = list(db.execute(select(Usuario).where(Usuario.slug_demo.in_(body.destinatarios_slugs))).scalars().all())
    if not usuarios:
        raise HTTPException(404, "Ningún perfil demo con esos nombres")
    n = compartir(db, sobre, body.tipo_link, usuarios, ahora(db))
    db.commit()
    return {"enviados": n}


@app.post("/demo/mensajes/{mensaje_id}/leer")
def demo_leer(mensaje_id: int, hasta: bool = False, db: Session = Depends(get_db), _=Depends(_solo_demo)):
    m = db.get(MensajeDemo, mensaje_id)
    if m is None:
        raise HTTPException(404, "Mensaje no encontrado")
    if hasta:
        db.execute(update(MensajeDemo).where(MensajeDemo.destinatario_telefono == m.destinatario_telefono, MensajeDemo.id <= mensaje_id).values(leido=True))
    else:
        m.leido = True
    db.commit()
    return {"ok": True}


class ChatIn(BaseModel):
    de: str = Field(max_length=32)
    a: str = Field(max_length=32)
    texto: str = Field(min_length=1, max_length=500)


@app.post("/demo/chat", status_code=201)
def demo_chat(body: ChatIn, db: Session = Depends(get_db), _=Depends(_solo_demo)):
    """Un mensaje de WhatsApp escrito por una persona a otra (lo ven los dos celulares)."""
    de = db.execute(select(Usuario).where(Usuario.slug_demo == body.de)).scalar_one_or_none()
    a = db.execute(select(Usuario).where(Usuario.slug_demo == body.a)).scalar_one_or_none()
    if de is None or a is None or de.id == a.id:
        raise HTTPException(404, "Esa conversación no existe")
    m = enviar_mensaje(db, a.telefono, de.nombre, Canal.WHATSAPP, body.texto.strip(), ahora(db), de=de)
    db.commit()
    return _mensaje_json(m)


class LeerIn(BaseModel):
    slug: str = Field(max_length=32)
    de_slug: Optional[str] = Field(default=None, max_length=32)
    sistema: Optional[str] = Field(default=None, max_length=80)


@app.post("/demo/leer")
def demo_leer_hilo(body: LeerIn, db: Session = Depends(get_db), _=Depends(_solo_demo)):
    """Marca como leída una conversación completa: la de una persona o la de un remitente del sistema."""
    u = db.execute(select(Usuario).where(Usuario.slug_demo == body.slug)).scalar_one_or_none()
    if u is None:
        raise HTTPException(404, "Perfil desconocido")
    cond = [MensajeDemo.destinatario_telefono == u.telefono, MensajeDemo.leido.is_(False)]
    if body.de_slug:
        cond.append(MensajeDemo.remitente_slug == body.de_slug)
    else:
        cond += [MensajeDemo.remitente_slug.is_(None), MensajeDemo.remitente_nombre == (body.sistema or "Belo")]
    n = db.execute(update(MensajeDemo).where(*cond).values(leido=True)).rowcount
    db.commit()
    return {"leidos": n}


@app.post("/demo/reset")
def demo_reset(db: Session = Depends(get_db), _=Depends(_solo_demo)):
    reset_demo(db)
    db.commit()
    datos = estado_completo(db)  # crea las sesiones demo nuevas
    db.commit()
    return datos | {"reset": True}


def _ip_lan() -> Optional[str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no envía paquetes: solo elige la interfaz de salida
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


@app.get("/demo/red")
def demo_red(_=Depends(_solo_demo)):
    ip = _ip_lan()
    return {"ip_lan": ip, "base_url_lan": f"http://{ip}:{PUERTO}" if ip else None, "actores": list(ACTORES)}


# ───────────────────────── páginas ─────────────────────────

app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/", include_in_schema=False)
def pagina_inicio():
    return FileResponse(WEB_DIR / "landing.html", headers={"Cache-Control": "no-cache"})


@app.get("/demo", include_in_schema=False)
def pagina_demo(request: Request):
    # En el dominio raíz del VPS, la demo se entra por el selector de salas (cada visitante tiene la suya).
    if salas.es_selector(request):
        return RedirectResponse("/entrar", status_code=303)
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/s/{token}", include_in_schema=False)
def pagina_reclamar(token: str):
    return FileResponse(WEB_DIR / "reclamar.html", headers={"Cache-Control": "no-cache"})


@app.get("/a/{token}", include_in_schema=False)
def pagina_aportar(token: str):
    return FileResponse(WEB_DIR / "aportar.html", headers={"Cache-Control": "no-cache"})
