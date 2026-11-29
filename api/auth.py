"""OTP simulado y sesiones Bearer con alcance.

Dos tipos de sesión, que nunca se mezclan:
- BELO_APP: usuario con cuenta Belo ($belotag). Crea sobres, aporta con $belotag.
- PORTADOR_BOVEDA: quien abrió /s/{token} y validó el OTP que llegó al celular fijado por el Host.
  Solo sirve para ESE sobre (sobre_id_acotado) y nunca recibe bono: opera sobre la bóveda.
"""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import OTP_MAX_INTENTOS, OTP_TTL_MIN, SESION_PORTADOR_MIN, SESION_TTL_HORAS
from .db import get_db
from .logica import ahora
from .models import Otp, Sesion, Usuario


def sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def generar_codigo() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def normalizar_telefono(tel: str | None) -> str | None:
    if not tel:
        return None
    tel = tel.strip()
    digitos = "".join(c for c in tel if c.isdigit())
    if not digitos:
        return None
    if tel.startswith("+"):
        return "+" + digitos
    if len(digitos) == 10 and digitos.startswith("3"):  # celular colombiano sin indicativo
        return "+57" + digitos
    return "+" + digitos


def normalizar_documento(doc: str | None) -> str | None:
    if not doc:
        return None
    limpio = "".join(c for c in doc.upper() if c.isalnum())
    return limpio or None


def enmascarar_telefono(tel: str) -> str:
    return "••" + tel[-4:]


# ───────────────────────── OTP ─────────────────────────


def emitir_otp(db: Session, telefono: str, sobre_id: int | None, guardar_visible: bool) -> str:
    """Crea un OTP para `telefono`. Invalida los anteriores pendientes del mismo destino."""
    t = ahora(db)
    for viejo in db.execute(
        select(Otp).where(Otp.telefono == telefono, Otp.sobre_id == sobre_id, Otp.usado.is_(False))
    ).scalars():
        viejo.usado = True
    codigo = generar_codigo()
    db.add(
        Otp(
            telefono=telefono,
            sobre_id=sobre_id,
            codigo_hash=sha256(codigo),
            codigo_visible_demo=codigo if guardar_visible else None,
            expira_en=t + timedelta(minutes=OTP_TTL_MIN),
            creado_en=t,
        )
    )
    return codigo


def validar_otp(db: Session, telefono: str, sobre_id: int | None, codigo: str) -> None:
    t = ahora(db)
    otp = db.execute(
        select(Otp)
        .where(Otp.telefono == telefono, Otp.sobre_id == sobre_id, Otp.usado.is_(False))
        .order_by(Otp.id.desc())
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()
    if otp is None or otp.expira_en < t:
        raise HTTPException(400, "El código venció o no existe. Pide uno nuevo.")
    if otp.intentos >= OTP_MAX_INTENTOS:
        otp.usado = True
        db.commit()
        raise HTTPException(429, "Demasiados intentos. Pide un código nuevo.")
    if sha256((codigo or "").strip()) != otp.codigo_hash:
        otp.intentos += 1
        db.commit()
        raise HTTPException(400, "Código incorrecto")
    otp.usado = True


# ───────────────────────── sesiones ─────────────────────────


def crear_sesion(db: Session, usuario: Usuario, alcance: str, sobre_id: int | None = None, nivel: int | None = None) -> str:
    """BELO_APP dura días y entra con nivel 2; PORTADOR_BOVEDA dura 15 minutos y empieza en nivel 1 (solo código SMS)."""
    if alcance == "BELO_APP" and not usuario.tiene_cuenta_belo:
        raise HTTPException(403, "Esta persona no tiene cuenta Belo")
    token = secrets.token_urlsafe(32)
    duracion = timedelta(minutes=SESION_PORTADOR_MIN) if alcance == "PORTADOR_BOVEDA" else timedelta(hours=SESION_TTL_HORAS)
    db.add(
        Sesion(
            token_hash=sha256(token),
            usuario_id=usuario.id,
            alcance=alcance,
            sobre_id_acotado=sobre_id,
            nivel=nivel if nivel is not None else (2 if alcance == "BELO_APP" else 1),
            expira_en=ahora(db) + duracion,
        )
    )
    return token


def sesion_valida(db: Session, token: str | None) -> bool:
    if not token:
        return False
    s = db.get(Sesion, sha256(token))
    return bool(s and s.expira_en > ahora(db))


@dataclass
class Contexto:
    usuario: Usuario
    alcance: str
    sobre_id_acotado: int | None
    nivel: int = 2
    sesion: Sesion | None = None


def _contexto(db: Session, authorization: str | None) -> Contexto | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    sesion = db.get(Sesion, sha256(token))
    if not sesion or sesion.expira_en < ahora(db):
        return None
    usuario = db.get(Usuario, sesion.usuario_id)
    if usuario is None:
        return None
    return Contexto(usuario=usuario, alcance=sesion.alcance, sobre_id_acotado=sesion.sobre_id_acotado, nivel=sesion.nivel, sesion=sesion)


def contexto_opcional(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Contexto | None:
    return _contexto(db, authorization)


def requiere_belo_app(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Contexto:
    ctx = _contexto(db, authorization)
    if ctx is None:
        raise HTTPException(401, "Inicia sesión con tu cuenta Belo")
    if ctx.alcance != "BELO_APP" or not ctx.usuario.tiene_cuenta_belo:
        raise HTTPException(403, "Esta acción requiere una cuenta Belo")
    return ctx


def requiere_sesion(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Contexto:
    ctx = _contexto(db, authorization)
    if ctx is None:
        raise HTTPException(401, "Valida tu código para continuar")
    return ctx
