"""Límites de uso en memoria (un solo proceso por instancia: uvicorn --workers 1).

Dos capas para el asistente:
- Por IP en los endpoints /asistente/*: frena a quien martillea la API (responde 429).
- Presupuesto global de llamadas a Claude: si se agota, el asistente sigue respondiendo con las respuestas
  armadas a partir de los datos (sin IA), así que la demo nunca se rompe y el costo tiene techo.
"""
import os
import threading
import time
from collections import defaultdict, deque


class VentanaDeslizante:
    """Permite como máximo `maximo` eventos por clave en los últimos `segundos`."""

    def __init__(self, maximo: int, segundos: float):
        self.maximo = maximo
        self.segundos = segundos
        self._eventos: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def permitir(self, clave: str = "global") -> bool:
        ahora = time.monotonic()
        with self._lock:
            q = self._eventos[clave]
            while q and ahora - q[0] > self.segundos:
                q.popleft()
            if len(q) >= self.maximo:
                return False
            q.append(ahora)
            if len(self._eventos) > 10_000:  # no crecer sin límite con IPs de una sola visita
                for k in [k for k, v in self._eventos.items() if not v]:
                    del self._eventos[k]
            return True


def _int(nombre: str, defecto: int) -> int:
    try:
        return int(os.getenv(nombre, str(defecto)))
    except ValueError:
        return defecto


# Por IP: preguntas al asistente y verificaciones de mensajes.
ASISTENTE_POR_IP_MIN = VentanaDeslizante(_int("ASISTENTE_POR_IP_MIN", 30), 60)
ASISTENTE_POR_IP_HORA = VentanaDeslizante(_int("ASISTENTE_POR_IP_HORA", 300), 3600)

# Presupuesto global de llamadas a la API de Claude (por instancia).
IA_POR_MINUTO = VentanaDeslizante(_int("IA_MAX_POR_MINUTO", 20), 60)
IA_POR_DIA = VentanaDeslizante(_int("IA_MAX_POR_DIA", 800), 86400)


def permitir_ia() -> bool:
    return IA_POR_MINUTO.permitir() and IA_POR_DIA.permitir()
