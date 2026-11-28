"""Sobre Belo — API (FastAPI).

Endpoints del plan:
    POST /auth/otp                 pedir código (SMS simulado)
    POST /auth/verificar           validar código → crea la cuenta si es nueva → token
    POST /sobres                   crear sobre simple o vaca
    GET  /sobres/{id}              ver un sobre (id = token del link de reclamo o de aportes)
    POST /sobres/{id}/aportes      aportar a una vaca, sin cuenta Belo
    POST /sobres/{id}/cerrar       el creador cierra la vaca → LISTO
    POST /sobres/{id}/reclamar     el destinatario acepta el dinero
    GET  /tasas                    tasas simuladas contra USDT

Endpoints de apoyo para la página: /me, /me/sobres, /me/movimientos, /notificaciones,
y en modo demo /demo/sobres/{id}/vencer.
"""
import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import rates
from .auth import (
    crear_sesion,
    enmascarar,
    generar_codigo,
    normalizar_documento,
    normalizar_telefono,
    sha256,
    usuario_actual,
    usuario_opcional,
)
from .config import (
    BONO_BIENVENIDA_USD,
    CORS_ORIGINS,
    DEMO_MODE,
    OTP_MAX_INTENTOS,
    OTP_TTL_MIN,
    VENCIMIENTO_INTERVALO_SEG,
    WEB_DIR,
)
from .db import SessionLocal, engine, get_db
from .logica import (
    ahora,
    bloquear_usuario,
    cambiar_estado,
    mover_saldo,
    nombre_sobre,
    notificar,
    nuevo_token,
    registrar_creacion,
    vencer_pendientes,
    vencer_si_corresponde,
)
from .models import Aporte, Base, Estado, Movimiento, Notificacion, Otp, Sobre, Usuario

log = logging.getLogger("sobre-belo")
CENT = Decimal("0.01")


# ───────────────────────── arranque y tarea de vencimientos ─────────────────────────


async def _loop_vencimientos():
    def tick():
        with SessionLocal() as db:
            return vencer_pendientes(db)

    while True:
        try:
            n = await asyncio.to_thread(tick)
            if n:
                log.info("Sobres vencidos y devueltos: %s", n)
        except Exception:  # noqa: BLE001 — el loop nunca debe morir
            log.exception("Error revisando vencimientos")
        await asyncio.sleep(VENCIMIENTO_INTERVALO_SEG)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    tarea = asyncio.create_task(_loop_vencimientos())
    yield
    tarea.cancel()


app = FastAPI(title="Sobre Belo API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ───────────────────────── helpers de serialización ─────────────────────────


def usd(x: Optional[Decimal]) -> Optional[float]:
    return None if x is None else float(x)


def usuario_json(u: Usuario) -> dict:
    return {
        "id": u.id,
        "nombre": u.nombre,
        "documento": u.documento,
        "telefono": u.telefono,
        "saldo_usd": usd(u.saldo_usd),
    }


def aporte_json(a: Aporte) -> dict:
    return {
        "nombre": a.nombre,
        "metodo": a.metodo,
        "moneda": a.moneda,
        "monto_local": float(a.monto_local),
        "tasa": float(a.tasa),
        "monto_usd": usd(a.monto_usd),
        "referencia": a.referencia,
        "creado_en": a.creado_en.isoformat() if a.creado_en else None,
    }


def sobre_json(db: Session, s: Sobre, vista: Literal["creador", "reclamo", "aporte"]) -> dict:
    creador = db.get(Usuario, s.creador_id)
    data = {
        "tipo": s.tipo,
        "estado": s.estado,
        "titulo": s.titulo,
        "mensaje": s.mensaje,
        "creador_nombre": creador.nombre if creador else "",
        "total_usd": usd(s.total_usd),
        "meta_usd": usd(s.meta_usd),
        "acepta_aportes": s.acepta_aportes,
        "vence_en": s.vence_en.isoformat(),
        "creado_en": s.creado_en.isoformat() if s.creado_en else None,
        "vista": vista,
    }
    if s.tipo == "vaca":
        aportes = db.scalars(select(Aporte).where(Aporte.sobre_id == s.id).order_by(Aporte.id)).all()
        data["aportes"] = [aporte_json(a) for a in aportes]
    if vista in ("creador", "reclamo"):
        data["requiere_documento"] = s.destinatario_documento is not None
        data["destinatario_mask"] = enmascarar(s.destinatario_documento) if s.destinatario_documento else None
        data["reclamado_en"] = s.reclamado_en.isoformat() if s.reclamado_en else None
        if s.reclamado_por_id:
            r = db.get(Usuario, s.reclamado_por_id)
            data["reclamado_por"] = r.nombre if r else None
    if vista == "creador":
        data["id"] = s.id
        data["token_reclamo"] = s.token_reclamo
        data["token_aporte"] = s.token_aporte
        data["destinatario_documento"] = s.destinatario_documento
    return data


def buscar_sobre(db: Session, token: str, lock: bool = False) -> tuple[Sobre, str]:
    """El {id} de las rutas es el token de un link. Devuelve el sobre y por cuál link se llegó."""
    q = select(Sobre).where(or_(Sobre.token_reclamo == token, Sobre.token_aporte == token))
    if lock:
        q = q.with_for_update()
    sobre = db.execute(q).scalar_one_or_none()
    if not sobre:
        raise HTTPException(404, "Este link no existe o fue mal copiado")
    return sobre, ("reclamo" if sobre.token_reclamo == token else "aporte")


def _cent(x: Decimal) -> Decimal:
    return x.quantize(CENT)


# ───────────────────────── auth ─────────────────────────


class OtpIn(BaseModel):
    documento: str = Field(min_length=4, max_length=32)
    telefono: Optional[str] = Field(default=None, max_length=32)


@app.post("/auth/otp")
def pedir_otp(body: OtpIn, db: Session = Depends(get_db)):
    """Si el documento ya tiene cuenta, el código va a su teléfono registrado.
    Si es nuevo, hace falta el teléfono: sin él respondemos `nuevo: true, enviado: false`."""
    documento = normalizar_documento(body.documento)
    if len(documento) < 4:
        raise HTTPException(422, "Documento inválido")
    usuario = db.scalar(select(Usuario).where(Usuario.documento == documento))
    if usuario:
        telefono = usuario.telefono
    elif body.telefono and len(normalizar_telefono(body.telefono)) >= 7:
        telefono = normalizar_telefono(body.telefono)
    else:
        return {"nuevo": True, "enviado": False}

    codigo = generar_codigo()
    db.add(
        Otp(
            documento=documento,
            telefono=telefono,
            codigo_hash=sha256(codigo),
            expira_en=ahora() + timedelta(minutes=OTP_TTL_MIN),
        )
    )
    db.commit()
    resp = {"nuevo": usuario is None, "enviado": True, "telefono_mask": enmascarar(telefono, 4)}
    if DEMO_MODE:
        resp["codigo_demo"] = codigo  # SMS simulado
    return resp


class VerificarIn(BaseModel):
    documento: str = Field(min_length=4, max_length=32)
    codigo: str = Field(min_length=6, max_length=6)
    nombre: Optional[str] = Field(default=None, max_length=80)
    # "registro": alta normal (bono de bienvenida). "reclamo": llega desde el link de un sobre (arranca en 0).
    contexto: Literal["registro", "reclamo"] = "registro"


@app.post("/auth/verificar")
def verificar_otp(body: VerificarIn, db: Session = Depends(get_db)):
    documento = normalizar_documento(body.documento)
    otp = db.scalar(
        select(Otp)
        .where(Otp.documento == documento, Otp.usado.is_(False), Otp.expira_en > ahora())
        .order_by(Otp.id.desc())
        .with_for_update()
    )
    if not otp:
        raise HTTPException(400, "El código venció. Pide uno nuevo.")
    if otp.intentos >= OTP_MAX_INTENTOS:
        raise HTTPException(429, "Demasiados intentos. Pide un código nuevo.")
    if otp.codigo_hash != sha256(body.codigo.strip()):
        otp.intentos += 1
        db.commit()
        raise HTTPException(400, "Código incorrecto")
    otp.usado = True

    usuario = db.scalar(select(Usuario).where(Usuario.documento == documento))
    nuevo = usuario is None
    if nuevo:
        nombre = (body.nombre or "").strip()
        if not nombre:
            raise HTTPException(422, "Falta tu nombre para crear la cuenta")
        usuario = Usuario(documento=documento, telefono=otp.telefono, nombre=nombre, saldo_usd=Decimal("0"))
        db.add(usuario)
        db.flush()
        if body.contexto == "registro" and BONO_BIENVENIDA_USD > 0:
            mover_saldo(db, usuario, BONO_BIENVENIDA_USD, "bono_bienvenida", "Saldo inicial de la cuenta (simulado)")

    token = crear_sesion(db, usuario)
    db.commit()
    return {"token": token, "nuevo": nuevo, "usuario": usuario_json(usuario)}


# ───────────────────────── usuario ─────────────────────────


@app.get("/me")
def me(usuario: Usuario = Depends(usuario_actual)):
    return usuario_json(usuario)


@app.get("/me/sobres")
def mis_sobres(usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    sobres = db.scalars(select(Sobre).where(Sobre.creador_id == usuario.id).order_by(Sobre.id.desc())).all()
    return [sobre_json(db, s, "creador") for s in sobres]


@app.get("/me/movimientos")
def mis_movimientos(usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    movs = db.scalars(
        select(Movimiento).where(Movimiento.usuario_id == usuario.id).order_by(Movimiento.id.desc()).limit(50)
    ).all()
    return [
        {
            "tipo": m.tipo,
            "monto_usd": usd(m.monto_usd),
            "saldo_resultante_usd": usd(m.saldo_resultante_usd),
            "descripcion": m.descripcion,
            "creado_en": m.creado_en.isoformat(),
        }
        for m in movs
    ]


@app.get("/notificaciones")
def notificaciones(desde: int = 0, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    """La página hace polling con `desde` = último id visto."""
    notis = db.scalars(
        select(Notificacion)
        .where(Notificacion.usuario_id == usuario.id, Notificacion.id > desde)
        .order_by(Notificacion.id)
        .limit(50)
    ).all()
    return [{"id": n.id, "mensaje": n.mensaje, "creado_en": n.creado_en.isoformat()} for n in notis]


# ───────────────────────── sobres ─────────────────────────


class SobreIn(BaseModel):
    tipo: Literal["simple", "vaca"]
    titulo: str = Field(default="", max_length=80)
    mensaje: Optional[str] = Field(default=None, max_length=280)
    monto_inicial_usd: Decimal = Field(default=Decimal("0"), ge=0, le=1_000_000)
    meta_usd: Optional[Decimal] = Field(default=None, gt=0, le=1_000_000)
    destinatario_documento: Optional[str] = Field(default=None, max_length=32)
    vence_en_minutos: int = Field(default=60 * 24 * 7, ge=1, le=60 * 24 * 30)

    @field_validator("destinatario_documento")
    @classmethod
    def _doc(cls, v):
        if v is None or not v.strip():
            return None
        v = normalizar_documento(v)
        if len(v) < 4:
            raise ValueError("Documento del destinatario inválido")
        return v


@app.post("/sobres", status_code=201)
def crear_sobre(body: SobreIn, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    monto = _cent(body.monto_inicial_usd)
    if body.tipo == "simple" and monto <= 0:
        raise HTTPException(422, "Un sobre simple necesita un monto mayor a 0")
    if body.tipo == "vaca" and not body.meta_usd:
        raise HTTPException(422, "Una vaca necesita una meta")
    if body.destinatario_documento and body.destinatario_documento == usuario.documento:
        raise HTTPException(422, "No puedes enviarte un sobre a ti mismo")

    creador = bloquear_usuario(db, usuario.id)
    if creador.saldo_usd < monto:
        raise HTTPException(400, f"Saldo insuficiente: tienes USD {creador.saldo_usd}")

    sobre = Sobre(
        tipo=body.tipo,
        estado=Estado.CREADO,
        creador_id=creador.id,
        titulo=body.titulo.strip(),
        mensaje=(body.mensaje or "").strip() or None,
        meta_usd=_cent(body.meta_usd) if body.tipo == "vaca" else None,
        total_usd=monto,
        destinatario_documento=body.destinatario_documento,
        token_reclamo=nuevo_token(),
        token_aporte=nuevo_token() if body.tipo == "vaca" else None,
        acepta_aportes=body.tipo == "vaca",
        vence_en=ahora() + timedelta(minutes=body.vence_en_minutos),
    )
    db.add(sobre)
    db.flush()
    registrar_creacion(db, sobre)

    # "Reservar/retirar monto sobre": la plata sale del saldo del creador al crear.
    if monto > 0:
        mover_saldo(db, creador, -monto, "sobre_creado", f"Reservado para {nombre_sobre(sobre)}", sobre.id)
    if body.tipo == "vaca" and monto > 0:
        db.add(
            Aporte(
                sobre_id=sobre.id,
                usuario_id=creador.id,
                nombre=creador.nombre,
                metodo="Saldo Belo",
                moneda="USD",
                monto_local=monto,
                tasa=Decimal("1"),
                monto_usd=monto,
                referencia="BELO-" + secrets.token_hex(3).upper(),
            )
        )

    if body.tipo == "simple":
        cambiar_estado(db, sobre, Estado.LISTO, "Monto reservado; listo para reclamar")
    else:
        cambiar_estado(db, sobre, Estado.RECIBIENDO_APORTES, "Link de aportes activo")
        if sobre.total_usd >= sobre.meta_usd:
            cambiar_estado(db, sobre, Estado.LISTO, "Meta alcanzada con el aporte inicial")

    db.commit()
    return sobre_json(db, sobre, "creador")


@app.get("/sobres/{token}")
def ver_sobre(token: str, usuario: Optional[Usuario] = Depends(usuario_opcional), db: Session = Depends(get_db)):
    sobre, via = buscar_sobre(db, token, lock=True)
    if vencer_si_corresponde(db, sobre):
        db.commit()
    else:
        db.rollback()  # libera el lock
    vista = "creador" if usuario and usuario.id == sobre.creador_id else via
    return sobre_json(db, sobre, vista)


class AporteIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    moneda: str = Field(min_length=3, max_length=4)
    metodo: str = Field(min_length=1, max_length=40)
    monto_local: Decimal = Field(gt=0, le=Decimal("100000000000"))


@app.post("/sobres/{token}/aportes", status_code=201)
def aportar(token: str, body: AporteIn, db: Session = Depends(get_db)):
    """Pago simulado por riel local. No requiere cuenta Belo."""
    sobre, via = buscar_sobre(db, token, lock=True)
    if via != "aporte":
        raise HTTPException(403, "Para aportar usa el link de aportes de la vaca")
    if vencer_si_corresponde(db, sobre):
        db.commit()
        raise HTTPException(409, "Esta vaca ya venció")
    if not sobre.acepta_aportes or sobre.estado not in (Estado.RECIBIENDO_APORTES, Estado.LISTO):
        raise HTTPException(409, "Esta vaca ya no recibe aportes")

    moneda = body.moneda.upper()
    if moneda not in rates.MONEDAS:
        raise HTTPException(422, "Moneda no soportada")
    if body.metodo not in rates.MONEDAS[moneda][3]:
        raise HTTPException(422, f"{body.metodo} no está disponible para {moneda}")

    monto_local = _cent(body.monto_local)
    tasa = rates.tasa(moneda)  # la tasa la fija el servidor en el momento del pago
    monto_usd = rates.a_usd(monto_local, tasa)
    if monto_usd < CENT:
        raise HTTPException(422, "El aporte es menor a USD 0.01")

    aporte = Aporte(
        sobre_id=sobre.id,
        nombre=body.nombre.strip(),
        metodo=body.metodo,
        moneda=moneda,
        monto_local=monto_local,
        tasa=tasa,
        monto_usd=monto_usd,
        referencia="SIM-" + secrets.token_hex(4).upper(),
    )
    db.add(aporte)
    sobre.total_usd += monto_usd
    notificar(
        db,
        sobre.creador_id,
        f"💸 {aporte.nombre} aportó USD {monto_usd} ({monto_local:,.2f} {moneda} vía {body.metodo}) a {nombre_sobre(sobre)}",
        sobre.id,
    )
    if sobre.estado == Estado.RECIBIENDO_APORTES and sobre.total_usd >= sobre.meta_usd:
        cambiar_estado(db, sobre, Estado.LISTO, f"Meta alcanzada con el aporte de {aporte.nombre}")
        notificar(
            db,
            sobre.creador_id,
            f"🎯 ¡{nombre_sobre(sobre).capitalize()} llegó a la meta de USD {sobre.meta_usd}! Ya puedes compartir el link para recibir.",
            sobre.id,
        )
    db.commit()
    return {"aporte": aporte_json(aporte), "sobre": sobre_json(db, sobre, "aporte")}


@app.post("/sobres/{token}/cerrar")
def cerrar_vaca(token: str, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    """El creador deja de recibir aportes. Si no llegó a la meta, igual pasa a LISTO con lo que haya."""
    sobre, _ = buscar_sobre(db, token, lock=True)
    if sobre.creador_id != usuario.id:
        raise HTTPException(403, "Solo quien creó la vaca puede cerrarla")
    if sobre.tipo != "vaca":
        raise HTTPException(409, "Solo las vacas se cierran")
    if vencer_si_corresponde(db, sobre):
        db.commit()
        raise HTTPException(409, "Esta vaca ya venció")
    if sobre.estado == Estado.RECIBIENDO_APORTES:
        if sobre.total_usd <= 0:
            raise HTTPException(409, "La vaca está vacía; espera al menos un aporte")
        cambiar_estado(db, sobre, Estado.LISTO, "Cerrada por el creador antes de la meta")
    elif sobre.estado != Estado.LISTO:
        raise HTTPException(409, f"No se puede cerrar una vaca en estado {sobre.estado}")
    sobre.acepta_aportes = False
    db.commit()
    return sobre_json(db, sobre, "creador")


@app.post("/sobres/{token}/reclamar")
def reclamar(token: str, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    sobre, via = buscar_sobre(db, token, lock=True)
    if via != "reclamo":
        raise HTTPException(403, "Este es el link de aportes; para recibir hace falta el link del sobre")
    if vencer_si_corresponde(db, sobre):
        db.commit()
        raise HTTPException(409, "Este sobre venció y el dinero volvió a quien lo envió")
    if sobre.estado == Estado.RECLAMADO:
        raise HTTPException(409, "Este sobre ya fue reclamado")
    if sobre.estado != Estado.LISTO:
        raise HTTPException(409, "Este sobre todavía se está llenando")
    if sobre.creador_id == usuario.id:
        raise HTTPException(403, "No puedes reclamar tu propio sobre")
    if sobre.destinatario_documento and sobre.destinatario_documento != usuario.documento:
        raise HTTPException(403, "Este sobre es para otra persona (el documento no coincide)")

    monto = sobre.total_usd
    receptor = bloquear_usuario(db, usuario.id)
    creador = db.get(Usuario, sobre.creador_id)
    mover_saldo(db, receptor, monto, "sobre_recibido", f"Sobre de {creador.nombre}", sobre.id)
    sobre.reclamado_por_id = receptor.id
    sobre.reclamado_en = ahora()
    sobre.acepta_aportes = False
    cambiar_estado(db, sobre, Estado.RECLAMADO, f"Reclamado por {receptor.nombre}")
    notificar(db, sobre.creador_id, f"✅ {receptor.nombre} recibió {nombre_sobre(sobre)}: USD {monto}", sobre.id)
    db.commit()
    return {"monto_usd": usd(monto), "usuario": usuario_json(receptor), "sobre": sobre_json(db, sobre, "reclamo")}


@app.get("/tasas")
def tasas():
    return rates.todas()


# ───────────────────────── solo demo ─────────────────────────


if DEMO_MODE:

    @app.post("/demo/sobres/{token}/vencer")
    def forzar_vencimiento(token: str, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
        """Adelanta el vencimiento para mostrar VENCIDO → DEVUELTO sin esperar."""
        sobre, _ = buscar_sobre(db, token, lock=True)
        if sobre.creador_id != usuario.id:
            raise HTTPException(403, "Solo el creador")
        if sobre.estado not in Estado.ACTIVOS:
            raise HTTPException(409, f"El sobre ya está en {sobre.estado}")
        sobre.vence_en = ahora()
        vencer_si_corresponde(db, sobre)
        db.commit()
        return sobre_json(db, sobre, "creador")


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
