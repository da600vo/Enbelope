"""OTP simulado y sesiones con token Bearer."""
import hashlib
import secrets
from datetime import timedelta

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import SESION_TTL_HORAS
from .db import get_db
from .logica import ahora
from .models import Sesion, Usuario


def sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def generar_codigo() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def crear_sesion(db: Session, usuario: Usuario) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Sesion(token_hash=sha256(token), usuario_id=usuario.id, expira_en=ahora() + timedelta(hours=SESION_TTL_HORAS)))
    return token


def _usuario_de_token(db: Session, authorization: str | None) -> Usuario | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    sesion = db.get(Sesion, sha256(token))
    if not sesion or sesion.expira_en < ahora():
        return None
    return db.get(Usuario, sesion.usuario_id)


def usuario_actual(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Usuario:
    usuario = _usuario_de_token(db, authorization)
    if not usuario:
        raise HTTPException(401, "Inicia sesión para continuar")
    return usuario


def usuario_opcional(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Usuario | None:
    return _usuario_de_token(db, authorization)


def enmascarar(valor: str, visibles: int = 3) -> str:
    return "•" * max(0, len(valor) - visibles) + valor[-visibles:]


def normalizar_documento(doc: str) -> str:
    return "".join(c for c in doc.upper() if c.isalnum())


def normalizar_telefono(tel: str) -> str:
    tel = tel.strip()
    return ("+" if tel.startswith("+") else "") + "".join(c for c in tel if c.isdigit())
