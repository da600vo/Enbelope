"""Belo sin Fronteras — API (FastAPI) + páginas estáticas en el mismo origen.

Producto:
    GET  /tasas                          tasas determinísticas y rieles
    GET  /cotizar/aporte | /cotizar/retiro   cálculo exacto (el backend es la fuente de verdad)
    POST /auth/otp, /auth/verificar      login de cuentas Belo ($belotag) con OTP al celular registrado
    GET  /me, /me/sobres                 sesión actual y sobres del Host
    POST /sobres                         crear sobre o vaca (Host Belo)
    GET  /sobres/{token}                 ver por token de aporte (/a) o de reclamo (/s), sin lock salvo que el reloj mueva algo
    POST /sobres/{token}/aportes         aporte multimoneda (BELOTAG | BRE_B | PIX)
    POST /aportes/{id}/crear-belotag     conversión 1-clic a $belotag (CAC = $0)
    POST /sobres/{token}/cerrar          el Host cierra la vaca antes de la meta
    POST /sobres/{token}/otp             OTP SOLO al celular fijado por el Host (no recibe teléfono)
    POST /sobres/{token}/verificar       valida OTP → sesión PORTADOR_BOVEDA acotada a ese sobre
    POST /sobres/{token}/aceptar-tramo   cuotas DISPONIBLE → bóveda en USD₮
    POST /sobres/{token}/retirar         retiro parcial: Bre-B, Pix, efectivo con PIN o $belotag
    POST /sobres/{token}/recordatorios   switches y recordatorio manual por WhatsApp

Orquestación del simulador (DEMO_MODE): /demo/estado, /demo/avanzar-tiempo, /demo/compartir,
/demo/mensajes/{id}/leer, /demo/reset, /demo/red.
"""
import asyncio
import logging
import socket
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from . import rates
from .auth import (
    Contexto,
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
    aceptar_tramos,
    ahora,
    avanzar_reloj,
    bloquear_sobre,
    bloquear_usuario,
    completar_vaca,
    compartir,
    configurar_recordatorios,
    convertir_a_belo,
    crear_sobre,
    cuadre_sobre,
    desglose_tramos,
    enviar_mensaje,
    info_reloj,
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
    Entrega,
    Estado,
    EstadoSistema,
    EstadoTramo,
    MensajeDemo,
    ModoFondeo,
    Movimiento,
    RetiroBoveda,
    Sobre,
    Usuario,
)
from .rates import q
from .seed import ACTORES, asegurar_esquema_actualizado, reset_demo, tokens_demo

log = logging.getLogger("sobre_belo")


# ───────────────────────── arranque ─────────────────────────


async def _loop_vencimientos():
    """Libera semanas, manda recordatorios y ejecuta clawbacks aunque nadie mire la página."""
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


app = FastAPI(title="Belo sin Fronteras API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(ErrorNegocio)
async def _error_negocio(request: Request, exc: ErrorNegocio):
    return JSONResponse(status_code=exc.codigo, content={"detail": exc.mensaje})


# ───────────────────────── serialización ─────────────────────────


def f(x) -> float:
    return float(q(x if x is not None else CERO))


def iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def es_receptor(ctx: Contexto | None, sobre: Sobre) -> bool:
    return bool(
        ctx
        and ctx.alcance == "PORTADOR_BOVEDA"
        and ctx.sobre_id_acotado == sobre.id
        and ctx.usuario.telefono == sobre.destinatario_telefono
    )


def tramo_json(tr, t) -> dict:
    return {
        "id": tr.id,
        "indice_semana": tr.indice_semana,
        "monto_usd": f(tr.monto_usd),
        "estado": tr.estado,
        "habilitado_en": iso(tr.habilitado_en),
        "vence_en": iso(tr.vence_en),
        "segundos_para_habilitar": max(0, int((tr.habilitado_en - t).total_seconds())),
        "segundos_para_vencer": max(0, int((tr.vence_en - t).total_seconds())),
        "procesado_en": iso(tr.procesado_en),
    }


def aporte_json(a: Aporte) -> dict:
    return {
        "id": a.id,
        "nombre_pagador": a.nombre_pagador,
        "riel": a.riel,
        "identificador_origen": a.identificador_origen,
        "moneda_origen": a.moneda_origen,
        "token_puente": a.token_puente,
        "monto_local_pagado": f(a.monto_local_pagado),
        "tasa_base": float(a.tasa_base),
        "spread_usd": f(a.spread_usd),
        "monto_neto_usd": f(a.monto_neto_usd),
        "referencia": a.referencia,
        "convirtio_a_belotag": a.convirtio_a_belotag,
        "creado_en": iso(a.creado_en),
        "es_host": False,
    }


def retiro_json(r: RetiroBoveda, con_pin: bool) -> dict:
    return {
        "id": r.id,
        "riel_salida": r.riel_salida,
        "destino_detalle": r.destino_detalle if con_pin or not r.pin_efectivo else "PIN de efectivo (oculto)",
        "monto_usd_descontado": f(r.monto_usd_descontado),
        "comision_usd": f(r.comision_usd),
        "moneda_destino": r.moneda_destino,
        "tasa_aplicada": float(r.tasa_aplicada),
        "monto_local_entregado": f(r.monto_local_entregado),
        "pin_efectivo": r.pin_efectivo if con_pin else None,
        "creado_en": iso(r.creado_en),
    }


def sobre_json(db: Session, sobre: Sobre, vista: str, ctx: Contexto | None = None, t=None) -> dict:
    t = t or ahora(db)
    tramos = tramos_de(db, sobre.id)
    d = desglose_tramos(tramos)
    host = db.get(Usuario, sobre.creador_id)
    receptor = es_receptor(ctx, sobre)
    es_creador = bool(ctx and ctx.alcance == "BELO_APP" and ctx.usuario.id == sobre.creador_id)
    meta = sobre.meta_usd or CERO
    datos = {
        "id": sobre.id,
        "vista": vista,
        "modo_fondeo": sobre.modo_fondeo,
        "destino_fondos": sobre.destino_fondos,
        "modo_entrega": sobre.modo_entrega,
        "estado": sobre.estado,
        "titulo": sobre.titulo,
        "mensaje": sobre.mensaje,
        "codigo_seguridad": sobre.codigo_seguridad,
        "creador": {"nombre": host.nombre, "belotag": host.belotag, "slug_demo": host.slug_demo},
        "meta_usd": f(meta),
        "total_recaudado_usd": f(sobre.total_recaudado_usd),
        "faltante_usd": f(max(CERO, meta - sobre.total_recaudado_usd)),
        "acepta_aportes": sobre.acepta_aportes,
        "vence_fondeo_en": iso(sobre.vence_fondeo_en),
        "segundos_para_vencer_fondeo": max(0, int((sobre.vence_fondeo_en - t).total_seconds())),
        "activado_en": iso(sobre.activado_en),
        "num_semanas": sobre.num_semanas,
        "dias_gracia_reclamo": sobre.dias_gracia_reclamo,
        "destinatario_nombre": sobre.destinatario_nombre,
        "destinatario_telefono_mask": enmascarar_telefono(sobre.destinatario_telefono) if sobre.destinatario_telefono else None,
        "requiere_documento": bool(sobre.destinatario_documento),
        "recordatorio_host_activo": sobre.recordatorio_host_activo,
        "recordatorio_receptor_activo": sobre.recordatorio_receptor_activo,
        "boveda": {
            "saldo_boveda_usd": f(sobre.saldo_boveda_usd),
            "disponible_hoy_usd": f(d["disponible"]),
            "programado_futuro_usd": f(d["programado"]),
            "total_retirado_usd": f(sobre.total_retirado_usd),
            "total_devuelto_host_usd": f(sobre.total_devuelto_host_usd),
            "total_liquidado_host_usd": f(sobre.total_liquidado_host_usd),
        },
        "tramos": [tramo_json(tr, t) for tr in tramos],
        "es_receptor": receptor,
        "es_creador": es_creador,
        "ahora_iso": t.isoformat(),
        "cuadre": cuadre_sobre(sobre, tramos),
    }
    if vista in ("creador", "aporte") or es_creador:
        aportes = db.execute(select(Aporte).where(Aporte.sobre_id == sobre.id).order_by(Aporte.id)).scalars().all()
        datos["aportes"] = [aporte_json(a) | {"es_host": a.usuario_id == sobre.creador_id} for a in aportes]
        datos["token_aporte"] = sobre.token_aporte
        if sobre.token_aporte:
            invitados = db.execute(
                select(func.count(func.distinct(MensajeDemo.destinatario_telefono))).where(MensajeDemo.url_accion == f"/a/{sobre.token_aporte}")
            ).scalar() or 0
            pagado_host = sum((a.monto_neto_usd for a in aportes if a.usuario_id == sobre.creador_id), CERO)
            datos["invitados"] = invitados
            datos["aporte_host_usd"] = f(pagado_host)
            # Monto equitativo: lo que falta del resto de la meta repartido entre los invitados.
            faltan = max(CERO, meta - sobre.total_recaudado_usd)
            datos["monto_sugerido_usd"] = f(min(faltan, (meta - pagado_host) / invitados)) if invitados else f(faltan)
    if vista in ("creador", "reclamo") or es_creador:
        datos["token_reclamo"] = sobre.token_reclamo
    if receptor or es_creador or vista == "creador":
        retiros = db.execute(select(RetiroBoveda).where(RetiroBoveda.sobre_id == sobre.id).order_by(RetiroBoveda.id)).scalars().all()
        datos["retiros"] = [retiro_json(r, con_pin=receptor) for r in retiros]
    return datos


def usuario_json(u: Usuario) -> dict:
    return {
        "id": u.id,
        "slug_demo": u.slug_demo,
        "nombre": u.nombre,
        "telefono": u.telefono,
        "tiene_cuenta_belo": u.tiene_cuenta_belo,
        "belotag": u.belotag,
        "pais_iso": u.pais_iso,
        "moneda_local": u.moneda_local,
        "riel_preferido": u.riel_preferido,
        "identificador_riel": u.identificador_riel,
        "saldo_usd": f(u.saldo_usd),
        "saldo_local": f(u.saldo_local),
        "saldo_efectivo_cop": f(u.saldo_efectivo_cop),
    }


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


@app.get("/cotizar/aporte")
def cotizar_aporte(
    riel: Literal["BELOTAG", "BRE_B", "PIX"],
    monto: Decimal = Query(gt=0, le=Decimal("100000000")),
    modo_monto: Literal["USD_EXACTO", "MONEDA_LOCAL"] = "USD_EXACTO",
):
    c = rates.cotizar_aporte(riel, modo_monto, monto)
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in c.items()}


@app.get("/cotizar/retiro")
def cotizar_retiro(riel_salida: Literal["LLAVE_BRE_B", "PIX", "EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG"], monto_usd: Decimal = Query(gt=0, le=Decimal("10000"))):
    c = rates.cotizar_retiro(riel_salida, monto_usd)
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in c.items()}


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
    enviar_mensaje(db, u.telefono, "Belo", Canal.SMS_OTP, f"Belo: tu código para entrar es {codigo}. No lo compartas.", ahora(db),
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
    return {"alcance": ctx.alcance, "sobre_id_acotado": ctx.sobre_id_acotado, "usuario": usuario_json(ctx.usuario)}


@app.get("/me/sobres")
def mis_sobres(ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    sobres = db.execute(select(Sobre).where(Sobre.creador_id == ctx.usuario.id).order_by(Sobre.id.desc())).scalars().all()
    return [sobre_json(db, s, "creador", ctx) for s in sobres]


# ───────────────────────── sobres y vacas ─────────────────────────


class CrearSobreIn(BaseModel):
    modo_fondeo: Literal["INDIVIDUAL", "VACA"]
    destino_fondos: Literal["COBRO_HOST", "BOVEDA_RECEPTOR"]
    modo_entrega: Literal["INMEDIATO", "SEMANAL"] = "INMEDIATO"
    titulo: str = Field(default="", max_length=80)
    mensaje: Optional[str] = Field(default=None, max_length=280)
    monto_inicial_usd: Decimal = Field(default=Decimal("0"), ge=0, le=10000)
    meta_usd: Optional[Decimal] = Field(default=None, gt=0, le=10000)
    num_semanas: int = Field(default=1, ge=1, le=12)
    dias_gracia_reclamo: Literal[7, 14] = 7
    vence_fondeo_minutos: int = Field(default=60 * 24 * 3, ge=1, le=60 * 24 * 60)
    destinatario_nombre: Optional[str] = Field(default=None, max_length=80)
    destinatario_telefono: Optional[str] = Field(default=None, max_length=32)
    destinatario_documento: Optional[str] = Field(default=None, max_length=32)
    recordatorio_host_activo: bool = True
    compartir_con_slugs: list[str] = Field(default_factory=list, max_length=10)


@app.post("/sobres", status_code=201)
def crear(body: CrearSobreIn, ctx: Contexto = Depends(requiere_belo_app), db: Session = Depends(get_db)):
    host = bloquear_usuario(db, ctx.usuario.id)
    datos = body.model_dump()
    datos["destinatario_telefono"] = normalizar_telefono(body.destinatario_telefono)
    datos["destinatario_documento"] = normalizar_documento(body.destinatario_documento)
    if body.destino_fondos == Destino.BOVEDA_RECEPTOR and not body.destinatario_nombre:
        dest = db.execute(select(Usuario).where(Usuario.telefono == datos["destinatario_telefono"])).scalar_one_or_none()
        if dest:
            datos["destinatario_nombre"] = dest.nombre
    t = ahora(db)
    sobre = crear_sobre(db, host, datos, t)
    if body.compartir_con_slugs:
        if not DEMO_MODE:
            raise HTTPException(403, "Compartir con perfiles demo solo existe en modo demo")
        usuarios = db.execute(select(Usuario).where(Usuario.slug_demo.in_(body.compartir_con_slugs))).scalars().all()
        tipo = "aporte" if sobre.modo_fondeo == ModoFondeo.VACA else "reclamo"
        compartir(db, sobre, tipo, list(usuarios), t)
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
    riel: Literal["BELOTAG", "BRE_B", "PIX"]
    identificador_origen: Optional[str] = Field(default=None, max_length=64)
    modo_monto: Literal["USD_EXACTO", "MONEDA_LOCAL"] = "USD_EXACTO"
    monto: Decimal = Field(gt=0, le=Decimal("100000000"))
    actor_slug_demo: Optional[str] = Field(default=None, max_length=32)


@app.post("/sobres/{token}/aportes", status_code=201)
def aportar(token: str, body: AporteIn, ctx: Contexto | None = Depends(contexto_opcional), db: Session = Depends(get_db)):
    sobre, vista = sobre_bloqueado(db, token)
    if vista != "aporte":
        raise HTTPException(404, "Este link no es de aportes")
    if sobre.estado != Estado.FONDEANDO:
        db.commit()  # persiste un vencimiento recién procesado
        raise HTTPException(409, "Esta vaca ya no recibe aportes")
    pagador = None
    if body.actor_slug_demo:
        if not DEMO_MODE:
            raise HTTPException(403, "Los perfiles demo solo existen en modo demo")
        uid = db.execute(select(Usuario.id).where(Usuario.slug_demo == body.actor_slug_demo)).scalar()
        if uid is None:
            raise HTTPException(404, "Perfil demo desconocido")
        pagador = bloquear_usuario(db, uid)
    elif body.riel == "BELOTAG" and ctx and ctx.alcance == "BELO_APP":
        pagador = bloquear_usuario(db, ctx.usuario.id)
    aporte = registrar_aporte(db, sobre, body.model_dump(), pagador, ahora(db))
    db.commit()
    datos = sobre_json(db, sobre, "aporte", ctx)
    return {
        "aporte": aporte_json(aporte),
        "claim_belotag_token": aporte.claim_belotag_token,
        "ahorro_con_belotag_usd": f(aporte.spread_usd),
        "pagador": usuario_json(pagador) if pagador else None,
        "sobre": datos,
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
        raise HTTPException(403, "Solo quien creó la vaca puede cerrarla")
    if sobre.modo_fondeo != ModoFondeo.VACA or sobre.estado != Estado.FONDEANDO:
        db.commit()
        raise HTTPException(409, "Solo se puede cerrar una vaca que sigue recibiendo aportes")
    completar_vaca(db, sobre, ahora(db), "Cerrada por el Host")
    db.commit()
    return sobre_json(db, sobre, "creador", ctx)


# ───────────────────────── bóveda segura ─────────────────────────


def _sobre_reclamo(db: Session, token: str, lock: bool) -> Sobre:
    sobre, vista = sobre_bloqueado(db, token) if lock else sobre_al_dia(db, token)
    if vista != "reclamo":
        raise HTTPException(404, "Este link no es de un sobre para recibir")
    return sobre


@app.post("/sobres/{token}/otp")
def pedir_otp_sobre(token: str, db: Session = Depends(get_db)):
    """No acepta teléfono del cliente: el SMS va SOLO al celular que fijó el Host."""
    sobre = _sobre_reclamo(db, token, lock=False)
    if sobre.estado in (Estado.CREADO, Estado.FONDEANDO):
        raise HTTPException(409, "Este sobre todavía se está llenando. Te avisaremos por WhatsApp.")
    tel = sobre.destinatario_telefono
    t = ahora(db)
    codigo = emitir_otp(db, tel, sobre.id, guardar_visible=DEMO_MODE)
    enviar_mensaje(
        db, tel, "Belo", Canal.SMS_OTP,
        f"Belo: tu código para abrir el sobre {sobre.codigo_seguridad} es {codigo}. Nadie de Belo te lo pedirá.",
        t, codigo_otp=codigo if DEMO_MODE else None, sobre_token=sobre.token_reclamo,
    )
    db.commit()
    slug = db.execute(select(Usuario.slug_demo).where(Usuario.telefono == tel)).scalar()
    return {"enviado": True, "telefono_mask": enmascarar_telefono(tel), "slug_destino_demo": slug if DEMO_MODE else None}


class VerificarSobreIn(BaseModel):
    codigo: str = Field(min_length=6, max_length=6)
    documento: Optional[str] = Field(default=None, max_length=32)


@app.post("/sobres/{token}/verificar")
def verificar_sobre(token: str, body: VerificarSobreIn, db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=True)
    tel = sobre.destinatario_telefono
    if sobre.destinatario_documento and normalizar_documento(body.documento) != sobre.destinatario_documento:
        db.rollback()
        raise HTTPException(403, "El documento no coincide con el que indicó quien envió el sobre")
    validar_otp(db, tel, sobre.id, body.codigo)
    receptor = db.execute(select(Usuario).where(Usuario.telefono == tel).with_for_update()).scalar_one_or_none()
    t = ahora(db)
    if receptor is None:
        # Portador nuevo: SIN cuenta Belo y SIN bono (saldo_usd = 0). Opera solo sobre su bóveda.
        receptor = Usuario(
            nombre=sobre.destinatario_nombre or "Destinatario", telefono=tel, documento=sobre.destinatario_documento,
            tiene_cuenta_belo=False, pais_iso="CO", moneda_local="COP", riel_preferido="BRE_B",
            identificador_riel=tel.removeprefix("+57"), saldo_usd=CERO, creado_en=t,
        )
        db.add(receptor)
        db.flush()
    if sobre.receptor_usuario_id is None:
        sobre.receptor_usuario_id = receptor.id
    token_sesion = crear_sesion(db, receptor, "PORTADOR_BOVEDA", sobre.id)
    db.commit()
    ctx = Contexto(usuario=receptor, alcance="PORTADOR_BOVEDA", sobre_id_acotado=sobre.id)
    return {"token": token_sesion, "alcance": "PORTADOR_BOVEDA", "usuario": usuario_json(receptor), "sobre": sobre_json(db, sobre, "reclamo", ctx)}


def _receptor_del_sobre(ctx: Contexto, sobre: Sobre) -> None:
    if not es_receptor(ctx, sobre):
        raise HTTPException(403, "Valida el código que llegó al celular del destinatario")


class AceptarIn(BaseModel):
    tramo_id: Optional[int] = None


@app.post("/sobres/{token}/aceptar-tramo")
def aceptar(token: str, body: AceptarIn | None = None, ctx: Contexto = Depends(requiere_sesion), db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=True)
    _receptor_del_sobre(ctx, sobre)
    receptor = bloquear_usuario(db, ctx.usuario.id)
    aceptado = aceptar_tramos(db, sobre, receptor, ahora(db), body.tramo_id if body else None)
    db.commit()
    return {"aceptado_usd": f(aceptado), "sobre": sobre_json(db, sobre, "reclamo", ctx)}


class RetiroIn(BaseModel):
    monto_usd: Decimal = Field(gt=0, le=10000)
    riel_salida: Literal["LLAVE_BRE_B", "PIX", "EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG"]
    destino_detalle: Optional[str] = Field(default=None, max_length=80)


@app.post("/sobres/{token}/retirar")
def retirar(token: str, body: RetiroIn, ctx: Contexto = Depends(requiere_sesion), db: Session = Depends(get_db)):
    sobre = _sobre_reclamo(db, token, lock=True)
    _receptor_del_sobre(ctx, sobre)
    receptor = bloquear_usuario(db, ctx.usuario.id)
    retiro = retirar_de_boveda(db, sobre, receptor, body.monto_usd, body.riel_salida, body.destino_detalle, ahora(db))
    db.commit()
    return {"retiro": retiro_json(retiro, con_pin=True), "usuario": usuario_json(receptor), "sobre": sobre_json(db, sobre, "reclamo", ctx)}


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
            raise HTTPException(403, "Solo el Host del sobre")
    else:
        _receptor_del_sobre(ctx, sobre)
    enviado = configurar_recordatorios(db, sobre, body.actor, body.activo, body.enviar_ahora, ahora(db))
    db.commit()
    return {"enviado": enviado, "sobre": sobre_json(db, sobre, "creador" if body.actor == "HOST" else "reclamo", ctx)}


# ───────────────────────── orquestación del simulador ─────────────────────────


def _metricas(db: Session) -> dict:
    activos = db.execute(select(Sobre).where(Sobre.estado == Estado.ACTIVO)).scalars().all()
    tvl = CERO
    for s_ in activos:
        d = desglose_tramos(tramos_de(db, s_.id))
        tvl += s_.saldo_boveda_usd + d["disponible"] + d["programado"]
    escalar = lambda stmt: db.execute(stmt).scalar() or 0  # noqa: E731
    volumen = escalar(select(func.coalesce(func.sum(Aporte.monto_neto_usd), 0)))
    spread = escalar(select(func.coalesce(func.sum(Aporte.spread_usd), 0)))
    comisiones = escalar(select(func.coalesce(func.sum(RetiroBoveda.comision_usd), 0)))
    retirado = escalar(select(func.coalesce(func.sum(RetiroBoveda.monto_usd_descontado), 0)))
    clawback = escalar(select(func.coalesce(func.sum(Sobre.total_devuelto_host_usd), 0)))
    # Dinero en bóvedas de personas que recibieron por link.
    receptores = db.execute(
        select(Sobre.receptor_usuario_id, func.sum(Sobre.saldo_boveda_usd), func.sum(Sobre.total_retirado_usd))
        .where(Sobre.receptor_usuario_id.is_not(None))
        .group_by(Sobre.receptor_usuario_id)
    ).all()
    guardado = sum((Decimal(r[1] or 0) for r in receptores), CERO)
    llego = sum((Decimal(r[1] or 0) + Decimal(r[2] or 0) for r in receptores), CERO)
    est = db.get(EstadoSistema, 1)
    ingresos = Decimal(spread) + Decimal(comisiones)
    return {
        "volumen_total_usd": f(volumen),
        "tvl_en_bovedas_usd": f(tvl),
        "total_retirado_usd": f(retirado),
        "total_clawback_usd": f(clawback),
        "ingresos_spread_usd": f(spread),
        "ingresos_comisiones_usd": f(comisiones),
        "ingresos_belo_usd": f(ingresos),
        "comision_promedio_pct": float(q(ingresos / Decimal(volumen) * 100)) if volumen else 0.0,
        "receptores_por_link": len(receptores),
        "guardado_por_receptores_usd": f(guardado),
        "llego_a_receptores_usd": f(llego),
        "sobres_activos": len(activos),
        "nuevos_belotags": est.nuevos_belotags_captados if est else 0,
    }


def _mensaje_json(m: MensajeDemo) -> dict:
    return {
        "id": m.id,
        "canal": m.canal,
        "de": m.remitente_slug,
        "para": m.destinatario_slug,
        "remitente_nombre": m.remitente_nombre,
        "texto": m.texto,
        "url_accion": m.url_accion,
        "codigo_otp": m.codigo_otp,
        "sobre_token": m.sobre_token,
        "leido": m.leido,
        "creado_en": iso(m.creado_en),
    }


def _mov_json(m: Movimiento) -> dict:
    return {
        "id": m.id,
        "bolsillo": m.bolsillo,
        "moneda": m.moneda,
        "tipo": m.tipo,
        "monto": f(m.monto),
        "saldo_resultante": f(m.saldo_resultante),
        "descripcion": m.descripcion,
        "sobre_id": m.sobre_id,
        "creado_en": iso(m.creado_en),
    }


def estado_completo(db: Session) -> dict:
    t = ahora(db)
    tokens = tokens_demo(db)
    sobres = db.execute(select(Sobre).order_by(Sobre.id.desc())).scalars().all()
    sobres_json = [sobre_json(db, s, "creador", None, t) for s in sobres]
    perfiles = {}
    for u in db.execute(select(Usuario).where(Usuario.slug_demo.is_not(None)).order_by(Usuario.id)).scalars():
        movs = db.execute(
            select(Movimiento).where(Movimiento.usuario_id == u.id).order_by(Movimiento.id.desc()).limit(8)
        ).scalars().all()
        mensajes = db.execute(
            select(MensajeDemo).where(MensajeDemo.destinatario_telefono == u.telefono).order_by(MensajeDemo.id.desc()).limit(40)
        ).scalars().all()
        enviados = db.execute(
            select(MensajeDemo).where(MensajeDemo.remitente_telefono == u.telefono).order_by(MensajeDemo.id.desc()).limit(60)
        ).scalars().all()
        no_leidos = db.execute(
            select(func.count()).select_from(MensajeDemo).where(MensajeDemo.destinatario_telefono == u.telefono, MensajeDemo.leido.is_(False))
        ).scalar()
        en_bovedas = db.execute(
            select(func.coalesce(func.sum(Sobre.saldo_boveda_usd), 0)).where(Sobre.receptor_usuario_id == u.id)
        ).scalar()
        propios = [s for s in sobres if s.creador_id == u.id]
        reservado = CERO
        for s in propios:
            if s.estado == Estado.FONDEANDO:
                reservado += s.total_recaudado_usd
            elif s.estado == Estado.ACTIVO:
                d = desglose_tramos(tramos_de(db, s.id))
                reservado += d["disponible"] + d["programado"]
        pines = db.execute(
            select(RetiroBoveda).where(RetiroBoveda.usuario_id == u.id, RetiroBoveda.pin_efectivo.is_not(None)).order_by(RetiroBoveda.id.desc())
        ).scalars().all()
        para_mi = [
            {"token_reclamo": s.token_reclamo, "titulo": s.titulo, "estado": s.estado, "remitente": db.get(Usuario, s.creador_id).nombre}
            for s in sobres if s.destinatario_telefono == u.telefono and s.token_reclamo
        ]
        perfiles[u.slug_demo] = {
            **usuario_json(u),
            "token_sesion_demo": tokens.get(u.slug_demo),
            "saldo_en_bovedas_usd": f(en_bovedas),
            "reservado_en_sobres_usd": f(reservado),
            "recuperado_vencidos_usd": f(sum((s.total_devuelto_host_usd for s in propios), CERO)),
            "movimientos": [_mov_json(m) for m in movs],
            "mensajes": [_mensaje_json(m) for m in mensajes],
            "enviados": [_mensaje_json(m) for m in enviados],
            "no_leidos": no_leidos,
            "pines_efectivo": [retiro_json(r, con_pin=True) for r in pines],
            "sobres_para_mi": para_mi,
        }
    return {
        "reloj": info_reloj(db),
        "metricas_belo": _metricas(db),
        "perfiles": perfiles,
        "sobres": sobres_json,
        "ultimo_mensaje_id": db.execute(select(func.coalesce(func.max(MensajeDemo.id), 0))).scalar(),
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
    """Marca leído un mensaje. Con ?hasta=true marca todos los de ese celular hasta ese id."""
    m = db.get(MensajeDemo, mensaje_id)
    if m is None:
        raise HTTPException(404, "Mensaje no encontrado")
    if hasta:
        db.execute(
            update(MensajeDemo)
            .where(MensajeDemo.destinatario_telefono == m.destinatario_telefono, MensajeDemo.id <= mensaje_id)
            .values(leido=True)
        )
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
    return FileResponse(WEB_DIR / "index.html")


@app.get("/s/{token}", include_in_schema=False)
def pagina_reclamar(token: str):
    return FileResponse(WEB_DIR / "reclamar.html")


@app.get("/a/{token}", include_in_schema=False)
def pagina_aportar(token: str):
    return FileResponse(WEB_DIR / "aportar.html")
