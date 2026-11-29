"""Motor transaccional: reloj virtual, máquina de estados, cuotas que se liberan, aportes multimoneda,
bóveda persistente, retiros, reembolsos a quien aportó, cancelación y chequeos de seguridad.

Convenciones:
- Nadie llama datetime.now() fuera de `ahora(db)`: todo el sistema vive en el reloj virtual.
- Las funciones que mueven plata esperan la fila del sobre bloqueada (SELECT ... FOR UPDATE) y
  bloquean ellas mismas a los usuarios que tocan. El llamador hace commit al final.
- Cada cambio de un bolsillo deja un asiento en `movimientos`.
- Liberar no es cobrar: una cuota liberada ya es del destinatario y no vence. El remitente solo puede cancelar
  lo que todavía no se liberó (y solo si el sobre es «cancelable»), o todo mientras nadie lo haya abierto.
"""
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

from . import rates
from .models import (
    Aporte,
    Bolsillo,
    Canal,
    Destino,
    Entrega,
    Estado,
    EstadoSistema,
    EstadoTramo,
    EventoSobre,
    MensajeDemo,
    ModoFondeo,
    Movimiento,
    Otp,
    ParticipanteSobre,
    Relacion,
    RetiroBoveda,
    Sesion,
    Sobre,
    TramoSobre,
    Usuario,
)
from .rates import q

CERO = Decimal("0.00")
CENT = Decimal("0.01")
LIMITE_PRIMER_ENVIO = Decimal("200")  # hasta que el destinatario abre un sobre tuyo por primera vez


class ErrorNegocio(Exception):
    """Regla de negocio violada. `codigo` es el status HTTP sugerido; `extra` viaja junto al detalle."""

    def __init__(self, mensaje: str, codigo: int = 409, **extra):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo
        self.extra = extra


# ───────────────────────── reloj virtual ─────────────────────────


def _estado_sistema(db: Session, lock: bool = False) -> EstadoSistema:
    stmt = select(EstadoSistema).where(EstadoSistema.id == 1)
    if lock:
        stmt = stmt.with_for_update()
    est = db.execute(stmt).scalar_one_or_none()
    if est is None:
        est = EstadoSistema(id=1, reloj_offset_segundos=0, nuevos_belotags_captados=0)
        db.add(est)
        db.flush()
    return est


def ahora(db: Session) -> datetime:
    """Hora del sistema = hora real UTC + offset de la máquina del tiempo."""
    offset = db.execute(select(EstadoSistema.reloj_offset_segundos).where(EstadoSistema.id == 1)).scalar()
    return datetime.now(timezone.utc) + timedelta(seconds=int(offset or 0))


def avanzar_reloj(db: Session, dias: int) -> int:
    est = _estado_sistema(db, lock=True)
    est.reloj_offset_segundos = int(est.reloj_offset_segundos) + dias * 86400
    est.actualizado_en = ahora(db) + timedelta(seconds=dias * 86400)
    return est.reloj_offset_segundos


def info_reloj(db: Session) -> dict:
    est = _estado_sistema(db)
    offset = int(est.reloj_offset_segundos)
    dias = offset // 86400
    return {
        "ahora_iso": ahora(db).isoformat(),
        "offset_segundos": offset,
        "dias_avanzados": dias,
        "dia": dias + 1,
        "semana": dias // 7 + 1,
        "etiqueta_semana": f"Día {dias + 1} · Semana {dias // 7 + 1}",
        "fecha_texto": fmt_fecha(ahora(db)),
    }


# ───────────────────────── utilidades ─────────────────────────


def nuevo_token() -> str:
    return secrets.token_urlsafe(9)  # 12 caracteres, no adivinable


_EMOJIS = ["🐢", "🦜", "🌿", "🍍", "🌵", "🦋", "🐬", "🌻", "🦉", "🍋", "🐝", "🌙"]
_PALABRAS = ["MANGO", "CAFE", "CEIBA", "GUAYABA", "COLIBRI", "ARREPA", "LULO", "CONDOR", "PALMA", "MARACA", "TUCAN", "SALSA"]


def nuevo_codigo_seguridad() -> str:
    return f"{secrets.choice(_EMOJIS)} {secrets.choice(_PALABRAS)}-{secrets.randbelow(90) + 10}"


def normalizar_palabra(texto: str | None) -> str:
    """'🐢 MANGO-42' → 'MANGO42'. Sirve para comparar lo que escribe una persona."""
    return "".join(c for c in (texto or "").upper() if c.isalnum() and c.isascii())


def fmt_usd(x: Decimal) -> str:
    return f"${q(x):,.2f} USD₮"


def fmt_local(x: Decimal, moneda: str) -> str:
    x = q(x)
    if moneda == "USD":
        return fmt_usd(x)
    entero = int(x)
    dec = int((x - entero) * 100)
    miles = f"{entero:,}".replace(",", ".")
    txt = miles if dec == 0 else f"{miles},{dec:02d}"
    if moneda == "BRL":
        return f"R$ {txt}"
    return f"€ {txt}" if moneda == "EUR" else f"${txt} {moneda}"


_MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
_ZONA_COLOMBIA = timezone(timedelta(hours=-5))


def fmt_fecha(d: datetime) -> str:
    """'1 dic' en hora de Colombia."""
    d = d.astimezone(_ZONA_COLOMBIA)
    return f"{d.day} {_MESES[d.month - 1]}"


_PREFIJO_MONEDA = {"+57": "COP", "+55": "BRL", "+54": "ARS", "+52": "MXN", "+56": "CLP", "+51": "PEN", "+591": "BOB", "+34": "EUR"}


def moneda_de_telefono(db: Session, telefono: str) -> str:
    u = db.execute(select(Usuario).where(Usuario.telefono == telefono)).scalar_one_or_none()
    if u is not None and u.moneda_local in rates.MONEDAS:
        return u.moneda_local
    for pref in sorted(_PREFIJO_MONEDA, key=len, reverse=True):
        if (telefono or "").startswith(pref):
            return _PREFIJO_MONEDA[pref]
    return "USD"


def eq_local(monto_usd: Decimal, moneda: str) -> str:
    """' (aprox. $103.750 COP)' para quien recibe en moneda local; vacío si ya es en dólares."""
    if moneda == "USD" or moneda not in rates.MONEDAS:
        return ""
    return f" (aprox. {fmt_local(q(monto_usd * rates.mid(moneda)), moneda)})"


def nombre_sobre(sobre: Sobre) -> str:
    return f"«{sobre.titulo}»" if sobre.titulo else ("tu fondo" if sobre.modo_fondeo == ModoFondeo.VACA else "tu sobre")


def mayus(texto: str) -> str:
    """Primera letra visible en mayúscula sin tocar el resto."""
    for i, c in enumerate(texto):
        if c.isalpha():
            return texto[:i] + c.upper() + texto[i + 1:]
    return texto


def primer_nombre(nombre: str | None) -> str:
    return (nombre or "").split(" ")[0] or "Alguien"


def enmascarar_nombre(nombre: str | None) -> str:
    """'Gladys Castro' → 'Gladys C*****' (como muestra Bre-B antes de confirmar)."""
    partes = (nombre or "").split()
    if not partes:
        return ""
    return " ".join([partes[0]] + [p[0] + "*" * max(2, len(p) - 1) for p in partes[1:]])


def bloquear_usuario(db: Session, usuario_id: int) -> Usuario:
    return db.execute(select(Usuario).where(Usuario.id == usuario_id).with_for_update()).scalar_one()


def bloquear_sobre(db: Session, sobre_id: int) -> Sobre:
    return db.execute(select(Sobre).where(Sobre.id == sobre_id).with_for_update()).scalar_one()


def tramos_de(db: Session, sobre_id: int) -> list[TramoSobre]:
    return list(
        db.execute(select(TramoSobre).where(TramoSobre.sobre_id == sobre_id).order_by(TramoSobre.indice_semana)).scalars().all()
    )


def participantes_de(db: Session, sobre_id: int) -> list[ParticipanteSobre]:
    return list(db.execute(select(ParticipanteSobre).where(ParticipanteSobre.sobre_id == sobre_id).order_by(ParticipanteSobre.id)).scalars().all())


# ───────────────────────── libro contable ─────────────────────────

_COLUMNA = {Bolsillo.BELO_USD: "saldo_usd", Bolsillo.LOCAL_FIAT: "saldo_local", Bolsillo.EFECTIVO_COP: "saldo_efectivo_cop"}


def moneda_de(usuario: Usuario, bolsillo: str) -> str:
    if bolsillo in (Bolsillo.BELO_USD, Bolsillo.BOVEDA_LINK):
        return "USD"
    if bolsillo == Bolsillo.EFECTIVO_COP:
        return "COP"
    return usuario.moneda_local


def mover(
    db: Session,
    usuario: Usuario,
    bolsillo: str,
    monto: Decimal,
    tipo: str,
    descripcion: str,
    t: datetime,
    sobre_id: int | None = None,
    saldo_resultante: Decimal | None = None,
) -> None:
    """Suma (o resta, si `monto` es negativo) a un bolsillo del usuario y deja el asiento.

    BOVEDA_LINK no es una columna del usuario: el saldo vive en sobres.saldo_boveda_usd y el
    llamador pasa `saldo_resultante`.
    """
    monto = q(monto)
    if bolsillo == Bolsillo.BOVEDA_LINK:
        resultante = q(saldo_resultante if saldo_resultante is not None else CERO)
    else:
        col = _COLUMNA[bolsillo]
        resultante = q(getattr(usuario, col) + monto)
        if resultante < 0:
            raise ErrorNegocio("Saldo insuficiente", 409)
        setattr(usuario, col, resultante)
    db.add(
        Movimiento(
            usuario_id=usuario.id,
            sobre_id=sobre_id,
            bolsillo=bolsillo,
            moneda=moneda_de(usuario, bolsillo),
            tipo=tipo,
            monto=monto,
            saldo_resultante=resultante,
            descripcion=descripcion[:200],
            creado_en=t,
        )
    )


# ───────────────────────── bus de mensajes ─────────────────────────


def enviar_mensaje(
    db: Session,
    telefono: str,
    remitente: str,
    canal: str,
    texto: str,
    t: datetime,
    url_accion: str | None = None,
    codigo_otp: str | None = None,
    sobre_token: str | None = None,
    de: Usuario | None = None,
) -> MensajeDemo:
    """`de` = persona que lo escribió (chat de WhatsApp). Sin `de`, lo manda el sistema (Belo, SMS, banco)."""
    slug = db.execute(select(Usuario.slug_demo).where(Usuario.telefono == telefono)).scalar()
    m = MensajeDemo(
        destinatario_telefono=telefono,
        destinatario_slug=slug,
        remitente_nombre=(de.nombre if de else remitente)[:80],
        remitente_telefono=de.telefono if de else None,
        remitente_slug=de.slug_demo if de else None,
        canal=canal,
        texto=texto[:500],
        url_accion=url_accion,
        codigo_otp=codigo_otp,
        sobre_token=sobre_token,
        creado_en=t,
    )
    db.add(m)
    return m


def push_host(db: Session, sobre: Sobre, texto: str, t: datetime) -> None:
    host = db.get(Usuario, sobre.creador_id)
    enviar_mensaje(db, host.telefono, "Belo", Canal.BELO_PUSH, texto, t, sobre_token=sobre.token_aporte or sobre.token_reclamo)


def whatsapp_receptor(db: Session, sobre: Sobre, texto: str, t: datetime, con_link: bool = True, personal: bool = False) -> None:
    """personal=True: lo escribe el Host desde su WhatsApp. Si no, es el aviso automático de Belo."""
    host = db.get(Usuario, sobre.creador_id)
    enviar_mensaje(
        db, sobre.destinatario_telefono, "Belo", Canal.WHATSAPP, texto, t,
        url_accion=f"/s/{sobre.token_reclamo}" if con_link else None,
        sobre_token=sobre.token_reclamo,
        de=host if personal else None,
    )


# ───────────────────────── máquina de estados ─────────────────────────

TRANSICIONES: dict[str | None, set[str]] = {
    None: {Estado.CREADO},
    Estado.CREADO: {Estado.FONDEANDO, Estado.ACTIVO},
    Estado.FONDEANDO: {Estado.LIQUIDADO, Estado.ACTIVO, Estado.DEVUELTO_TOTAL},
    Estado.ACTIVO: {Estado.FINALIZADO, Estado.DEVUELTO_TOTAL},
    Estado.LIQUIDADO: set(),
    Estado.DEVUELTO_TOTAL: set(),
    Estado.FINALIZADO: set(),
}


def cambiar_estado(db: Session, sobre: Sobre, nuevo: str, detalle: str, t: datetime) -> None:
    anterior = sobre.estado
    if nuevo not in TRANSICIONES.get(anterior, set()):
        raise ErrorNegocio(f"Transición {anterior} → {nuevo} no permitida", 409)
    sobre.estado = nuevo
    db.add(EventoSobre(sobre_id=sobre.id, estado_anterior=anterior, estado_nuevo=nuevo, detalle=detalle[:200], creado_en=t))


# ───────────────────────── belotag (adquisición CAC = $0) ─────────────────────────

_RE_BELOTAG = re.compile(r"^\$[a-z0-9._]{3,30}$")


def _slugificar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", texto) or "belo"


def generar_belotag(db: Session, usuario: Usuario, deseado: str | None = None) -> str:
    if deseado:
        tag = deseado.strip().lower()
        if not tag.startswith("$"):
            tag = "$" + tag
        if not _RE_BELOTAG.match(tag):
            raise ErrorNegocio("El $belotag solo admite letras, números, punto y guion bajo (3 a 30)", 422)
        if db.execute(select(Usuario.id).where(Usuario.belotag == tag, Usuario.id != usuario.id)).first():
            raise ErrorNegocio(f"{tag} ya está tomado, prueba otro", 409)
        return tag
    base = f"${_slugificar(primer_nombre(usuario.nombre))}.{usuario.pais_iso.lower()}"
    tag, n = base, 2
    while db.execute(select(Usuario.id).where(Usuario.belotag == tag, Usuario.id != usuario.id)).first():
        tag = f"{base}{n}"
        n += 1
    return tag


def convertir_a_belo(db: Session, usuario: Usuario, t: datetime, deseado: str | None = None) -> bool:
    """Abre la cuenta Belo de alguien que llegó por un link. Nunca hay bono: arranca en $0."""
    if usuario.tiene_cuenta_belo:
        return False
    usuario.belotag = generar_belotag(db, usuario, deseado)
    usuario.tiene_cuenta_belo = True
    if usuario.moneda_local == "COP" and not usuario.identificador_riel:
        usuario.identificador_riel = (usuario.telefono or "").removeprefix("+57")  # su llave Bre-B es su celular
        usuario.riel_preferido = "BRE_B"
    est = _estado_sistema(db, lock=True)
    est.nuevos_belotags_captados += 1
    mover(db, usuario, Bolsillo.BELO_USD, CERO, "conversion_belotag", f"Abriste tu cuenta Belo {usuario.belotag}", t)
    enviar_mensaje(
        db, usuario.telefono, "Belo", Canal.BELO_PUSH,
        f"Bienvenido a Belo, tu $belotag es {usuario.belotag}. Ya puedes sacar a tu llave Bre-B sin comisión.", t,
    )
    return True


# ───────────────────────── relaciones, confianza y destinatarios ─────────────────────────


def relacion_de(db: Session, remitente_id: int, telefono: str) -> Relacion | None:
    return db.execute(select(Relacion).where(Relacion.remitente_id == remitente_id, Relacion.telefono_destino == telefono)).scalar_one_or_none()


def info_destinatario(db: Session, host: Usuario, telefono: str) -> dict:
    """Confirmación del destinatario antes de enviar: nombre enmascarado, historial y tope vigente."""
    u = db.execute(select(Usuario).where(Usuario.telefono == telefono)).scalar_one_or_none()
    rel = relacion_de(db, host.id, telefono)
    primer = rel is None or rel.reclamos == 0
    return {
        "telefono": telefono,
        "existe": u is not None,
        "tiene_cuenta_belo": bool(u and u.tiene_cuenta_belo),
        "nombre_enmascarado": enmascarar_nombre(u.nombre) if u else None,
        "relacion_previa": rel is not None,
        "envios_previos": rel.envios if rel else 0,
        "reclamos_previos": rel.reclamos if rel else 0,
        "primer_envio": primer,
        "limite_usd": float(LIMITE_PRIMER_ENVIO) if primer else 10000.0,
    }


def asegurar_receptor(db: Session, sobre: Sobre, t: datetime) -> Usuario:
    """Quien recibe existe desde que el sobre se activa (aunque nunca haya tenido cuenta): sin bono, saldo en 0."""
    u = db.execute(select(Usuario).where(Usuario.telefono == sobre.destinatario_telefono).with_for_update()).scalar_one_or_none()
    if u is None:
        moneda = moneda_de_telefono(db, sobre.destinatario_telefono)
        u = Usuario(
            nombre=sobre.destinatario_nombre or "Destinatario", telefono=sobre.destinatario_telefono,
            documento=sobre.destinatario_documento, tiene_cuenta_belo=False,
            pais_iso={"COP": "CO", "BRL": "BR", "ARS": "AR"}.get(moneda, "CO"), moneda_local=moneda if moneda in rates.MONEDAS else "COP",
            riel_preferido="EFECTIVO", saldo_usd=CERO, creado_en=t,
        )
        db.add(u)
        db.flush()
    return u


# ───────────────────────── creación ─────────────────────────


def crear_sobre(db: Session, host: Usuario, d: dict, t: datetime) -> Sobre:
    """Crea un sobre, un sobre conjunto o un fondo común. `host` debe venir bloqueado (FOR UPDATE).

    `d["participantes"]`: [{telefono, nombre, usuario_id, cuota_usd}] ya resueltos por la API.
    """
    if not host.tiene_cuenta_belo:
        raise ErrorNegocio("Solo alguien con cuenta Belo puede crear sobres o reunir fondos", 403)
    if not host.perfil_verificado:
        raise ErrorNegocio("Completa tu perfil verificado antes de mover plata", 403)
    modo, destino = d["modo_fondeo"], d["destino_fondos"]
    inicial = q(d.get("monto_inicial_usd") or CERO)
    if inicial < 0:
        raise ErrorNegocio("Tu parte no puede ser negativa", 422)
    reparto = d.get("reparto") or "EQUITATIVO"
    participantes = d.get("participantes") or []

    if modo == ModoFondeo.INDIVIDUAL:
        if destino != Destino.BOVEDA_RECEPTOR:
            raise ErrorNegocio("Un sobre individual siempre es para enviar a alguien", 422)
        if inicial <= 0:
            raise ErrorNegocio("Indica cuánto vas a enviar", 422)
        meta, participantes, reparto = inicial, [], "EQUITATIVO"
    else:
        meta = q(d.get("meta_usd") or CERO)
        if meta <= 0:
            raise ErrorNegocio("La meta tiene que ser mayor a 0", 422)
        if inicial >= meta:
            raise ErrorNegocio("Tu parte debe ser menor que el total (si no, envía un sobre solo tuyo)", 422)
        if reparto != "ABIERTO":
            if not participantes:
                raise ErrorNegocio("Elige a quiénes les toca aportar", 422)
            suma = sum((q(p["cuota_usd"]) for p in participantes), CERO)
            if abs(suma - (meta - inicial)) > CENT:
                raise ErrorNegocio(f"Las partes suman {fmt_usd(suma)} y deberían sumar {fmt_usd(meta - inicial)}", 422)
            if any(q(p["cuota_usd"]) <= 0 for p in participantes):
                raise ErrorNegocio("Cada parte debe ser mayor a 0", 422)
    if meta > Decimal("10000"):
        raise ErrorNegocio("El máximo por sobre es $10,000 USD₮", 422)

    entrega, semanas, tel, rel = Entrega.INMEDIATO, 1, None, None
    if destino == Destino.BOVEDA_RECEPTOR:
        tel = d.get("destinatario_telefono")
        if not tel:
            raise ErrorNegocio("Indica el celular de quien recibe: el código de seguridad le llega solo a ese número", 422)
        if tel == host.telefono:
            raise ErrorNegocio("El destinatario debe ser otra persona", 422)
        entrega = d.get("modo_entrega") or Entrega.INMEDIATO
        if entrega == Entrega.SEMANAL:
            semanas = int(d.get("num_semanas") or 4)
            if not 2 <= semanas <= 12:
                raise ErrorNegocio("La entrega semanal va de 2 a 12 semanas", 422)
        rel = relacion_de(db, host.id, tel)
        if (rel is None or rel.reclamos == 0) and meta > LIMITE_PRIMER_ENVIO:
            raise ErrorNegocio(
                f"Primer envío a este número: máximo {fmt_usd(LIMITE_PRIMER_ENVIO)}. El tope sube cuando lo abra por primera vez.", 422
            )
    gracia = int(d.get("dias_gracia_reclamo") or 14)
    if gracia not in (7, 14, 30):
        raise ErrorNegocio("Si nadie abre el sobre, vuelve a ti a los 7, 14 o 30 días", 422)
    if inicial > host.saldo_usd:
        raise ErrorNegocio(f"Saldo insuficiente: tienes {fmt_usd(host.saldo_usd)}", 409)

    if destino == Destino.BOVEDA_RECEPTOR:
        if rel is None:
            rel = Relacion(remitente_id=host.id, telefono_destino=tel, palabra=nuevo_codigo_seguridad(), envios=0, reclamos=0, creado_en=t)
            db.add(rel)
            db.flush()
        rel.envios += 1
        codigo = rel.palabra
    else:
        codigo = nuevo_codigo_seguridad()

    origen = d.get("origen_pago")
    minutos = int(d.get("vence_fondeo_minutos") or 60 * 24 * 3)
    sobre = Sobre(
        creador_id=host.id,
        modo_fondeo=modo,
        destino_fondos=destino,
        modo_entrega=entrega,
        estado=Estado.CREADO,
        titulo=(d.get("titulo") or "").strip()[:80],
        mensaje=(d.get("mensaje") or "").strip()[:280] or None,
        codigo_seguridad=codigo,
        meta_usd=meta,
        num_semanas=semanas,
        dias_gracia_reclamo=gracia,
        cancelable=bool(d.get("cancelable", True)),
        reparto=reparto,
        tipo_reunion=d.get("tipo_reunion"),
        origen_gasto=(origen or {}).get("descripcion"),
        monto_gasto_usd=(origen or {}).get("monto"),
        destinatario_nombre=(d.get("destinatario_nombre") or "").strip()[:80] or None,
        destinatario_telefono=tel,
        destinatario_documento=d.get("destinatario_documento") or None,
        recordatorio_host_activo=bool(d.get("recordatorio_host_activo", True)),
        token_aporte=nuevo_token() if modo == ModoFondeo.VACA else None,
        token_reclamo=nuevo_token() if destino == Destino.BOVEDA_RECEPTOR else None,
        vence_fondeo_en=t + timedelta(minutes=minutos),
        creado_en=t,
    )
    db.add(sobre)
    db.flush()
    db.add(EventoSobre(sobre_id=sobre.id, estado_anterior=None, estado_nuevo=Estado.CREADO, detalle="Creado", creado_en=t))

    for p in participantes:
        cuota = q(p["cuota_usd"]) if p.get("cuota_usd") is not None else None
        db.add(
            ParticipanteSobre(
                sobre_id=sobre.id, usuario_id=p.get("usuario_id"), telefono=p["telefono"], nombre=p["nombre"][:80],
                cuota_usd=cuota, porcentaje=q(cuota / meta * 100) if cuota else None,
            )
        )

    if inicial > 0:
        mover(db, host, Bolsillo.BELO_USD, -inicial, "reserva_sobre", f"Pusiste {fmt_usd(inicial)} para {nombre_sobre(sobre)}", t, sobre.id)
        db.add(
            Aporte(
                sobre_id=sobre.id, usuario_id=host.id, nombre_pagador=host.nombre, riel="BELOTAG", identificador_origen=host.belotag,
                moneda_origen="USD", token_puente="USDT", monto_local_pagado=inicial, tasa_base=Decimal("1"), spread_usd=CERO,
                monto_neto_usd=inicial, referencia="HOST-" + secrets.token_hex(3).upper(), creado_en=t,
            )
        )
        sobre.total_recaudado_usd = inicial

    if modo == ModoFondeo.INDIVIDUAL:
        activar_boveda(db, sobre, t, "Sobre fondeado por el remitente", personal=True)
    else:
        cambiar_estado(db, sobre, Estado.FONDEANDO, "Abierto a aportes", t)
        sobre.acepta_aportes = True
    db.flush()
    return sobre


def compartir(db: Session, sobre: Sobre, tipo_link: str, usuarios: list[Usuario], t: datetime) -> int:
    host = db.get(Usuario, sobre.creador_id)
    parts = {p.telefono: p for p in participantes_de(db, sobre.id)}
    if tipo_link == "aporte":
        if not sobre.token_aporte:
            raise ErrorNegocio("Este sobre no recibe aportes", 409)
        url = f"/a/{sobre.token_aporte}"
        faltan = q((sobre.meta_usd or CERO) - sobre.total_recaudado_usd)
        titulo = f" {nombre_sobre(sobre)}" if sobre.titulo else ""
        token = sobre.token_aporte

        def texto_de(u: Usuario, moneda: str) -> str:
            p = parts.get(u.telefono)
            if sobre.tipo_reunion == "DIVIDIR" and sobre.origen_gasto:
                base = f"Dividamos «{sobre.origen_gasto}»."
            elif sobre.destino_fondos == Destino.BOVEDA_RECEPTOR:
                base = f"Estoy reuniendo fondos{titulo} para {sobre.destinatario_nombre or 'una persona'}."
            else:
                base = f"Estoy reuniendo fondos{titulo}."
            if p and p.cuota_usd:
                base += f" Te toca {fmt_usd(p.cuota_usd)}{eq_local(p.cuota_usd, moneda)}, el {p.porcentaje:g} % del total."
            else:
                base += f" Faltan {fmt_usd(faltan)}{eq_local(faltan, moneda)} y puedes aportar lo que quieras."
            return base + f" Puedes pagar en tu moneda, sin crear cuenta. Vence el {fmt_fecha(sobre.vence_fondeo_en)}."
    else:
        if not sobre.token_reclamo:
            raise ErrorNegocio("Este sobre no tiene bóveda para un destinatario", 409)
        url = f"/s/{sobre.token_reclamo}"
        token = sobre.token_reclamo

        def texto_de(u: Usuario, moneda: str) -> str:
            return (
                f"Te comparto un sobre en Belo{(' ' + nombre_sobre(sobre)) if sobre.titulo else ''}. "
                f"Código de seguridad: {sobre.codigo_seguridad}."
            )

    for u in usuarios:
        if u.id == host.id:
            continue
        moneda = u.moneda_local if u.moneda_local in rates.MONEDAS else "USD"
        enviar_mensaje(db, u.telefono, host.nombre, Canal.WHATSAPP, texto_de(u, moneda), t, url_accion=url, sobre_token=token, de=host)
    return len(usuarios)


# ───────────────────────── aportes ─────────────────────────


def registrar_aporte(db: Session, sobre: Sobre, d: dict, pagador: Usuario | None, t: datetime) -> Aporte:
    """Aporte multimoneda. `sobre` y `pagador` deben venir bloqueados. `d["tasa"]` = tasa congelada (opcional)."""
    if sobre.estado != Estado.FONDEANDO or not sobre.acepta_aportes:
        raise ErrorNegocio("Ya no se reciben aportes", 409)
    if t >= sobre.vence_fondeo_en:
        raise ErrorNegocio("Este fondo ya venció", 409)
    riel = d["riel"]
    if riel not in rates.RIELES_ENTRADA:
        raise ErrorNegocio("Ese medio de pago no existe", 422)
    monto = Decimal(str(d["monto"]))
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0", 422)
    cot = rates.cotizar_aporte(riel, d.get("modo_monto") or "USD_EXACTO", monto, d.get("tasa"))
    neto = cot["monto_neto_usd"]
    if neto <= 0:
        raise ErrorNegocio("El monto es demasiado pequeño", 422)
    restante = q(sobre.meta_usd - sobre.total_recaudado_usd)
    if neto > restante:
        raise ErrorNegocio(f"Solo faltan {fmt_usd(restante)} para completar", 409)

    participante = None
    if pagador is not None:
        participante = db.execute(
            select(ParticipanteSobre).where(ParticipanteSobre.sobre_id == sobre.id, ParticipanteSobre.telefono == pagador.telefono).with_for_update()
        ).scalar_one_or_none()
        if participante and participante.cuota_usd is not None:
            pendiente = q(participante.cuota_usd - participante.aportado_usd)
            if pendiente <= 0:
                raise ErrorNegocio("Tu parte ya está paga", 409)
            if neto > pendiente:
                raise ErrorNegocio(f"Tu parte es {fmt_usd(pendiente)}", 409)

    nombre = (d.get("nombre_pagador") or (pagador.nombre if pagador else "")).strip()[:80]
    if not nombre:
        raise ErrorNegocio("Escribe tu nombre", 422)
    identificador = (d.get("identificador_origen") or "").strip()[:64]
    nombre_riel = rates.RIELES_ENTRADA[riel]["nombre"]

    if riel == "BELOTAG":
        if pagador is None or not pagador.tiene_cuenta_belo:
            raise ErrorNegocio("Para pagar con $belotag entra con tu cuenta Belo", 401)
        identificador = pagador.belotag
        mover(db, pagador, Bolsillo.BELO_USD, -neto, "aporte_vaca", f"Aportaste {fmt_usd(neto)} a {nombre_sobre(sobre)} (sin comisión)", t, sobre.id)
    else:
        if pagador is not None:
            if pagador.moneda_local != cot["moneda_origen"]:
                raise ErrorNegocio(f"Tu billetera es en {pagador.moneda_local}; este medio cobra en {cot['moneda_origen']}", 409)
            identificador = identificador or (pagador.identificador_riel or pagador.telefono)
            if pagador.saldo_local < cot["monto_local_pagado"]:
                raise ErrorNegocio(f"Saldo insuficiente en tu billetera: tienes {fmt_local(pagador.saldo_local, pagador.moneda_local)}", 409)
            mover(
                db, pagador, Bolsillo.LOCAL_FIAT, -cot["monto_local_pagado"], "aporte_vaca",
                f"Pagaste {fmt_local(cot['monto_local_pagado'], cot['moneda_origen'])} por {nombre_riel} a {nombre_sobre(sobre)} ({fmt_usd(neto)} para el fondo)",
                t, sobre.id,
            )
        if not identificador:
            raise ErrorNegocio("Indica tu llave, clave o cuenta de origen", 422)

    aporte = Aporte(
        sobre_id=sobre.id, usuario_id=pagador.id if pagador else None, participante_id=participante.id if participante else None,
        nombre_pagador=nombre, riel=riel, identificador_origen=identificador, moneda_origen=cot["moneda_origen"],
        token_puente=cot["token_puente"], monto_local_pagado=cot["monto_local_pagado"], tasa_base=cot["tasa_base"],
        spread_usd=cot["spread_usd"], monto_neto_usd=neto, referencia=f"{riel[:3]}-{secrets.token_hex(4).upper()}",
        claim_belotag_token=secrets.token_urlsafe(12) if riel != "BELOTAG" and not (pagador and pagador.tiene_cuenta_belo) else None,
        creado_en=t,
    )
    db.add(aporte)
    sobre.total_recaudado_usd = q(sobre.total_recaudado_usd + neto)
    if participante and participante.cuota_usd is not None:
        participante.aportado_usd = q(participante.aportado_usd + neto)
        if participante.aportado_usd >= participante.cuota_usd:
            participante.estado = "PAGO"
    db.flush()

    via = "con $belotag, sin comisión" if riel == "BELOTAG" else f"{fmt_local(cot['monto_local_pagado'], cot['moneda_origen'])} por {nombre_riel}"
    push_host(
        db, sobre,
        f"{primer_nombre(nombre)} aportó {fmt_usd(neto)} a {nombre_sobre(sobre)} ({via}). Van {fmt_usd(sobre.total_recaudado_usd)} de {fmt_usd(sobre.meta_usd)}.",
        t,
    )
    if sobre.total_recaudado_usd >= sobre.meta_usd:
        completar_vaca(db, sobre, t, "Meta alcanzada")
    return aporte


def completar_vaca(db: Session, sobre: Sobre, t: datetime, motivo: str) -> None:
    """El fondo llegó a la meta o el Host lo cerró: liquida al Host o activa la bóveda."""
    if sobre.total_recaudado_usd <= 0:
        raise ErrorNegocio("Todavía no hay aportes", 409)
    sobre.acepta_aportes = False
    if sobre.destino_fondos == Destino.COBRO_HOST:
        host = bloquear_usuario(db, sobre.creador_id)
        total = sobre.total_recaudado_usd
        mover(db, host, Bolsillo.BELO_USD, total, "liquidacion_vaca", f"Recibiste {fmt_usd(total)} de {nombre_sobre(sobre)}", t, sobre.id)
        sobre.total_liquidado_host_usd = total
        sobre.activado_en = t
        cambiar_estado(db, sobre, Estado.LIQUIDADO, f"{motivo}: {fmt_usd(total)} para el Host", t)
        push_host(db, sobre, f"{motivo}: {nombre_sobre(sobre)} reunió {fmt_usd(total)} y ya están en tu saldo Belo.", t)
    else:
        activar_boveda(db, sobre, t, motivo)


# ───────────────────────── reembolsos a quien aportó ─────────────────────────


def reembolsar(db: Session, sobre: Sobre, monto_usd: Decimal, t: datetime, motivo: str) -> list[dict]:
    """Devuelve `monto_usd` a quienes aportaron, en proporción a lo que puso cada uno y por el medio por el que pagó.

    Quien pagó con $belotag recibe USD₮; quien pagó en moneda local la recupera en su billetera local (la parte
    proporcional de lo que pagó, comisión de cambio incluida). Quien aportó sin cuenta queda registrado en el aporte.
    """
    monto_usd = q(monto_usd)
    if monto_usd <= 0:
        return []
    aportes = list(db.execute(select(Aporte).where(Aporte.sobre_id == sobre.id).order_by(Aporte.id)).scalars().all())
    total = sum((a.monto_neto_usd for a in aportes), CERO)
    if total <= 0:
        return []
    repartido, salida = CERO, []
    for i, a in enumerate(aportes):
        usd = (monto_usd - repartido) if i == len(aportes) - 1 else (monto_usd * a.monto_neto_usd / total).quantize(CENT, rounding=ROUND_DOWN)
        repartido += usd
        if usd <= 0:
            continue
        a.reembolsado_usd = q(a.reembolsado_usd + usd)
        item = {"nombre": a.nombre_pagador, "usd": usd, "local": None, "moneda": "USD", "slug": None}
        if a.usuario_id:
            u = bloquear_usuario(db, a.usuario_id)
            item["slug"] = u.slug_demo
            if a.riel == "BELOTAG" or u.moneda_local != a.moneda_origen:
                mover(db, u, Bolsillo.BELO_USD, usd, "devolucion_aporte", f"Devolución de {fmt_usd(usd)} de {nombre_sobre(sobre)}: {motivo}", t, sobre.id)
                aviso = f"Te devolvimos {fmt_usd(usd)} de {nombre_sobre(sobre)} a tu saldo Belo. {mayus(motivo)}."
            else:
                local = q(a.monto_local_pagado * usd / a.monto_neto_usd)
                mover(db, u, Bolsillo.LOCAL_FIAT, local, "devolucion_aporte", f"Devolución de {fmt_local(local, u.moneda_local)} de {nombre_sobre(sobre)}: {motivo}", t, sobre.id)
                item.update(local=local, moneda=u.moneda_local)
                aviso = f"Te devolvimos {fmt_local(local, u.moneda_local)} de {nombre_sobre(sobre)} por el mismo medio en que pagaste. {mayus(motivo)}."
            enviar_mensaje(db, u.telefono, "Belo" if a.riel == "BELOTAG" else "Mi billetera", Canal.BELO_PUSH if a.riel == "BELOTAG" else Canal.BANCO_PUSH, aviso, t)
        salida.append(item)
    sobre.total_devuelto_host_usd = q(sobre.total_devuelto_host_usd + monto_usd)
    return salida


# ───────────────────────── bóveda y cuotas ─────────────────────────


def activar_boveda(db: Session, sobre: Sobre, t: datetime, motivo: str, personal: bool = False) -> None:
    """Genera las cuotas sin perder centavos, libera la primera y avisa al destinatario por WhatsApp."""
    total = sobre.total_recaudado_usd
    n = sobre.num_semanas if sobre.modo_entrega == Entrega.SEMANAL else 1
    cuota = (total / n).quantize(CENT, rounding=ROUND_DOWN)
    for i in range(1, n + 1):
        monto = cuota if i < n else total - cuota * (n - 1)
        db.add(
            TramoSobre(
                sobre_id=sobre.id, indice_semana=i, monto_usd=q(monto), estado=EstadoTramo.PROGRAMADO,
                habilitado_en=t + timedelta(days=7 * (i - 1)),
            )
        )
    receptor = asegurar_receptor(db, sobre, t)
    sobre.receptor_usuario_id = receptor.id
    sobre.num_semanas = n
    sobre.activado_en = t
    sobre.vence_reclamo_en = t + timedelta(days=sobre.dias_gracia_reclamo)
    cambiar_estado(db, sobre, Estado.ACTIVO, f"{motivo}: bóveda activa en {n} cuota(s)", t)
    db.flush()
    liberar_tramos(db, sobre, t, anunciar=False)

    host = db.get(Usuario, sobre.creador_id)
    moneda = moneda_de_telefono(db, sobre.destinatario_telefono)
    primera = cuota if n > 1 else total
    detalle = (
        f"{fmt_usd(total)}{eq_local(total, moneda)} en {n} cuotas semanales. Esta semana ya tienes {fmt_usd(primera)}{eq_local(primera, moneda)}"
        if n > 1 else f"{fmt_usd(total)}{eq_local(total, moneda)}, disponibles hoy"
    )
    quien = "Te mandé" if personal else f"{host.nombre} y su familia te enviaron"
    whatsapp_receptor(
        db, sobre,
        f"{quien} un sobre en Belo{(' ' + nombre_sobre(sobre)) if sobre.titulo else ''}: {detalle}. "
        f"Se guarda en dólares digitales (USD₮) y no necesitas banco ni app. Código de seguridad: {sobre.codigo_seguridad}.",
        t, personal=personal,
    )
    push_host(
        db, sobre,
        f"{mayus(nombre_sobre(sobre))} está activo: {fmt_usd(total)} para {sobre.destinatario_nombre or sobre.destinatario_telefono}. Código {sobre.codigo_seguridad}.",
        t,
    )


def liberar_tramos(db: Session, sobre: Sobre, t: datetime, anunciar: bool = True) -> list[dict]:
    """Pasa a LIBERADO las cuotas cuya fecha llegó: desde ahí son del destinatario y viven en su bóveda."""
    eventos: list[dict] = []
    receptor = db.get(Usuario, sobre.receptor_usuario_id)
    moneda = moneda_de_telefono(db, sobre.destinatario_telefono)
    for tr in tramos_de(db, sobre.id):
        if tr.estado != EstadoTramo.PROGRAMADO or tr.habilitado_en > t:
            continue
        tr.estado = EstadoTramo.LIBERADO
        tr.procesado_en = t
        sobre.saldo_boveda_usd = q(sobre.saldo_boveda_usd + tr.monto_usd)
        mover(
            db, receptor, Bolsillo.BOVEDA_LINK, tr.monto_usd, "tramo_liberado",
            f"Se liberó la Semana {tr.indice_semana}: {fmt_usd(tr.monto_usd)} ya están en tu sobre", t, sobre.id,
            saldo_resultante=sobre.saldo_boveda_usd,
        )
        if anunciar and tr.indice_semana > 1:
            texto = (
                f"Llegó la cuota de la Semana {tr.indice_semana}: {fmt_usd(tr.monto_usd)}{eq_local(tr.monto_usd, moneda)}. "
                f"Ya es tuya y no vence. En tu sobre tienes {fmt_usd(sobre.saldo_boveda_usd)}."
            )
            whatsapp_receptor(db, sobre, texto, t)
            eventos.append(_evento("tramo_liberado", sobre, texto, tr.monto_usd, indice_semana=tr.indice_semana, destino_slug=receptor.slug_demo))
    return eventos


def _devolver_todo(db: Session, sobre: Sobre, t: datetime, motivo: str, estado_final: str = Estado.DEVUELTO_TOTAL) -> Decimal:
    """Todo lo que sigue en el sobre (bóveda + cuotas bloqueadas) vuelve a quienes aportaron."""
    receptor = db.get(Usuario, sobre.receptor_usuario_id) if sobre.receptor_usuario_id else None
    en_boveda = sobre.saldo_boveda_usd
    if en_boveda > 0 and receptor is not None:
        sobre.saldo_boveda_usd = CERO
        mover(db, receptor, Bolsillo.BOVEDA_LINK, -en_boveda, "devolucion_boveda", f"Se devolvieron {fmt_usd(en_boveda)} al remitente: {motivo}", t, sobre.id, saldo_resultante=CERO)
    bloqueado = CERO
    for tr in tramos_de(db, sobre.id):
        if tr.estado == EstadoTramo.PROGRAMADO:
            tr.estado = EstadoTramo.DEVUELTO
            tr.procesado_en = t
            bloqueado += tr.monto_usd
        elif tr.estado == EstadoTramo.LIBERADO and tr.procesado_en is not None and sobre.reclamado_en is None and en_boveda > 0:
            tr.estado = EstadoTramo.DEVUELTO  # lo liberado que nadie llegó a abrir también vuelve
            tr.procesado_en = t
    monto = q(en_boveda + bloqueado)
    reembolsar(db, sobre, monto, t, motivo)
    cambiar_estado(db, sobre, estado_final, f"{mayus(motivo)}: {fmt_usd(monto)} devueltos a quienes aportaron", t)
    return monto


def cancelar_sobre(db: Session, sobre: Sobre, t: datetime) -> dict:
    """Cancelación pedida por el remitente. El llamador valida que sea el creador."""
    host = db.get(Usuario, sobre.creador_id)
    if sobre.estado == Estado.FONDEANDO:
        total = sobre.total_recaudado_usd
        sobre.acepta_aportes = False
        reembolsar(db, sobre, total, t, "el fondo se canceló")
        cambiar_estado(db, sobre, Estado.DEVUELTO_TOTAL, f"Cancelado: {fmt_usd(total)} devueltos a quienes aportaron", t)
        push_host(db, sobre, f"Cancelaste {nombre_sobre(sobre)}. Cada persona recuperó lo que había puesto.", t)
        return {"devuelto_usd": total, "alcance": "todo"}
    if sobre.estado != Estado.ACTIVO:
        raise ErrorNegocio("Este sobre ya no se puede cancelar", 409)
    if sobre.reclamado_en is None:
        monto = _devolver_todo(db, sobre, t, "el remitente lo canceló antes de que lo abrieran")
        whatsapp_receptor(db, sobre, f"{host.nombre} canceló el sobre que te había enviado antes de que lo abrieras.", t, con_link=False)
        push_host(db, sobre, f"Cancelaste {nombre_sobre(sobre)} antes de que lo abrieran: {fmt_usd(monto)} volvieron a quienes aportaron.", t)
        return {"devuelto_usd": monto, "alcance": "todo"}
    if not sobre.cancelable:
        raise ErrorNegocio("Este sobre es garantizado: ya lo abrieron y no se puede cancelar", 409)
    bloqueadas = [tr for tr in tramos_de(db, sobre.id) if tr.estado == EstadoTramo.PROGRAMADO]
    monto = sum((tr.monto_usd for tr in bloqueadas), CERO)
    if monto <= 0:
        raise ErrorNegocio("No quedan cuotas por liberar: lo ya liberado es de quien lo recibe", 409)
    for tr in bloqueadas:
        tr.estado = EstadoTramo.DEVUELTO
        tr.procesado_en = t
    reembolsar(db, sobre, monto, t, "el remitente canceló las cuotas que faltaban")
    whatsapp_receptor(
        db, sobre,
        f"{host.nombre} canceló las cuotas que aún no se habían liberado ({fmt_usd(monto)}). Lo que ya recibiste ({fmt_usd(sobre.saldo_boveda_usd)}) sigue siendo tuyo.",
        t, con_link=False,
    )
    push_host(db, sobre, f"Cancelaste las {len(bloqueadas)} cuota(s) que faltaban: {fmt_usd(monto)} volvieron a quienes aportaron.", t)
    actualizar_estado_final(db, sobre, t)
    return {"devuelto_usd": monto, "alcance": "futuras"}


def opciones_retiro(receptor: Usuario) -> list[str]:
    """Salidas que ve quien recibe, desde el primer momento.

    - Efectivo en corresponsal: siempre.
    - Llave Bre-B (Colombia) / Pix (Brasil): si la persona ya usa ese medio o tiene cuenta Belo.
    - $belotag: siempre se muestra; si aún no tiene cuenta Belo, al elegirla la abre con un toque (abrir-cuenta-belo).
    """
    ops = []
    if receptor.moneda_local == "COP" and (receptor.tiene_cuenta_belo or receptor.riel_preferido == "BRE_B"):
        ops.append("LLAVE_BRE_B")
    if receptor.moneda_local == "BRL" and (receptor.tiene_cuenta_belo or receptor.riel_preferido == "PIX"):
        ops.append("PIX")
    return ops + ["EFECTIVO_CORRESPONSAL", "A_MI_BELOTAG"]


def retirar_de_boveda(
    db: Session, sobre: Sobre, receptor: Usuario, monto_usd: Decimal, riel: str, destino_detalle: str | None, t: datetime, tasa: dict | None = None
) -> RetiroBoveda:
    """Retiro parcial o total. `receptor` debe venir bloqueado. Al remitente no se le avisa cómo se gasta."""
    monto_usd = q(monto_usd)
    if monto_usd <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0", 422)
    if riel not in opciones_retiro(receptor):
        raise ErrorNegocio("Esa opción no está disponible para ti", 409)
    if riel == "A_MI_BELOTAG" and not receptor.tiene_cuenta_belo:
        raise ErrorNegocio("Primero abre tu cuenta Belo (es gratis y toma un toque)", 409)
    if monto_usd > sobre.saldo_boveda_usd:
        raise ErrorNegocio(f"En tu sobre tienes {fmt_usd(sobre.saldo_boveda_usd)} guardados", 409)
    cot = rates.cotizar_retiro(riel, monto_usd, tasa)

    sobre.saldo_boveda_usd = q(sobre.saldo_boveda_usd - monto_usd)
    sobre.total_retirado_usd = q(sobre.total_retirado_usd + monto_usd)
    nombre_salida = rates.RIELES_SALIDA[riel]["nombre"]
    mover(
        db, receptor, Bolsillo.BOVEDA_LINK, -monto_usd, "retiro_boveda",
        f"Sacaste {fmt_usd(monto_usd)} de tu sobre hacia {nombre_salida}", t, sobre.id, saldo_resultante=sobre.saldo_boveda_usd,
    )
    entregado = cot["monto_local_entregado"]
    pin = None
    if riel in ("LLAVE_BRE_B", "PIX"):
        detalle = destino_detalle or f"{nombre_salida} {receptor.identificador_riel or receptor.telefono}"
        mover(db, receptor, Bolsillo.LOCAL_FIAT, entregado, "retiro_boveda", f"Recibiste {fmt_local(entregado, cot['moneda_destino'])} desde tu sobre Belo", t, sobre.id)
        aviso = f"Recibiste {fmt_local(entregado, cot['moneda_destino'])} en tu {detalle} desde tu sobre Belo."
    elif riel == "EFECTIVO_CORRESPONSAL":
        pin = f"EFX-{secrets.randbelow(1_000_000):06d}"
        detalle = f"PIN de efectivo: {pin}"
        mover(db, receptor, Bolsillo.EFECTIVO_COP, entregado, "retiro_boveda", f"Efectivo por corresponsal {pin}: {fmt_local(entregado, 'COP')}", t, sobre.id)
        aviso = f"Tu PIN {pin} está listo: cobra {fmt_local(entregado, 'COP')} en cualquier corresponsal (comisión {fmt_usd(cot['comision_usd'])})."
    else:  # A_MI_BELOTAG
        detalle = f"Cuenta Belo {receptor.belotag}"
        mover(db, receptor, Bolsillo.BELO_USD, entregado, "retiro_boveda", f"Pasaste {fmt_usd(entregado)} de tu sobre a {receptor.belotag}", t, sobre.id)
        aviso = f"{fmt_usd(entregado)} ya están en tu cuenta Belo {receptor.belotag}."

    retiro = RetiroBoveda(
        sobre_id=sobre.id, usuario_id=receptor.id, riel_salida=riel, destino_detalle=detalle[:80], monto_usd_descontado=monto_usd,
        comision_usd=cot["comision_usd"], moneda_destino=cot["moneda_destino"], tasa_aplicada=cot["tasa_aplicada"],
        monto_local_entregado=entregado, pin_efectivo=pin, creado_en=t,
    )
    db.add(retiro)
    es_belo = riel == "A_MI_BELOTAG"
    enviar_mensaje(db, receptor.telefono, "Belo" if es_belo else "Mi billetera", Canal.BELO_PUSH if es_belo else Canal.BANCO_PUSH, aviso, t)
    actualizar_estado_final(db, sobre, t)
    db.flush()
    return retiro


def actualizar_estado_final(db: Session, sobre: Sobre, t: datetime) -> None:
    if sobre.estado != Estado.ACTIVO:
        return
    if any(tr.estado == EstadoTramo.PROGRAMADO for tr in tramos_de(db, sobre.id)):
        return
    if sobre.saldo_boveda_usd == 0 and sobre.reclamado_en is not None:
        cambiar_estado(db, sobre, Estado.FINALIZADO, "No quedan cuotas por liberar y la bóveda quedó en 0", t)


def configurar_recordatorios(db: Session, sobre: Sobre, actor: str, activo: bool | None, enviar_ahora: bool, t: datetime) -> bool:
    if actor == "HOST":
        if activo is not None:
            sobre.recordatorio_host_activo = activo
    elif activo is not None:
        sobre.recordatorio_receptor_activo = activo
    if enviar_ahora:
        if sobre.estado != Estado.ACTIVO:
            raise ErrorNegocio("Este sobre no tiene nada pendiente", 409)
        host = db.get(Usuario, sobre.creador_id)
        if sobre.reclamado_en is None:
            texto = f"{host.nombre} te recuerda que tienes un sobre esperándote. Ábrelo con el link y tu código de seguridad."
        else:
            texto = f"{host.nombre} te recuerda que en tu sobre Belo tienes {fmt_usd(sobre.saldo_boveda_usd)} guardados en dólares."
        whatsapp_receptor(db, sobre, texto, t)
        return True
    return False


# ───────────────────────── seguridad del cobro ─────────────────────────


def hay_riesgo(db: Session, sobre: Sobre, t: datetime) -> bool:
    """Señal de que alguien podría estar presionando a la víctima: 2+ códigos pedidos o algún intento fallido en 10 minutos."""
    desde = t - timedelta(minutes=10)
    otps = db.execute(select(Otp).where(Otp.sobre_id == sobre.id, Otp.creado_en >= desde)).scalars().all()
    return len(otps) >= 2 or sum(o.intentos for o in otps) >= 1


def palabra_correcta(db: Session, sobre: Sobre, texto: str | None) -> bool:
    """La palabra familiar es la del código de seguridad de la relación; se acepta «MANGO-42» o solo «MANGO»."""
    esperado = normalizar_palabra(sobre.codigo_seguridad)
    dado = normalizar_palabra(texto)
    if not dado:
        return False
    solo_palabra = re.sub(r"\d+$", "", esperado)
    return dado in (esperado, solo_palabra)


def confirmar_identidad(db: Session, sobre: Sobre, receptor: Usuario, sesion: Sesion, datos: dict, t: datetime) -> tuple[bool, str]:
    """Paso 2 del cobro: confirma quién eres antes de mostrar el monto. Devuelve (ok, mensaje); el llamador hace commit."""
    nombres = (datos.get("nombres") or "").strip()
    apellidos = (datos.get("apellidos") or "").strip()
    documento = "".join(c for c in (datos.get("documento") or "").upper() if c.isalnum())
    if len(nombres) < 2 or len(apellidos) < 2 or len(documento) < 5:
        return False, "Revisa tus datos: nombre, apellido y número de documento."
    if sobre.destinatario_documento and documento != sobre.destinatario_documento:
        sesion.intentos_identidad += 1
        if sesion.intentos_identidad == 1:
            push_host(db, sobre, f"Alguien intentó abrir {nombre_sobre(sobre)} con un documento que no coincide con el que indicaste. No pasó nada con el dinero.", t)
        if sesion.intentos_identidad >= 3:
            sesion.expira_en = t - timedelta(seconds=1)
            return False, "Demasiados intentos. Pide un código nuevo para volver a empezar."
        return False, "El documento no coincide con el que indicó quien envió el sobre."
    otro = db.execute(select(Usuario.id).where(Usuario.documento == documento, Usuario.id != receptor.id)).first()
    if otro:
        return False, "Ese documento ya está registrado con otro celular."
    receptor.nombres, receptor.apellidos = nombres[:60], apellidos[:60]
    receptor.nombre = f"{nombres} {apellidos}"[:80]
    receptor.documento = documento
    receptor.tipo_documento = (datos.get("tipo_documento") or "CC").upper()[:12]
    if datos.get("correo"):
        receptor.correo = datos["correo"][:80]
    receptor.perfil_verificado = True
    sesion.nivel = 2
    if sobre.reclamado_en is None:
        sobre.reclamado_en = t
        rel = relacion_de(db, sobre.creador_id, sobre.destinatario_telefono)
        if rel:
            rel.reclamos += 1
        push_host(db, sobre, f"{sobre.destinatario_nombre or primer_nombre(receptor.nombre)} abrió {nombre_sobre(sobre)} y confirmó su identidad.", t)
    return True, ""


# ───────────────────────── procesamiento del reloj ─────────────────────────


def requiere_procesar_reloj(sobre: Sobre, tramos: list[TramoSobre], t: datetime) -> bool:
    """Evaluación en memoria (sin locks) de si el reloj movió algo en este sobre."""
    if sobre.estado == Estado.FONDEANDO:
        return t >= sobre.vence_fondeo_en
    if sobre.estado != Estado.ACTIVO:
        return False
    if any(tr.estado == EstadoTramo.PROGRAMADO and tr.habilitado_en <= t for tr in tramos):
        return True
    if sobre.reclamado_en is None and sobre.vence_reclamo_en is not None:
        if t >= sobre.vence_reclamo_en:
            return True
        if not sobre.alerta_reclamo_enviada and t >= sobre.vence_reclamo_en - timedelta(hours=48):
            return True
    return False


def _evento(tipo: str, sobre: Sobre, texto: str, monto: Decimal = CERO, **extra) -> dict:
    return {
        "tipo": tipo, "sobre_id": sobre.id, "titulo": sobre.titulo, "token": sobre.token_reclamo or sobre.token_aporte,
        "monto_usd": float(q(monto)), "texto": texto, **extra,
    }


def procesar_reloj_sobre(db: Session, sobre: Sobre, t: datetime) -> list[dict]:
    """Aplica todo lo que el reloj dispara sobre un sobre bloqueado. Devuelve los eventos para animar."""
    eventos: list[dict] = []

    if sobre.estado == Estado.FONDEANDO and t >= sobre.vence_fondeo_en:
        host = db.get(Usuario, sobre.creador_id)
        total = sobre.total_recaudado_usd
        sobre.acepta_aportes = False
        reembolsar(db, sobre, total, t, "el fondo venció sin llegar a la meta")
        cambiar_estado(db, sobre, Estado.DEVUELTO_TOTAL, f"Venció: {fmt_usd(total)} devueltos a quienes aportaron", t)
        texto = f"{mayus(nombre_sobre(sobre))} venció sin llegar a la meta. Cada persona recuperó lo que puso ({fmt_usd(total)} en total)."
        push_host(db, sobre, texto, t)
        # A quienes les llegó el link se les avisa que venció (y cuándo).
        invitados = db.execute(
            select(MensajeDemo.destinatario_telefono).where(MensajeDemo.url_accion == f"/a/{sobre.token_aporte}").distinct()
        ).scalars().all()
        for tel in invitados:
            enviar_mensaje(
                db, tel, "Belo", Canal.WHATSAPP,
                f"El fondo {nombre_sobre(sobre)} de {host.nombre} venció el {fmt_fecha(sobre.vence_fondeo_en)} sin llegar a la meta. "
                f"Lo que se había juntado se devolvió a cada persona. Ya no se puede aportar.",
                t, sobre_token=sobre.token_aporte,
            )
        eventos.append(_evento("devolucion_vaca", sobre, texto, total, destino_slug=host.slug_demo))
        return eventos

    if sobre.estado != Estado.ACTIVO:
        return eventos

    eventos.extend(liberar_tramos(db, sobre, t))

    if sobre.reclamado_en is None and sobre.vence_reclamo_en is not None:
        if t >= sobre.vence_reclamo_en:
            host = db.get(Usuario, sobre.creador_id)
            monto = _devolver_todo(db, sobre, t, "nadie abrió el sobre a tiempo")
            texto = f"Nadie abrió {nombre_sobre(sobre)} a tiempo: {fmt_usd(monto)} volvieron a quienes aportaron."
            push_host(db, sobre, texto, t)
            whatsapp_receptor(db, sobre, f"El sobre de {host.nombre} venció sin abrirse y el dinero volvió a quien lo envió.", t, con_link=False)
            eventos.append(_evento("sobre_devuelto", sobre, texto, monto, destino_slug=host.slug_demo))
            return eventos
        if not sobre.alerta_reclamo_enviada and t >= sobre.vence_reclamo_en - timedelta(hours=48):
            sobre.alerta_reclamo_enviada = True
            texto = f"Te quedan menos de 2 días para abrir tu sobre. Si no, vuelve a quien te lo envió el {fmt_fecha(sobre.vence_reclamo_en)}."
            whatsapp_receptor(db, sobre, texto, t)
            eventos.append(_evento("alerta_48h", sobre, texto, destino_slug=db.get(Usuario, sobre.receptor_usuario_id).slug_demo))

    actualizar_estado_final(db, sobre, t)
    return eventos


def vencer_y_habilitar_pendientes(db: Session, t: datetime | None = None) -> list[dict]:
    """Procesa en lote todos los sobres que el reloj afecta. El llamador hace commit."""
    t = t or ahora(db)
    hay_tramo = exists().where(TramoSobre.sobre_id == Sobre.id, TramoSobre.estado == EstadoTramo.PROGRAMADO, TramoSobre.habilitado_en <= t)
    sin_abrir = and_(
        Sobre.reclamado_en.is_(None), Sobre.vence_reclamo_en.is_not(None),
        or_(Sobre.vence_reclamo_en <= t, and_(Sobre.alerta_reclamo_enviada.is_(False), Sobre.vence_reclamo_en <= t + timedelta(hours=48))),
    )
    sobres = (
        db.execute(
            select(Sobre)
            .where(or_(and_(Sobre.estado == Estado.FONDEANDO, Sobre.vence_fondeo_en <= t), and_(Sobre.estado == Estado.ACTIVO, or_(hay_tramo, sin_abrir))))
            .order_by(Sobre.id)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    eventos: list[dict] = []
    for s in sobres:
        eventos.extend(procesar_reloj_sobre(db, s, t))
    return eventos


# ───────────────────────── invariantes ─────────────────────────


def desglose_tramos(tramos: list[TramoSobre]) -> dict:
    def suma(estado: str) -> Decimal:
        return q(sum((tr.monto_usd for tr in tramos if tr.estado == estado), CERO))

    return {"liberado": suma(EstadoTramo.LIBERADO), "programado": suma(EstadoTramo.PROGRAMADO), "devuelto": suma(EstadoTramo.DEVUELTO)}


def cuadre_sobre(sobre: Sobre, tramos: list[TramoSobre]) -> dict:
    """Invariante contable del sobre, al centavo.

    total_recaudado = saldo_boveda + total_retirado + Σ cuotas bloqueadas + total_devuelto
                      (+ total_liquidado_host en fondos de cobro, + lo recaudado mientras sigue abierto).
    """
    d = desglose_tramos(tramos)
    en_fondeo = sobre.total_recaudado_usd if sobre.estado in (Estado.CREADO, Estado.FONDEANDO) else CERO
    derecha = q(
        sobre.saldo_boveda_usd + sobre.total_retirado_usd + d["programado"]
        + sobre.total_devuelto_host_usd + sobre.total_liquidado_host_usd + en_fondeo
    )
    return {"ok": derecha == q(sobre.total_recaudado_usd), "total_recaudado_usd": float(sobre.total_recaudado_usd), "suma_partes_usd": float(derecha)}
