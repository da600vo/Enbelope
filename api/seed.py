"""Esquema auto-actualizable y siembra de los 6 actores del escenario demo.

Todos los datos de las personas son inventados (ejemplo.com, documentos ficticios).
"""
import logging
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import Engine, MetaData, inspect, select, text
from sqlalchemy.orm import Session

from .auth import crear_sesion, sesion_valida
from .db import SessionLocal
from .logica import CERO, ahora, mover
from .models import Base, Bolsillo, EstadoSistema, Usuario

log = logging.getLogger("sobre_belo.seed")

TABLAS_REQUERIDAS = ("tramos_sobre", "estado_sistema", "retiros_boveda", "mensajes_demo", "participantes_sobre", "relaciones")
COLUMNAS_REQUERIDAS = {
    "sobres": ("saldo_boveda_usd", "total_liquidado_host_usd", "cancelable", "reclamado_en", "vence_reclamo_en"),
    "usuarios": ("slug_demo", "saldo_efectivo_cop", "perfil_verificado", "tipo_documento"),
    "mensajes_demo": ("remitente_slug", "remitente_telefono"),
    "sesiones": ("nivel",),
    "aportes": ("reembolsado_usd",),
}

# slug: datos + bolsillos iniciales exactos
ACTORES: dict[str, dict] = {
    "carlos": dict(
        nombre="Carlos Castro", nombres="Carlos", apellidos="Castro", telefono="+573001112233", tipo_documento="CC",
        documento="10203040", correo="carlos.castro@ejemplo.com", tiene_cuenta_belo=True, belotag="$carlos.co", pais_iso="CO",
        moneda_local="COP", riel_preferido="BELOTAG", identificador_riel="$carlos.co",
        saldo_usd=Decimal("500.00"), saldo_local=CERO, saldo_efectivo_cop=CERO,
    ),
    "joao": dict(
        nombre="João Silva", nombres="João", apellidos="Silva", telefono="+5511988887777", tipo_documento="CPF",
        documento="39140211804", correo="joao.silva@ejemplo.com", tiene_cuenta_belo=False, belotag=None, pais_iso="BR",
        moneda_local="BRL", riel_preferido="PIX", identificador_riel="CPF 391.402.118-04",
        saldo_usd=CERO, saldo_local=Decimal("1500.00"), saldo_efectivo_cop=CERO,
    ),
    "valentina": dict(
        nombre="Valentina Gómez", nombres="Valentina", apellidos="Gómez", telefono="+573152223344", tipo_documento="CC",
        documento="52123456", correo="valentina.gomez@ejemplo.com", tiene_cuenta_belo=False, belotag=None, pais_iso="CO",
        moneda_local="COP", riel_preferido="BRE_B", identificador_riel="@vale310",
        saldo_usd=CERO, saldo_local=Decimal("800000.00"), saldo_efectivo_cop=CERO,
    ),
    "thiago": dict(
        nombre="Thiago Pérez", nombres="Thiago", apellidos="Pérez", telefono="+5491144445555", tipo_documento="DNI",
        documento="30111222", correo="thiago.perez@ejemplo.com", tiene_cuenta_belo=True, belotag="$thiago.ar", pais_iso="AR",
        moneda_local="ARS", riel_preferido="BELOTAG", identificador_riel="$thiago.ar",
        saldo_usd=Decimal("150.00"), saldo_local=CERO, saldo_efectivo_cop=CERO,
    ),
    "gladys": dict(  # la mamá de Carlos: sin banco ni app
        nombre="Gladys Castro", nombres="Gladys", apellidos="Castro", telefono="+573105550199", tipo_documento="CC",
        documento="43555666", correo=None, tiene_cuenta_belo=False, belotag=None, pais_iso="CO",
        moneda_local="COP", riel_preferido="EFECTIVO", identificador_riel=None,
        saldo_usd=CERO, saldo_local=CERO, saldo_efectivo_cop=CERO,
    ),
    "intruso": dict(
        nombre="Desconocido", nombres=None, apellidos=None, telefono="+573009998888", tipo_documento="CC",
        documento=None, correo=None, tiene_cuenta_belo=False, belotag=None, pais_iso="CO",
        moneda_local="COP", riel_preferido="BRE_B", identificador_riel=None,
        saldo_usd=CERO, saldo_local=CERO, saldo_efectivo_cop=CERO,
    ),
}

BOLSILLOS_SEED = {
    "carlos": (Bolsillo.BELO_USD,),
    "joao": (Bolsillo.LOCAL_FIAT,),
    "valentina": (Bolsillo.LOCAL_FIAT,),
    "thiago": (Bolsillo.BELO_USD,),
    "gladys": (Bolsillo.LOCAL_FIAT, Bolsillo.EFECTIVO_COP),
    "intruso": (Bolsillo.BELO_USD,),
}

# Pagos anteriores de Carlos (para «dividir cuenta»). El saldo inicial se siembra más alto y estos pagos lo dejan en $500.00.
PAGOS_PREVIOS = [
    (5, "Cena en Andrés Carne de Res", Decimal("90.00")),
    (3, "Alojamiento fin de semana", Decimal("60.00")),
    (2, "Taxi del aeropuerto", Decimal("30.00")),
]

# Tokens BELO_APP en texto plano de los perfiles demo (en BD solo queda el hash).
TOKENS_DEMO: dict[str, str] = {}


def esquema_desactualizado(engine: Engine) -> bool:
    insp = inspect(engine)
    tablas = set(insp.get_table_names())
    if any(t not in tablas for t in TABLAS_REQUERIDAS):
        return True
    for tabla, cols in COLUMNAS_REQUERIDAS.items():
        if tabla not in tablas:
            return True
        existentes = {c["name"] for c in insp.get_columns(tabla)}
        if any(c not in existentes for c in cols):
            return True
    return False


def recrear_esquema(engine: Engine) -> None:
    """Borra TODAS las tablas del esquema (incluidas las de versiones viejas) y crea las actuales."""
    viejo = MetaData()
    viejo.reflect(engine)
    viejo.drop_all(engine)
    Base.metadata.create_all(engine)


def asegurar_esquema_actualizado(engine: Engine, demo_mode: bool) -> None:
    if esquema_desactualizado(engine):
        if not demo_mode:
            raise RuntimeError("El esquema de la base está desactualizado; aplica db/schema.sql")
        log.warning("Esquema viejo o vacío: drop_all, create_all y seed")
        recrear_esquema(engine)
        with SessionLocal() as db:
            seed_escenario_demo(db)
            db.commit()
        return
    Base.metadata.create_all(engine)
    if demo_mode:
        with SessionLocal() as db:
            if db.execute(select(Usuario.id).where(Usuario.slug_demo == "carlos")).first() is None:
                seed_escenario_demo(db)
                db.commit()


def seed_escenario_demo(db: Session) -> None:
    """Inserta reloj en Día 0 y los 6 actores con sus asientos iniciales."""
    est = db.get(EstadoSistema, 1)
    if est is None:
        est = EstadoSistema(id=1, reloj_offset_segundos=0, nuevos_belotags_captados=0)
        db.add(est)
    else:
        est.reloj_offset_segundos = 0
        est.nuevos_belotags_captados = 0
    db.flush()
    t = ahora(db)
    est.actualizado_en = t
    col = {Bolsillo.BELO_USD: "saldo_usd", Bolsillo.LOCAL_FIAT: "saldo_local", Bolsillo.EFECTIVO_COP: "saldo_efectivo_cop"}
    for slug, datos in ACTORES.items():
        iniciales = {k: datos[k] for k in ("saldo_usd", "saldo_local", "saldo_efectivo_cop")}
        u = Usuario(
            slug_demo=slug, **{k: v for k, v in datos.items() if not k.startswith("saldo_")},
            perfil_verificado=datos["documento"] is not None, saldo_usd=CERO, saldo_local=CERO, saldo_efectivo_cop=CERO, creado_en=t,
        )
        db.add(u)
        db.flush()
        if slug == "carlos":
            gastado = sum((m for _d, _x, m in PAGOS_PREVIOS), CERO)
            mover(db, u, Bolsillo.BELO_USD, iniciales["saldo_usd"] + gastado, "seed", "Saldo inicial del escenario", t - timedelta(days=6))
            for dias, desc, monto in PAGOS_PREVIOS:
                mover(db, u, Bolsillo.BELO_USD, -monto, "pago", desc, t - timedelta(days=dias))
            continue
        for bolsillo in BOLSILLOS_SEED[slug]:
            mover(db, u, bolsillo, iniciales[col[bolsillo]], "seed", "Saldo inicial del escenario", t)
    TOKENS_DEMO.clear()


def reset_demo(db: Session) -> None:
    """Vacía todas las tablas y vuelve a sembrar (Día 0)."""
    tablas = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    db.execute(text(f"TRUNCATE {tablas} RESTART IDENTITY CASCADE"))
    seed_escenario_demo(db)


def tokens_demo(db: Session) -> dict[str, str]:
    """Sesión BELO_APP lista para cada perfil demo con cuenta Belo (se crea o renueva si hace falta)."""
    perfiles = db.execute(select(Usuario).where(Usuario.slug_demo.is_not(None), Usuario.tiene_cuenta_belo.is_(True))).scalars().all()
    cambios = False
    for u in perfiles:
        if not sesion_valida(db, TOKENS_DEMO.get(u.slug_demo)):
            TOKENS_DEMO[u.slug_demo] = crear_sesion(db, u, "BELO_APP", nivel=2)
            cambios = True
    if cambios:
        db.flush()
    return {u.slug_demo: TOKENS_DEMO[u.slug_demo] for u in perfiles}
