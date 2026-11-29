"""Motor transaccional: reloj virtual, máquina de estados, tramos semanales, aportes multimoneda,
bóveda persistente, retiros parciales, recordatorios y clawback.

Convenciones:
- Nadie llama datetime.now() fuera de `ahora(db)`: todo el sistema vive en el reloj virtual.
- Las funciones que mueven plata esperan la fila del sobre bloqueada (SELECT ... FOR UPDATE) y
  bloquean ellas mismas a los usuarios que tocan. El llamador hace commit al final.
- Cada cambio de un bolsillo deja un asiento en `movimientos`.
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
    RetiroBoveda,
    Sobre,
    TramoSobre,
    Usuario,
)
from .rates import q

CERO = Decimal("0.00")


class ErrorNegocio(Exception):
    """Regla de negocio violada. `codigo` es el status HTTP sugerido."""

    def __init__(self, mensaje: str, codigo: int = 409):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo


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
    return f"R$ {txt}" if moneda == "BRL" else f"${txt} {moneda}"


_MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
_ZONA_COLOMBIA = timezone(timedelta(hours=-5))


def fmt_fecha(d: datetime) -> str:
    """'1 dic' en hora de Colombia."""
    d = d.astimezone(_ZONA_COLOMBIA)
    return f"{d.day} {_MESES[d.month - 1]}"


def moneda_de_telefono(db: Session, telefono: str) -> str:
    u = db.execute(select(Usuario).where(Usuario.telefono == telefono)).scalar_one_or_none()
    if u is not None:
        return u.moneda_local if u.moneda_local in rates.TASAS else "USD"
    return {"+57": "COP", "+55": "BRL"}.get(telefono[:3], "USD")


def eq_local(monto_usd: Decimal, moneda: str) -> str:
    """' (aprox. $103.750 COP)' para quien recibe en moneda local; vacío si ya es en dólares."""
    if moneda == "USD" or moneda not in rates.TASAS:
        return ""
    return f" (aprox. {fmt_local(q(monto_usd * rates.TASAS[moneda]), moneda)})"


def nombre_sobre(sobre: Sobre) -> str:
    return f"«{sobre.titulo}»" if sobre.titulo else ("tu vaca" if sobre.modo_fondeo == ModoFondeo.VACA else "tu sobre")


def mayus(texto: str) -> str:
    """Primera letra visible en mayúscula sin tocar el resto (str.capitalize() bajaría «Mercado» a «mercado»)."""
    for i, c in enumerate(texto):
        if c.isalpha():
            return texto[:i] + c.upper() + texto[i + 1:]
    return texto


def primer_nombre(nombre: str | None) -> str:
    return (nombre or "").split(" ")[0] or "Alguien"


def bloquear_usuario(db: Session, usuario_id: int) -> Usuario:
    return db.execute(select(Usuario).where(Usuario.id == usuario_id).with_for_update()).scalar_one()


def bloquear_sobre(db: Session, sobre_id: int) -> Sobre:
    return db.execute(select(Sobre).where(Sobre.id == sobre_id).with_for_update()).scalar_one()


def tramos_de(db: Session, sobre_id: int) -> list[TramoSobre]:
    return list(
        db.execute(select(TramoSobre).where(TramoSobre.sobre_id == sobre_id).order_by(TramoSobre.indice_semana))
        .scalars()
        .all()
    )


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
        db,
        sobre.destinatario_telefono,
        "Belo",
        Canal.WHATSAPP,
        texto,
        t,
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
    est = _estado_sistema(db, lock=True)
    est.nuevos_belotags_captados += 1
    mover(db, usuario, Bolsillo.BELO_USD, CERO, "conversion_belotag", f"Abriste tu cuenta Belo {usuario.belotag}", t)
    enviar_mensaje(
        db, usuario.telefono, "Belo", Canal.BELO_PUSH,
        f"Bienvenido a Belo, tu $belotag es {usuario.belotag}. Tus próximos aportes no pagan spread.", t,
    )
    return True


# ───────────────────────── creación ─────────────────────────


def crear_sobre(db: Session, host: Usuario, d: dict, t: datetime) -> Sobre:
    """Crea un sobre o una vaca. `host` debe venir bloqueado (FOR UPDATE)."""
    if not host.tiene_cuenta_belo:
        raise ErrorNegocio("Solo un Host con cuenta Belo puede crear sobres o vacas", 403)
    modo, destino = d["modo_fondeo"], d["destino_fondos"]
    inicial = q(d.get("monto_inicial_usd") or CERO)
    if inicial < 0:
        raise ErrorNegocio("El aporte inicial no puede ser negativo", 422)

    if modo == ModoFondeo.INDIVIDUAL:
        if destino != Destino.BOVEDA_RECEPTOR:
            raise ErrorNegocio("Un sobre individual siempre es para enviar a alguien (BOVEDA_RECEPTOR)", 422)
        if inicial <= 0:
            raise ErrorNegocio("Indica cuánto vas a enviar", 422)
        meta = inicial
    else:
        meta = q(d.get("meta_usd") or CERO)
        if meta <= 0:
            raise ErrorNegocio("La vaca necesita una meta mayor a 0", 422)
        if inicial >= meta:
            raise ErrorNegocio("Tu aporte inicial debe ser menor que la meta (si no, envía un sobre individual)", 422)
    if meta > Decimal("10000"):
        raise ErrorNegocio("El máximo por sobre es $10,000 USD₮", 422)

    entrega, semanas = Entrega.INMEDIATO, 1
    tel = None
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
    gracia = int(d.get("dias_gracia_reclamo") or 7)
    if gracia not in (7, 14):
        raise ErrorNegocio("El plazo para reclamar cada cuota es 7 o 14 días", 422)
    if inicial > host.saldo_usd:
        raise ErrorNegocio(f"Saldo insuficiente: tienes {fmt_usd(host.saldo_usd)}", 409)

    minutos = int(d.get("vence_fondeo_minutos") or 60 * 24 * 3)
    sobre = Sobre(
        creador_id=host.id,
        modo_fondeo=modo,
        destino_fondos=destino,
        modo_entrega=entrega,
        estado=Estado.CREADO,
        titulo=(d.get("titulo") or "").strip()[:80],
        mensaje=(d.get("mensaje") or "").strip()[:280] or None,
        codigo_seguridad=nuevo_codigo_seguridad(),
        meta_usd=meta,
        num_semanas=semanas,
        dias_gracia_reclamo=gracia,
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
    db.add(EventoSobre(sobre_id=sobre.id, estado_anterior=None, estado_nuevo=Estado.CREADO, detalle="Creado por el Host", creado_en=t))

    if inicial > 0:
        mover(db, host, Bolsillo.BELO_USD, -inicial, "reserva_sobre", f"Reservaste {fmt_usd(inicial)} para {nombre_sobre(sobre)}", t, sobre.id)
        db.add(
            Aporte(
                sobre_id=sobre.id,
                usuario_id=host.id,
                nombre_pagador=host.nombre,
                riel="BELOTAG",
                identificador_origen=host.belotag,
                moneda_origen="USD",
                token_puente="USDT",
                monto_local_pagado=inicial,
                tasa_base=Decimal("1"),
                spread_usd=CERO,
                monto_neto_usd=inicial,
                referencia="HOST-" + secrets.token_hex(3).upper(),
                creado_en=t,
            )
        )
        sobre.total_recaudado_usd = inicial

    if modo == ModoFondeo.INDIVIDUAL:
        activar_boveda(db, sobre, t, "Sobre individual fondeado por el Host", personal=True)
    else:
        cambiar_estado(db, sobre, Estado.FONDEANDO, "Vaca abierta a aportes", t)
        sobre.acepta_aportes = True
    return sobre


def compartir(db: Session, sobre: Sobre, tipo_link: str, usuarios: list[Usuario], t: datetime) -> int:
    host = db.get(Usuario, sobre.creador_id)
    if tipo_link == "aporte":
        if not sobre.token_aporte:
            raise ErrorNegocio("Este sobre no recibe aportes", 409)
        url = f"/a/{sobre.token_aporte}"
        faltan = q((sobre.meta_usd or CERO) - sobre.total_recaudado_usd)
        titulo = f" {nombre_sobre(sobre)}" if sobre.titulo else ""
        texto_de = lambda moneda: (  # noqa: E731
            f"Armé una vaca{titulo}. Faltan {fmt_usd(faltan)}{eq_local(faltan, moneda)} para llegar a la meta. "
            f"Puedes aportar en tu moneda, sin crear cuenta. Vence el {fmt_fecha(sobre.vence_fondeo_en)}."
        )
        token = sobre.token_aporte
    else:
        if not sobre.token_reclamo:
            raise ErrorNegocio("Este sobre no tiene bóveda para un destinatario", 409)
        url = f"/s/{sobre.token_reclamo}"
        texto_de = lambda moneda: (  # noqa: E731
            f"Te comparto un sobre en Belo{(' ' + nombre_sobre(sobre)) if sobre.titulo else ''}. "
            f"Código de seguridad: {sobre.codigo_seguridad}."
        )
        token = sobre.token_reclamo
    for u in usuarios:
        if u.id == host.id:
            continue
        moneda = u.moneda_local if u.moneda_local in rates.TASAS else "USD"
        enviar_mensaje(db, u.telefono, host.nombre, Canal.WHATSAPP, texto_de(moneda), t, url_accion=url, sobre_token=token, de=host)
    return len(usuarios)


# ───────────────────────── aportes ─────────────────────────


def registrar_aporte(db: Session, sobre: Sobre, d: dict, pagador: Usuario | None, t: datetime) -> Aporte:
    """Aporte multimoneda a una vaca. `sobre` y `pagador` deben venir bloqueados."""
    if sobre.estado != Estado.FONDEANDO or not sobre.acepta_aportes:
        raise ErrorNegocio("Esta vaca ya no recibe aportes", 409)
    if t >= sobre.vence_fondeo_en:
        raise ErrorNegocio("Esta vaca venció", 409)
    riel = d["riel"]
    monto = Decimal(str(d["monto"]))
    if monto <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0", 422)
    cot = rates.cotizar_aporte(riel, d.get("modo_monto") or "USD_EXACTO", monto)
    if cot["monto_neto_usd"] <= 0:
        raise ErrorNegocio("El monto es demasiado pequeño", 422)
    restante = q(sobre.meta_usd - sobre.total_recaudado_usd)
    if cot["monto_neto_usd"] > restante:
        raise ErrorNegocio(f"Solo faltan {fmt_usd(restante)} para completar la vaca", 409)

    nombre = (d.get("nombre_pagador") or (pagador.nombre if pagador else "")).strip()[:80]
    if not nombre:
        raise ErrorNegocio("Escribe tu nombre", 422)
    identificador = (d.get("identificador_origen") or "").strip()[:64]

    if riel == "BELOTAG":
        if pagador is None or not pagador.tiene_cuenta_belo:
            raise ErrorNegocio("Para pagar con $belotag entra con tu cuenta Belo", 401)
        identificador = pagador.belotag
        mover(
            db, pagador, Bolsillo.BELO_USD, -cot["monto_neto_usd"], "aporte_vaca",
            f"Aportaste {fmt_usd(cot['monto_neto_usd'])} a {nombre_sobre(sobre)} (0 % comisión)", t, sobre.id,
        )
    else:
        if pagador is not None:
            if pagador.moneda_local != cot["moneda_origen"]:
                raise ErrorNegocio(f"Tu billetera local es en {pagador.moneda_local}; este riel cobra en {cot['moneda_origen']}", 409)
            identificador = identificador or (pagador.identificador_riel or pagador.telefono)
            if pagador.saldo_local < cot["monto_local_pagado"]:
                raise ErrorNegocio(
                    f"Saldo insuficiente en tu billetera: tienes {fmt_local(pagador.saldo_local, pagador.moneda_local)}", 409
                )
            mover(
                db, pagador, Bolsillo.LOCAL_FIAT, -cot["monto_local_pagado"], "aporte_vaca",
                f"Pagaste {fmt_local(cot['monto_local_pagado'], cot['moneda_origen'])} por {rates.RIELES_ENTRADA[riel]['nombre']} "
                f"a {nombre_sobre(sobre)} ({cot['token_puente']} → {fmt_usd(cot['monto_neto_usd'])})",
                t, sobre.id,
            )
        if not identificador:
            raise ErrorNegocio("Indica tu llave Bre-B o clave Pix de origen", 422)

    aporte = Aporte(
        sobre_id=sobre.id,
        usuario_id=pagador.id if pagador else None,
        nombre_pagador=nombre,
        riel=riel,
        identificador_origen=identificador,
        moneda_origen=cot["moneda_origen"],
        token_puente=cot["token_puente"],
        monto_local_pagado=cot["monto_local_pagado"],
        tasa_base=cot["tasa_base"],
        spread_usd=cot["spread_usd"],
        monto_neto_usd=cot["monto_neto_usd"],
        referencia=f"{riel[:3]}-{secrets.token_hex(4).upper()}",
        claim_belotag_token=(
            secrets.token_urlsafe(12) if riel != "BELOTAG" and not (pagador and pagador.tiene_cuenta_belo) else None
        ),
        creado_en=t,
    )
    db.add(aporte)
    sobre.total_recaudado_usd = q(sobre.total_recaudado_usd + cot["monto_neto_usd"])
    db.flush()

    via = "$belotag (0 %)" if riel == "BELOTAG" else f"{fmt_local(cot['monto_local_pagado'], cot['moneda_origen'])} vía {rates.RIELES_ENTRADA[riel]['nombre']}"
    push_host(
        db, sobre,
        f"{primer_nombre(nombre)} aportó {fmt_usd(cot['monto_neto_usd'])} a {nombre_sobre(sobre)} ({via}). "
        f"Van {fmt_usd(sobre.total_recaudado_usd)} de {fmt_usd(sobre.meta_usd)}.",
        t,
    )
    if sobre.total_recaudado_usd >= sobre.meta_usd:
        completar_vaca(db, sobre, t, "Meta alcanzada")
    return aporte


def completar_vaca(db: Session, sobre: Sobre, t: datetime, motivo: str) -> None:
    """La vaca llegó a la meta o el Host la cerró: liquida al Host o activa la bóveda."""
    if sobre.total_recaudado_usd <= 0:
        raise ErrorNegocio("La vaca todavía no tiene aportes", 409)
    sobre.acepta_aportes = False
    if sobre.destino_fondos == Destino.COBRO_HOST:
        host = bloquear_usuario(db, sobre.creador_id)
        total = sobre.total_recaudado_usd
        mover(db, host, Bolsillo.BELO_USD, total, "liquidacion_vaca", f"Liquidación de {nombre_sobre(sobre)}: +{fmt_usd(total)}", t, sobre.id)
        sobre.total_liquidado_host_usd = total
        sobre.activado_en = t
        cambiar_estado(db, sobre, Estado.LIQUIDADO, f"{motivo}: {fmt_usd(total)} liquidados al Host", t)
        push_host(db, sobre, f"{motivo}: {nombre_sobre(sobre)} completó {fmt_usd(total)} y ya están en tu saldo Belo.", t)
    else:
        activar_boveda(db, sobre, t, motivo)


# ───────────────────────── bóveda y tramos ─────────────────────────


def activar_boveda(db: Session, sobre: Sobre, t: datetime, motivo: str, personal: bool = False) -> None:
    """Genera los tramos sin perder centavos y avisa al destinatario por WhatsApp."""
    total = sobre.total_recaudado_usd
    n = sobre.num_semanas if sobre.modo_entrega == Entrega.SEMANAL else 1
    cuota = (total / n).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    gracia = timedelta(days=sobre.dias_gracia_reclamo)
    for i in range(1, n + 1):
        monto = cuota if i < n else total - cuota * (n - 1)
        habilitado = t + timedelta(days=7 * (i - 1))
        db.add(
            TramoSobre(
                sobre_id=sobre.id,
                indice_semana=i,
                monto_usd=q(monto),
                estado=EstadoTramo.DISPONIBLE if i == 1 else EstadoTramo.PROGRAMADO,
                habilitado_en=habilitado,
                vence_en=habilitado + gracia,
            )
        )
    sobre.num_semanas = n
    sobre.activado_en = t
    cambiar_estado(db, sobre, Estado.ACTIVO, f"{motivo}: bóveda activa en {n} tramo(s)", t)
    db.flush()

    host = db.get(Usuario, sobre.creador_id)
    moneda = moneda_de_telefono(db, sobre.destinatario_telefono)
    primera = cuota if n > 1 else total
    detalle = (
        f"{fmt_usd(total)}{eq_local(total, moneda)} en {n} cuotas semanales. Esta semana tienes {fmt_usd(primera)}{eq_local(primera, moneda)}"
        if n > 1 else f"{fmt_usd(total)}{eq_local(total, moneda)}, disponibles hoy"
    )
    quien = "Te mandé" if personal else f"{host.nombre} te envió"
    whatsapp_receptor(
        db, sobre,
        f"{quien} un sobre en Belo{(' ' + nombre_sobre(sobre)) if sobre.titulo else ''}: {detalle}. "
        f"Se guarda en dólares digitales (USD₮) y no necesitas banco ni app. Código de seguridad: {sobre.codigo_seguridad}.",
        t, personal=personal,
    )
    push_host(
        db, sobre,
        f"{mayus(nombre_sobre(sobre))} está activo: {fmt_usd(total)} para {sobre.destinatario_nombre or sobre.destinatario_telefono}. "
        f"Código {sobre.codigo_seguridad}.",
        t,
    )


def aceptar_tramos(db: Session, sobre: Sobre, receptor: Usuario, t: datetime, tramo_id: int | None = None) -> Decimal:
    if sobre.estado != Estado.ACTIVO:
        raise ErrorNegocio("Este sobre no tiene cuotas por recibir", 409)
    tramos = [
        tr for tr in tramos_de(db, sobre.id)
        if tr.estado == EstadoTramo.DISPONIBLE and (tramo_id is None or tr.id == tramo_id)
    ]
    if not tramos:
        raise ErrorNegocio("No hay cuotas disponibles para guardar ahora", 409)
    total = CERO
    for tr in tramos:
        tr.estado = EstadoTramo.ACEPTADO
        tr.procesado_en = t
        sobre.saldo_boveda_usd = q(sobre.saldo_boveda_usd + tr.monto_usd)
        total += tr.monto_usd
        mover(
            db, receptor, Bolsillo.BOVEDA_LINK, tr.monto_usd, "tramo_aceptado",
            f"Guardaste {fmt_usd(tr.monto_usd)} de la Semana {tr.indice_semana} en tu Sobre", t, sobre.id,
            saldo_resultante=sobre.saldo_boveda_usd,
        )
    semanas = ", ".join(str(tr.indice_semana) for tr in tramos)
    push_host(
        db, sobre,
        f"{(sobre.destinatario_nombre or primer_nombre(receptor.nombre))} guardó {fmt_usd(total)} de la Semana {semanas} en su Bóveda.",
        t,
    )
    return q(total)


def retirar_de_boveda(
    db: Session, sobre: Sobre, receptor: Usuario, monto_usd: Decimal, riel: str, destino_detalle: str | None, t: datetime
) -> RetiroBoveda:
    """Retiro parcial o total. `receptor` debe venir bloqueado."""
    monto_usd = q(monto_usd)
    if monto_usd <= 0:
        raise ErrorNegocio("El monto debe ser mayor a 0", 422)
    if monto_usd > sobre.saldo_boveda_usd:
        raise ErrorNegocio(f"En tu sobre tienes {fmt_usd(sobre.saldo_boveda_usd)} guardados", 409)
    cot = rates.cotizar_retiro(riel, monto_usd)
    if riel in ("LLAVE_BRE_B", "PIX") and receptor.moneda_local != cot["moneda_destino"]:
        raise ErrorNegocio(f"Tu billetera local es en {receptor.moneda_local}; {rates.RIELES_SALIDA[riel]['nombre']} paga en {cot['moneda_destino']}", 409)

    sobre.saldo_boveda_usd = q(sobre.saldo_boveda_usd - monto_usd)
    sobre.total_retirado_usd = q(sobre.total_retirado_usd + monto_usd)
    mover(
        db, receptor, Bolsillo.BOVEDA_LINK, -monto_usd, "retiro_boveda",
        f"Sacaste {fmt_usd(monto_usd)} de tu Sobre hacia {rates.RIELES_SALIDA[riel]['nombre']}", t, sobre.id,
        saldo_resultante=sobre.saldo_boveda_usd,
    )
    entregado = cot["monto_local_entregado"]
    pin = None
    if riel in ("LLAVE_BRE_B", "PIX"):
        detalle = destino_detalle or f"{rates.RIELES_SALIDA[riel]['nombre']} {receptor.identificador_riel or receptor.telefono}"
        mover(db, receptor, Bolsillo.LOCAL_FIAT, entregado, "retiro_boveda", f"Recibiste {fmt_local(entregado, cot['moneda_destino'])} desde tu Sobre Belo", t, sobre.id)
        aviso = f"Recibiste {fmt_local(entregado, cot['moneda_destino'])} en tu {detalle} desde tu Sobre Belo."
    elif riel == "EFECTIVO_CORRESPONSAL":
        pin = f"EFX-{secrets.randbelow(1_000_000):06d}"
        detalle = f"PIN Efectivo: {pin}"
        mover(db, receptor, Bolsillo.EFECTIVO_COP, entregado, "retiro_boveda", f"Efectivo por corresponsal {pin}: {fmt_local(entregado, 'COP')}", t, sobre.id)
        aviso = (
            f"Tu PIN {pin} está listo: cobra {fmt_local(entregado, 'COP')} en cualquier corresponsal "
            f"(comisión {fmt_usd(cot['comision_usd'])})."
        )
    else:  # A_MI_BELOTAG
        convertir_a_belo(db, receptor, t)
        detalle = f"Cuenta Belo {receptor.belotag}"
        mover(db, receptor, Bolsillo.BELO_USD, entregado, "retiro_boveda", f"Pasaste {fmt_usd(entregado)} de tu Sobre a {receptor.belotag}", t, sobre.id)
        aviso = f"{fmt_usd(entregado)} ya están en tu cuenta Belo {receptor.belotag}."

    retiro = RetiroBoveda(
        sobre_id=sobre.id,
        usuario_id=receptor.id,
        riel_salida=riel,
        destino_detalle=detalle[:80],
        monto_usd_descontado=monto_usd,
        comision_usd=cot["comision_usd"],
        moneda_destino=cot["moneda_destino"],
        tasa_aplicada=cot["tasa_aplicada"],
        monto_local_entregado=entregado,
        pin_efectivo=pin,
        creado_en=t,
    )
    db.add(retiro)
    enviar_mensaje(db, receptor.telefono, "Belo" if riel == "A_MI_BELOTAG" else "Mi Billetera", Canal.BANCO_PUSH if riel != "A_MI_BELOTAG" else Canal.BELO_PUSH, aviso, t)
    push_host(
        db, sobre,
        f"{(sobre.destinatario_nombre or primer_nombre(receptor.nombre))} usó {fmt_usd(monto_usd)} de su sobre "
        f"({rates.RIELES_SALIDA[riel]['nombre']}). Le quedan {fmt_usd(sobre.saldo_boveda_usd)} ahorrados.",
        t,
    )
    actualizar_estado_final(db, sobre, t)
    db.flush()
    return retiro


def actualizar_estado_final(db: Session, sobre: Sobre, t: datetime) -> None:
    if sobre.estado != Estado.ACTIVO:
        return
    tramos = tramos_de(db, sobre.id)
    pendientes = [tr for tr in tramos if tr.estado in (EstadoTramo.DISPONIBLE, EstadoTramo.PROGRAMADO)]
    if pendientes:
        return
    if not any(tr.estado == EstadoTramo.ACEPTADO for tr in tramos):
        cambiar_estado(db, sobre, Estado.DEVUELTO_TOTAL, "Ninguna cuota se reclamó: el 100 % volvió al Host", t)
    elif sobre.saldo_boveda_usd == 0:
        cambiar_estado(db, sobre, Estado.FINALIZADO, "Todas las cuotas procesadas y la bóveda quedó en 0", t)


def configurar_recordatorios(db: Session, sobre: Sobre, actor: str, activo: bool | None, enviar_ahora: bool, t: datetime) -> bool:
    if actor == "HOST":
        if activo is not None:
            sobre.recordatorio_host_activo = activo
    else:
        if activo is not None:
            sobre.recordatorio_receptor_activo = activo
    if enviar_ahora:
        if sobre.estado != Estado.ACTIVO:
            raise ErrorNegocio("Este sobre no tiene cuotas pendientes", 409)
        tramos = tramos_de(db, sobre.id)
        disp = sum((tr.monto_usd for tr in tramos if tr.estado == EstadoTramo.DISPONIBLE), CERO)
        host = db.get(Usuario, sobre.creador_id)
        if disp > 0:
            texto = f"Recordatorio de {host.nombre}: tienes {fmt_usd(disp)} listos en tu Sobre Belo. Tócalo para guardarlos."
        else:
            texto = f"Recordatorio de {host.nombre}: tu Sobre Belo tiene {fmt_usd(sobre.saldo_boveda_usd)} guardados en dólares."
        whatsapp_receptor(db, sobre, texto, t)
        return True
    return False


# ───────────────────────── procesamiento del reloj (vencimientos, liberaciones, clawback) ─────────────────────────


def recordatorios_activos(sobre: Sobre) -> bool:
    return sobre.recordatorio_host_activo or sobre.recordatorio_receptor_activo


def requiere_procesar_reloj(sobre: Sobre, tramos: list[TramoSobre], t: datetime) -> bool:
    """Evaluación en memoria (sin locks) de si el reloj movió algo en este sobre."""
    if sobre.estado == Estado.FONDEANDO:
        return t >= sobre.vence_fondeo_en
    if sobre.estado != Estado.ACTIVO:
        return False
    for tr in tramos:
        if tr.estado == EstadoTramo.PROGRAMADO and tr.habilitado_en <= t:
            return True
        if tr.estado == EstadoTramo.DISPONIBLE and tr.vence_en <= t:
            return True
        if tr.estado == EstadoTramo.DISPONIBLE and not tr.alerta_48h_enviada and t >= tr.vence_en - timedelta(hours=48):
            return True
    return False


def _evento(tipo: str, sobre: Sobre, texto: str, monto: Decimal = CERO, **extra) -> dict:
    return {
        "tipo": tipo,
        "sobre_id": sobre.id,
        "titulo": sobre.titulo,
        "token": sobre.token_reclamo or sobre.token_aporte,
        "monto_usd": float(q(monto)),
        "texto": texto,
        **extra,
    }


def procesar_reloj_sobre(db: Session, sobre: Sobre, t: datetime) -> list[dict]:
    """Aplica todo lo que el reloj dispara sobre un sobre bloqueado. Devuelve los eventos para animar."""
    eventos: list[dict] = []
    host = None

    if sobre.estado == Estado.FONDEANDO and t >= sobre.vence_fondeo_en:
        host = bloquear_usuario(db, sobre.creador_id)
        total = sobre.total_recaudado_usd
        sobre.acepta_aportes = False
        if total > 0:
            mover(db, host, Bolsillo.BELO_USD, total, "devolucion_vaca", f"Devolución de {nombre_sobre(sobre)} (venció sin cerrarse)", t, sobre.id)
        sobre.total_devuelto_host_usd = total
        cambiar_estado(db, sobre, Estado.DEVUELTO_TOTAL, f"Venció sin cerrarse: {fmt_usd(total)} devueltos al Host", t)
        texto = f"{mayus(nombre_sobre(sobre))} venció sin completarse. Te devolvimos {fmt_usd(total)} a tu saldo Belo."
        push_host(db, sobre, texto, t)
        # A quienes les llegó el link se les avisa que la vaca venció (y cuándo).
        invitados = db.execute(
            select(MensajeDemo.destinatario_telefono).where(MensajeDemo.url_accion == f"/a/{sobre.token_aporte}").distinct()
        ).scalars().all()
        for tel in invitados:
            enviar_mensaje(
                db, tel, "Belo", Canal.WHATSAPP,
                f"La vaca {nombre_sobre(sobre)} de {host.nombre} venció el {fmt_fecha(sobre.vence_fondeo_en)} sin llegar a la meta. "
                f"Lo que se había juntado ({fmt_usd(total)}) volvió a {host.nombre}. Ya no se puede aportar.",
                t, sobre_token=sobre.token_aporte,
            )
        eventos.append(_evento("devolucion_vaca", sobre, texto, total, destino_slug=host.slug_demo))
        return eventos

    if sobre.estado != Estado.ACTIVO:
        return eventos

    tramos = tramos_de(db, sobre.id)
    receptor_slug = db.execute(select(Usuario.slug_demo).where(Usuario.telefono == sobre.destinatario_telefono)).scalar()
    nombre_dest = sobre.destinatario_nombre or "Tu destinatario"
    for tr in tramos:
        if tr.estado == EstadoTramo.PROGRAMADO and tr.habilitado_en <= t:
            tr.estado = EstadoTramo.DISPONIBLE
            vence_ya = tr.vence_en <= t  # un salto largo del reloj la libera y la vence a la vez: solo se anuncia el clawback
            if not vence_ya:
                eventos.append(
                    _evento("tramo_habilitado", sobre, f"Semana {tr.indice_semana} liberada ({fmt_usd(tr.monto_usd)})", tr.monto_usd,
                            indice_semana=tr.indice_semana, destino_slug=receptor_slug)
                )
            if recordatorios_activos(sobre) and not vence_ya:
                texto = (
                    f"Recordatorio Sobre Belo: ya tienes listos los {fmt_usd(tr.monto_usd)} de la Semana {tr.indice_semana}. "
                    f"Tienes {sobre.dias_gracia_reclamo} días para aceptarlos."
                )
                if sobre.saldo_boveda_usd > 0:
                    texto += f" Tus {fmt_usd(sobre.saldo_boveda_usd)} anteriores siguen guardados."
                whatsapp_receptor(db, sobre, texto, t)
                eventos.append(_evento("recordatorio", sobre, texto, tr.monto_usd, indice_semana=tr.indice_semana, destino_slug=receptor_slug))

        if tr.estado == EstadoTramo.DISPONIBLE and tr.vence_en <= t:
            if host is None:
                host = bloquear_usuario(db, sobre.creador_id)
            tr.estado = EstadoTramo.DEVUELTO
            tr.procesado_en = t
            sobre.total_devuelto_host_usd = q(sobre.total_devuelto_host_usd + tr.monto_usd)
            mover(
                db, host, Bolsillo.BELO_USD, tr.monto_usd, "clawback_tramo",
                f"Clawback Semana {tr.indice_semana} de {nombre_sobre(sobre)}: no se reclamó a tiempo", t, sobre.id,
            )
            texto = (
                f"{nombre_dest} no reclamó la cuota de la Semana {tr.indice_semana} a tiempo. "
                f"Te devolvimos {fmt_usd(tr.monto_usd)} a tu cuenta."
            )
            push_host(db, sobre, texto, t)
            whatsapp_receptor(
                db, sobre,
                f"La cuota de la Semana {tr.indice_semana} ({fmt_usd(tr.monto_usd)}) volvió a {host.nombre} porque venció el plazo. "
                + (f"Tus {fmt_usd(sobre.saldo_boveda_usd)} guardados siguen siendo tuyos." if sobre.saldo_boveda_usd > 0 else ""),
                t,
            )
            eventos.append(
                _evento("clawback_tramo", sobre, texto, tr.monto_usd, indice_semana=tr.indice_semana, destino_slug=host.slug_demo)
            )
        elif tr.estado == EstadoTramo.DISPONIBLE and not tr.alerta_48h_enviada and t >= tr.vence_en - timedelta(hours=48):
            tr.alerta_48h_enviada = True
            if recordatorios_activos(sobre):
                texto = (
                    f"Te quedan menos de 2 días para guardar los {fmt_usd(tr.monto_usd)} de la Semana {tr.indice_semana}. "
                    f"Si no, vuelven a quien te los envió."
                )
                whatsapp_receptor(db, sobre, texto, t)
                eventos.append(_evento("alerta_48h", sobre, texto, tr.monto_usd, indice_semana=tr.indice_semana, destino_slug=receptor_slug))

    estado_antes = sobre.estado
    actualizar_estado_final(db, sobre, t)
    if sobre.estado == Estado.DEVUELTO_TOTAL and estado_antes != sobre.estado:
        push_host(db, sobre, f"{mayus(nombre_sobre(sobre))}: ninguna cuota se reclamó, el 100 % volvió a tu saldo.", t)
    return eventos


def vencer_y_habilitar_pendientes(db: Session, t: datetime | None = None) -> list[dict]:
    """Procesa en lote todos los sobres que el reloj afecta. El llamador hace commit."""
    t = t or ahora(db)
    hay_tramo = exists().where(
        TramoSobre.sobre_id == Sobre.id,
        or_(
            and_(TramoSobre.estado == EstadoTramo.PROGRAMADO, TramoSobre.habilitado_en <= t),
            and_(
                TramoSobre.estado == EstadoTramo.DISPONIBLE,
                or_(TramoSobre.vence_en <= t, and_(TramoSobre.alerta_48h_enviada.is_(False), TramoSobre.vence_en <= t + timedelta(hours=48))),
            ),
        ),
    )
    sobres = (
        db.execute(
            select(Sobre)
            .where(
                or_(
                    and_(Sobre.estado == Estado.FONDEANDO, Sobre.vence_fondeo_en <= t),
                    and_(Sobre.estado == Estado.ACTIVO, hay_tramo),
                )
            )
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

    return {
        "disponible": suma(EstadoTramo.DISPONIBLE),
        "programado": suma(EstadoTramo.PROGRAMADO),
        "aceptado": suma(EstadoTramo.ACEPTADO),
        "devuelto": suma(EstadoTramo.DEVUELTO),
    }


def cuadre_sobre(sobre: Sobre, tramos: list[TramoSobre]) -> dict:
    """Invariante contable del sobre, al centavo.

    total_recaudado = saldo_boveda + total_retirado + Σ DISPONIBLE + Σ PROGRAMADO + total_devuelto_host
                      (+ total_liquidado_host en vacas de cobro, + lo recaudado mientras sigue FONDEANDO).
    """
    d = desglose_tramos(tramos)
    en_fondeo = sobre.total_recaudado_usd if sobre.estado in (Estado.CREADO, Estado.FONDEANDO) else CERO
    derecha = q(
        sobre.saldo_boveda_usd + sobre.total_retirado_usd + d["disponible"] + d["programado"]
        + sobre.total_devuelto_host_usd + sobre.total_liquidado_host_usd + en_fondeo
    )
    return {"ok": derecha == q(sobre.total_recaudado_usd), "total_recaudado_usd": float(sobre.total_recaudado_usd), "suma_partes_usd": float(derecha)}
