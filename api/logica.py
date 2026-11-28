"""Reglas de negocio: máquina de estados del sobre, movimientos de saldo y vencimientos.

Todas las funciones que mueven plata esperan que el llamador tenga la fila del sobre
bloqueada (SELECT ... FOR UPDATE) y que haga commit al final.
"""
import secrets
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Estado, EventoSobre, Movimiento, Notificacion, Sobre, Usuario

# CREADO -> RECIBIENDO_APORTES -> LISTO -> RECLAMADO
#   └──────(simple)─────────────> LISTO
# RECIBIENDO_APORTES / LISTO -> VENCIDO -> DEVUELTO
TRANSICIONES: dict[str, set[str]] = {
    Estado.CREADO: {Estado.RECIBIENDO_APORTES, Estado.LISTO, Estado.VENCIDO},
    Estado.RECIBIENDO_APORTES: {Estado.LISTO, Estado.VENCIDO},
    Estado.LISTO: {Estado.RECLAMADO, Estado.VENCIDO},
    Estado.VENCIDO: {Estado.DEVUELTO},
    Estado.RECLAMADO: set(),
    Estado.DEVUELTO: set(),
}


class TransicionInvalida(Exception):
    pass


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def nuevo_token() -> str:
    return secrets.token_urlsafe(9)  # 12 caracteres, no adivinable


def registrar_creacion(db: Session, sobre: Sobre) -> None:
    """Primer evento del historial (None -> CREADO). El sobre ya debe tener id (flush)."""
    db.add(EventoSobre(sobre_id=sobre.id, estado_anterior=None, estado_nuevo=Estado.CREADO, detalle="Sobre creado"))


def cambiar_estado(db: Session, sobre: Sobre, nuevo: str, detalle: str = "") -> None:
    anterior = sobre.estado
    if nuevo not in TRANSICIONES.get(anterior, set()):
        raise TransicionInvalida(f"{anterior} -> {nuevo} no está permitido")
    sobre.estado = nuevo
    db.add(EventoSobre(sobre_id=sobre.id, estado_anterior=anterior, estado_nuevo=nuevo, detalle=detalle))


def mover_saldo(
    db: Session, usuario: Usuario, monto: Decimal, tipo: str, descripcion: str, sobre_id: int | None = None
) -> None:
    """Suma (o resta, si `monto` es negativo) al saldo y lo deja en el libro de movimientos.

    `usuario` debe estar bloqueado con FOR UPDATE si hay riesgo de concurrencia.
    """
    nuevo_saldo = usuario.saldo_usd + monto
    if nuevo_saldo < 0:
        raise ValueError("Saldo insuficiente")
    usuario.saldo_usd = nuevo_saldo
    db.add(
        Movimiento(
            usuario_id=usuario.id,
            sobre_id=sobre_id,
            tipo=tipo,
            monto_usd=monto,
            saldo_resultante_usd=nuevo_saldo,
            descripcion=descripcion,
        )
    )


def notificar(db: Session, usuario_id: int, mensaje: str, sobre_id: int | None = None) -> None:
    db.add(Notificacion(usuario_id=usuario_id, sobre_id=sobre_id, mensaje=mensaje))


def bloquear_usuario(db: Session, usuario_id: int) -> Usuario:
    return db.execute(select(Usuario).where(Usuario.id == usuario_id).with_for_update()).scalar_one()


def nombre_sobre(sobre: Sobre) -> str:
    return f"«{sobre.titulo}»" if sobre.titulo else ("tu vaca" if sobre.tipo == "vaca" else "tu sobre")


def vencer_si_corresponde(db: Session, sobre: Sobre) -> bool:
    """Si el sobre está activo y ya pasó su fecha, lo pasa a VENCIDO y devuelve la plata al creador.

    Los aportantes no tienen cuenta Belo, así que todo lo acumulado vuelve al creador.
    """
    if sobre.estado not in Estado.ACTIVOS or sobre.vence_en > ahora():
        return False
    cambiar_estado(db, sobre, Estado.VENCIDO, "Nadie lo reclamó a tiempo")
    sobre.acepta_aportes = False
    total = sobre.total_usd
    if total > 0:
        creador = bloquear_usuario(db, sobre.creador_id)
        mover_saldo(db, creador, total, "devolucion", f"Devolución de {nombre_sobre(sobre)}", sobre.id)
    cambiar_estado(db, sobre, Estado.DEVUELTO, f"USD {total} devueltos al creador")
    notificar(
        db,
        sobre.creador_id,
        f"⏰ {nombre_sobre(sobre).capitalize()} venció sin ser reclamado. Te devolvimos USD {total}.",
        sobre.id,
    )
    return True


def vencer_pendientes(db: Session) -> int:
    """Revisa en lote los sobres activos cuya fecha ya pasó. Lo llama el proceso de fondo."""
    sobres = (
        db.execute(
            select(Sobre)
            .where(Sobre.estado.in_(Estado.ACTIVOS), Sobre.vence_en <= ahora())
            .with_for_update(skip_locked=True)
            .limit(100)
        )
        .scalars()
        .all()
    )
    n = sum(1 for s in sobres if vencer_si_corresponde(db, s))
    db.commit()
    return n
