"""Modelo de datos (11 tablas). Todo el dinero dentro de Belo vive en USD₮ (dólares digitales simulados);
los bolsillos locales (COP / BRL / efectivo) de los contactos externos existen para cerrar la contabilidad."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

USD = Numeric(14, 2)
LOCAL = Numeric(16, 2)
TASA = Numeric(16, 6)


class Base(DeclarativeBase):
    pass


def _in(col: str, values) -> str:
    return f"{col} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


# ───────────────────────── constantes de dominio ─────────────────────────


class ModoFondeo:
    INDIVIDUAL = "INDIVIDUAL"
    VACA = "VACA"
    TODOS = (INDIVIDUAL, VACA)


class Destino:
    COBRO_HOST = "COBRO_HOST"
    BOVEDA_RECEPTOR = "BOVEDA_RECEPTOR"
    TODOS = (COBRO_HOST, BOVEDA_RECEPTOR)


class Entrega:
    INMEDIATO = "INMEDIATO"
    SEMANAL = "SEMANAL"
    TODOS = (INMEDIATO, SEMANAL)


class Estado:
    CREADO = "CREADO"
    FONDEANDO = "FONDEANDO"
    ACTIVO = "ACTIVO"
    LIQUIDADO = "LIQUIDADO"
    DEVUELTO_TOTAL = "DEVUELTO_TOTAL"
    FINALIZADO = "FINALIZADO"
    TODOS = (CREADO, FONDEANDO, ACTIVO, LIQUIDADO, DEVUELTO_TOTAL, FINALIZADO)


class EstadoTramo:
    PROGRAMADO = "PROGRAMADO"  # todavía bloqueado: el remitente aún puede cancelarlo (si el sobre es cancelable)
    LIBERADO = "LIBERADO"  # ya es del destinatario: vive en su bóveda y no vence
    DEVUELTO = "DEVUELTO"  # cancelado antes de liberarse: volvió a quienes aportaron
    TODOS = (PROGRAMADO, LIBERADO, DEVUELTO)


class Bolsillo:
    BELO_USD = "BELO_USD"
    LOCAL_FIAT = "LOCAL_FIAT"
    BOVEDA_LINK = "BOVEDA_LINK"
    EFECTIVO_COP = "EFECTIVO_COP"
    TODOS = (BELO_USD, LOCAL_FIAT, BOVEDA_LINK, EFECTIVO_COP)


class Canal:
    WHATSAPP = "WHATSAPP"
    SMS_OTP = "SMS_OTP"
    BELO_PUSH = "BELO_PUSH"
    BANCO_PUSH = "BANCO_PUSH"
    TODOS = (WHATSAPP, SMS_OTP, BELO_PUSH, BANCO_PUSH)


RIELES_APORTE = ("BELOTAG", "BRE_B", "PIX", "TRANSF_ARS", "SEPA_EUR", "SPEI_MXN", "TRANSF_CLP", "TRANSF_PEN", "TRANSF_BOB")
REPARTOS = ("EQUITATIVO", "PORCENTAJE", "MONTO", "ABIERTO")
TIPOS_REUNION = ("SOLICITAR", "DIVIDIR")
RIELES_SALIDA = ("LLAVE_BRE_B", "PIX", "EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG")
ALCANCES = ("BELO_APP", "PORTADOR_BOVEDA")


# ───────────────────────── tablas ─────────────────────────


class EstadoSistema(Base):
    """Fila única (id=1): reloj virtual global y telemetría para el sponsor."""

    __tablename__ = "estado_sistema"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reloj_offset_segundos: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    nuevos_belotags_captados: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    actualizado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug_demo: Mapped[Optional[str]] = mapped_column(String(32), unique=True)
    nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    telefono: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    documento: Mapped[Optional[str]] = mapped_column(String(32), unique=True)
    tiene_cuenta_belo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    belotag: Mapped[Optional[str]] = mapped_column(String(40), unique=True)
    pais_iso: Mapped[str] = mapped_column(String(2), default="CO", nullable=False)
    moneda_local: Mapped[str] = mapped_column(String(4), default="COP", nullable=False)
    riel_preferido: Mapped[str] = mapped_column(String(24), default="BRE_B", nullable=False)
    identificador_riel: Mapped[Optional[str]] = mapped_column(String(64))
    nombres: Mapped[Optional[str]] = mapped_column(String(60))
    apellidos: Mapped[Optional[str]] = mapped_column(String(60))
    tipo_documento: Mapped[str] = mapped_column(String(12), default="CC", nullable=False)
    correo: Mapped[Optional[str]] = mapped_column(String(80))
    perfil_verificado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    saldo_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    saldo_local: Mapped[Decimal] = mapped_column(LOCAL, default=Decimal("0"), nullable=False)
    saldo_efectivo_cop: Mapped[Decimal] = mapped_column(LOCAL, default=Decimal("0"), nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("saldo_usd >= 0", name="usuario_saldo_usd_no_negativo"),
        CheckConstraint("saldo_local >= 0", name="usuario_saldo_local_no_negativo"),
        CheckConstraint("saldo_efectivo_cop >= 0", name="usuario_efectivo_no_negativo"),
        CheckConstraint("NOT tiene_cuenta_belo OR belotag IS NOT NULL", name="belo_con_belotag"),
    )


class Sobre(Base):
    __tablename__ = "sobres"

    id: Mapped[int] = mapped_column(primary_key=True)
    creador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    modo_fondeo: Mapped[str] = mapped_column(String(16), nullable=False)
    destino_fondos: Mapped[str] = mapped_column(String(20), nullable=False)
    modo_entrega: Mapped[str] = mapped_column(String(16), default=Entrega.INMEDIATO, nullable=False)
    estado: Mapped[str] = mapped_column(String(24), default=Estado.CREADO, nullable=False)
    titulo: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    mensaje: Mapped[Optional[str]] = mapped_column(String(280))
    codigo_seguridad: Mapped[str] = mapped_column(String(24), nullable=False)
    meta_usd: Mapped[Optional[Decimal]] = mapped_column(USD)
    total_recaudado_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    saldo_boveda_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    total_retirado_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    total_devuelto_host_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    total_liquidado_host_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    num_semanas: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    dias_gracia_reclamo: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    destinatario_nombre: Mapped[Optional[str]] = mapped_column(String(80))
    destinatario_telefono: Mapped[Optional[str]] = mapped_column(String(32))
    destinatario_documento: Mapped[Optional[str]] = mapped_column(String(32))
    receptor_usuario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    cancelable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reparto: Mapped[str] = mapped_column(String(12), default="EQUITATIVO", nullable=False)
    tipo_reunion: Mapped[Optional[str]] = mapped_column(String(10))
    origen_gasto: Mapped[Optional[str]] = mapped_column(String(120))
    monto_gasto_usd: Mapped[Optional[Decimal]] = mapped_column(USD)
    reclamado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    vence_reclamo_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    alerta_reclamo_enviada: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recordatorio_host_activo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    recordatorio_receptor_activo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acepta_aportes: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    token_aporte: Mapped[Optional[str]] = mapped_column(String(24), unique=True, index=True)
    token_reclamo: Mapped[Optional[str]] = mapped_column(String(24), unique=True, index=True)
    vence_fondeo_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(_in("modo_fondeo", ModoFondeo.TODOS), name="sobre_modo_fondeo_valido"),
        CheckConstraint(_in("destino_fondos", Destino.TODOS), name="sobre_destino_valido"),
        CheckConstraint(_in("modo_entrega", Entrega.TODOS), name="sobre_entrega_valida"),
        CheckConstraint(_in("estado", Estado.TODOS), name="sobre_estado_valido"),
        CheckConstraint("total_recaudado_usd >= 0", name="sobre_recaudado_no_negativo"),
        CheckConstraint("saldo_boveda_usd >= 0", name="sobre_boveda_no_negativa"),
        CheckConstraint("num_semanas BETWEEN 1 AND 12", name="sobre_semanas_rango"),
        CheckConstraint("dias_gracia_reclamo IN (7, 14, 30)", name="sobre_gracia_valida"),
        CheckConstraint(_in("reparto", REPARTOS), name="sobre_reparto_valido"),
        CheckConstraint(
            "destino_fondos <> 'BOVEDA_RECEPTOR' OR destinatario_telefono IS NOT NULL",
            name="boveda_con_telefono",
        ),
        CheckConstraint("modo_fondeo <> 'VACA' OR meta_usd > 0", name="vaca_con_meta"),
        Index("ix_sobres_estado_vence", "estado", "vence_fondeo_en"),
        Index("ix_sobres_creador", "creador_id"),
    )


class TramoSobre(Base):
    """Calendario semanal: cada cuota se libera, se acepta (pasa a la bóveda) o vuelve al Host."""

    __tablename__ = "tramos_sobre"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True, nullable=False)
    indice_semana: Mapped[int] = mapped_column(Integer, nullable=False)
    monto_usd: Mapped[Decimal] = mapped_column(USD, nullable=False)
    estado: Mapped[str] = mapped_column(String(20), nullable=False)
    habilitado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    procesado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(_in("estado", EstadoTramo.TODOS), name="tramo_estado_valido"),
        CheckConstraint("monto_usd >= 0", name="tramo_monto_no_negativo"),
        UniqueConstraint("sobre_id", "indice_semana", name="tramo_semana_unica"),
        Index("ix_tramos_estado_fechas", "estado", "habilitado_en"),
    )


class Aporte(Base):
    __tablename__ = "aportes"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True, nullable=False)
    usuario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    nombre_pagador: Mapped[str] = mapped_column(String(80), nullable=False)
    riel: Mapped[str] = mapped_column(String(24), nullable=False)
    identificador_origen: Mapped[str] = mapped_column(String(64), nullable=False)
    moneda_origen: Mapped[str] = mapped_column(String(4), nullable=False)
    token_puente: Mapped[str] = mapped_column(String(12), nullable=False)
    monto_local_pagado: Mapped[Decimal] = mapped_column(LOCAL, nullable=False)
    tasa_base: Mapped[Decimal] = mapped_column(TASA, nullable=False)
    spread_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    monto_neto_usd: Mapped[Decimal] = mapped_column(USD, nullable=False)
    reembolsado_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    participante_id: Mapped[Optional[int]] = mapped_column(ForeignKey("participantes_sobre.id", ondelete="SET NULL"))
    referencia: Mapped[str] = mapped_column(String(32), nullable=False)
    claim_belotag_token: Mapped[Optional[str]] = mapped_column(String(32), unique=True)
    convirtio_a_belotag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(_in("riel", RIELES_APORTE), name="aporte_riel_valido"),
        CheckConstraint("monto_neto_usd > 0", name="aporte_monto_positivo"),
    )


class RetiroBoveda(Base):
    __tablename__ = "retiros_boveda"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True, nullable=False)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    riel_salida: Mapped[str] = mapped_column(String(28), nullable=False)
    destino_detalle: Mapped[str] = mapped_column(String(80), nullable=False)
    monto_usd_descontado: Mapped[Decimal] = mapped_column(USD, nullable=False)
    comision_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    moneda_destino: Mapped[str] = mapped_column(String(4), nullable=False)
    tasa_aplicada: Mapped[Decimal] = mapped_column(TASA, nullable=False)
    monto_local_entregado: Mapped[Decimal] = mapped_column(LOCAL, nullable=False)
    pin_efectivo: Mapped[Optional[str]] = mapped_column(String(20))
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(_in("riel_salida", RIELES_SALIDA), name="retiro_riel_valido"),
        CheckConstraint("monto_usd_descontado > 0", name="retiro_monto_positivo"),
    )


class Movimiento(Base):
    """Libro contable multi-bolsillo: ningún peso, real o dólar aparece o desaparece sin asiento."""

    __tablename__ = "movimientos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True, nullable=False)
    sobre_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sobres.id", ondelete="SET NULL"))
    bolsillo: Mapped[str] = mapped_column(String(16), nullable=False)
    moneda: Mapped[str] = mapped_column(String(4), nullable=False)
    tipo: Mapped[str] = mapped_column(String(24), nullable=False)
    monto: Mapped[Decimal] = mapped_column(LOCAL, nullable=False)  # con signo
    saldo_resultante: Mapped[Decimal] = mapped_column(LOCAL, nullable=False)
    descripcion: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint(_in("bolsillo", Bolsillo.TODOS), name="mov_bolsillo_valido"),)


class EventoSobre(Base):
    """Historial de la máquina de estados de cada sobre."""

    __tablename__ = "eventos_sobre"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True, nullable=False)
    estado_anterior: Mapped[Optional[str]] = mapped_column(String(24))
    estado_nuevo: Mapped[str] = mapped_column(String(24), nullable=False)
    detalle: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Otp(Base):
    __tablename__ = "otps"

    id: Mapped[int] = mapped_column(primary_key=True)
    telefono: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sobre_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"))
    codigo_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    codigo_visible_demo: Mapped[Optional[str]] = mapped_column(String(6))
    intentos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    usado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expira_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Sesion(Base):
    __tablename__ = "sesiones"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    alcance: Mapped[str] = mapped_column(String(20), nullable=False)
    sobre_id_acotado: Mapped[Optional[int]] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"))
    nivel: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1 = código SMS · 2 = identidad confirmada
    intentos_identidad: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expira_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (CheckConstraint(_in("alcance", ALCANCES), name="sesion_alcance_valido"),)


class MensajeDemo(Base):
    """Bus de WhatsApp, SMS OTP y notificaciones push que pinta el simulador."""

    __tablename__ = "mensajes_demo"

    id: Mapped[int] = mapped_column(primary_key=True)
    destinatario_telefono: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    destinatario_slug: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    remitente_nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    remitente_telefono: Mapped[Optional[str]] = mapped_column(String(32))  # solo si lo escribió una persona
    remitente_slug: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    canal: Mapped[str] = mapped_column(String(16), nullable=False)
    texto: Mapped[str] = mapped_column(String(500), nullable=False)
    url_accion: Mapped[Optional[str]] = mapped_column(String(80))
    codigo_otp: Mapped[Optional[str]] = mapped_column(String(6))
    sobre_token: Mapped[Optional[str]] = mapped_column(String(24))
    leido: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint(_in("canal", Canal.TODOS), name="mensaje_canal_valido"),)


class ParticipanteSobre(Base):
    """Quién aporta a una vaca o a un sobre conjunto y cuánto le toca (cuota y porcentaje del total)."""

    __tablename__ = "participantes_sobre"

    id: Mapped[int] = mapped_column(primary_key=True)
    sobre_id: Mapped[int] = mapped_column(ForeignKey("sobres.id", ondelete="CASCADE"), index=True, nullable=False)
    usuario_id: Mapped[Optional[int]] = mapped_column(ForeignKey("usuarios.id"))
    telefono: Mapped[str] = mapped_column(String(32), nullable=False)
    nombre: Mapped[str] = mapped_column(String(80), nullable=False)
    cuota_usd: Mapped[Optional[Decimal]] = mapped_column(USD)  # nulo en las colectas abiertas
    porcentaje: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2))
    aportado_usd: Mapped[Decimal] = mapped_column(USD, default=Decimal("0"), nullable=False)
    estado: Mapped[str] = mapped_column(String(12), default="PENDIENTE", nullable=False)  # PENDIENTE | PAGO

    __table_args__ = (UniqueConstraint("sobre_id", "telefono", name="participante_unico"),)


class Relacion(Base):
    """Relación entre quien envía y un número: guarda la palabra familiar y el nivel de confianza (historial)."""

    __tablename__ = "relaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    remitente_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    telefono_destino: Mapped[str] = mapped_column(String(32), nullable=False)
    palabra: Mapped[str] = mapped_column(String(24), nullable=False)
    envios: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reclamos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    creado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("remitente_id", "telefono_destino", name="relacion_unica"),)
