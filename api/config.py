"""Configuración leída de variables de entorno (o del archivo .env en la raíz)."""
import os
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

# Modo demo: existen /demo/*, los perfiles sembrados y el código OTP se guarda visible
# en mensajes_demo para pintarlo en el SMS del celular simulado (nunca en la respuesta HTTP).
DEMO_MODE = _bool("DEMO_MODE", True)

OTP_TTL_MIN = int(os.getenv("OTP_TTL_MIN", "10"))
OTP_MAX_INTENTOS = int(os.getenv("OTP_MAX_INTENTOS", "5"))
# En horas del reloj virtual: 30 días para que la máquina del tiempo (+7/+14 días) no expulse a nadie.
SESION_TTL_HORAS = int(os.getenv("SESION_TTL_HORAS", str(24 * 30)))
# Quien abre un sobre sin cuenta Belo tiene 15 minutos de sesión (como las páginas de pago); para volver pide otro código.
SESION_PORTADOR_MIN = int(os.getenv("SESION_PORTADOR_MIN", "15"))

# Cada cuántos segundos el proceso de fondo revisa tramos por liberar/vencer y vacas vencidas.
VENCIMIENTO_INTERVALO_SEG = int(os.getenv("VENCIMIENTO_INTERVALO_SEG", "5"))

# Orígenes permitidos si la página se despliega en otro dominio.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

# Puerto en el que corre uvicorn (para armar el link de la red local en los QR).
PUERTO = int(os.getenv("PUERTO", "8000"))

WEB_DIR = ROOT / "web"
