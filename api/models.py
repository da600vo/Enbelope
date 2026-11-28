"""Modelo de datos. Todo el dinero se guarda en USD (dólares digitales / USDT simulado)."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

USD = Numeric(18, 2)


class Base(DeclarativeBase):
    pass


class Estado:
    CREADO = "CREADO"
    RECIBIENDO_APORTES = "RECIBIENDO_APORTES"
    LISTO = "LISTO"
    RECLAMADO = "RECLAMADO"
    VENCIDO = "VENCIDO"
    DEVUELTO = "DEVUELTO"

    TODOS = (CREADO, RECIBIENDO_APORTES, LISTO, RECLAMADO, VENCIDO, DEVUELTO)
    ACTIVOS = (CREADO, RECIBIENDO_APORTES, LISTO)  # pueden vencer


def _in(col: str, values) -> str:
    return f"{col} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    documento: Mapped[str] = mapped_column(String(32), unique=True)
    telefono: Mapped[str] = mapped_column(String(32))
    nombre: Mapped[str] = mapped_column(String(80))
    saldo_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint("saldo_usd >= 0", name="saldo_no_negativo"),)


class Otp(Base):
    __tablename__ = "otps"

    id: Mapped[int] = mapped_column(primary_key=True)
    documento: Mapped[str] = mapped_column(String(32), index=True)
    telefono: Mapped[str] = mapped_column(String(32))
    codigo_hash: Mapped[str] = mapped_column(String(64))
    expira_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    intentos: Mapped[int] = mapped_column(Integer, default=0)
    usado: Mapped[bool] = mapped_column(Boolean, default=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Sesion(Base):
    __tablename__ = "sesiones"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    expira_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Sobre(Base):
    __tablename__ = "sobres"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(10))  # simple | vaca
    estado: Mapped[str] = mapped_column(String(24), default=Estado.CREADO)
    creador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    titulo: Mapped[str] = mapped_column(String(80), default="")
    mensaje: Mapped[Optional[str]] = mapped_column(String(280))
    meta_usd: Mapped[Optional[Decimal]] = mapped_column(USD)
    total_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"))
    # Si se define, solo la persona con este documento puede reclamar.
    destinatario_documento: Mapped[Optional[str]] = mapped_column(String(32))
    # Dos links distintos: el de reclamar NO se puede deducir del de aportes.
    token_reclamo: Mapped[str] = mapped_column(String(32), unique=True)
    token_aporte: Mapped[Optional[str]] = mapped_column(String(32), unique=True)
    acepta_aportes: Mapped[bool] = mapped_column(Boolean, default=False)
    reclamado_por_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    reclamado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    vence_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("tipo IN ('simple', 'vaca')", name="tipo_valido"),
        CheckConstraint(_in("estado", Estado.TODOS), name="estado_valido"),
        CheckConstraint("total_usd >= 0", name="total_no_negativo"),
        CheckConstraint("tipo = 'simple' OR meta_usd > 0", name="vaca_con_meta"),
        Index("ix_sobres_vencimiento", "estado", "vence_en"),
        Index("ix_sobres_creador", "creador_id"),
    )


class Aporte(Base):
    __tablename__ = "aportes"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))  # null = sin cuenta Belo
    nombre: Mapped[str] = mapped_column(String(80))
    metodo: Mapped[str] = mapped_column(String(40))
    moneda: Mapped[str] = mapped_column(String(4))
    monto_local: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    tasa: Mapped[Decimal] = mapped_column(Numeric(20, 6))  # unidades de moneda local por 1 USDT
    monto_usd: Mapped[Decimal] = mapped_column(USD)
    referencia: Mapped[str] = mapped_column(String(24))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Movimiento(Base):
    """Libro contable: cada cambio de saldo de un usuario queda registrado aquí."""

    __tablename__ = "movimientos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    sobre_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sobres.id"))
    tipo: Mapped[str] = mapped_column(String(24))  # bono_bienvenida | sobre_creado | sobre_recibido | devolucion
    monto_usd: Mapped[Decimal] = mapped_column(USD)  # con signo
    saldo_resultante_usd: Mapped[Decimal] = mapped_column(USD)
    descripcion: Mapped[str] = mapped_column(String(200), default="")
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EventoSobre(Base):
    """Historial de la máquina de estados de cada sobre."""

    __tablename__ = "eventos_sobre"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True)
    estado_anterior: Mapped[Optional[str]] = mapped_column(String(24))
    estado_nuevo: Mapped[str] = mapped_column(String(24))
    detalle: Mapped[str] = mapped_column(String(200), default="")
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notificacion(Base):
    __tablename__ = "notificaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    sobre_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sobres.id"))
    mensaje: Mapped[str] = mapped_column(String(240))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
