"""Configuración leída de variables de entorno (o del archivo .env en la raíz)."""
import os
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "si", "sí")


DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://sobre:sobre@localhost:5432/sobres")
# SQLAlchemy necesita saber qué driver usar; usamos psycopg 3.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)

# Saldo con el que arranca quien se registra "normal" (no desde un link de sobre).
BONO_BIENVENIDA_USD = Decimal(os.getenv("BONO_BIENVENIDA_USD", "100"))

# Modo demo: el OTP se devuelve en la respuesta (SMS simulado) y existe /demo/*.
DEMO_MODE = _bool("DEMO_MODE", True)

OTP_TTL_MIN = int(os.getenv("OTP_TTL_MIN", "5"))
OTP_MAX_INTENTOS = int(os.getenv("OTP_MAX_INTENTOS", "5"))
SESION_TTL_HORAS = int(os.getenv("SESION_TTL_HORAS", "24"))

# Cada cuántos segundos el proceso de fondo revisa sobres vencidos.
VENCIMIENTO_INTERVALO_SEG = int(os.getenv("VENCIMIENTO_INTERVALO_SEG", "5"))

# Orígenes permitidos si la página se despliega en otro dominio (p. ej. Vercel).
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

WEB_DIR = ROOT / "web"
