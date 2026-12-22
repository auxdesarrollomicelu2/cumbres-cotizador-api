"""Protección contra reservas duplicadas (en memoria, por proceso).

Si GHL reenvía una solicitud (por ejemplo, porque se agotó su espera), la segunda vez
se responde lo mismo que la primera en lugar de crear otra reserva.

Límites que hay que conocer:
- Vive en la memoria del proceso: se pierde al reiniciar y no se comparte entre procesos.
  Por eso el Procfile usa un solo proceso de gunicorn (con hilos).
- Es la primera línea de defensa; la segunda es que cada cabaña tiene un solo cuarto, así que
  una segunda reserva igual encontraría la cabaña sin cupo al recotizar.
"""
import threading
import time
from typing import Callable, Optional


class IdempotencyGuard:
    def __init__(self, ttl_seconds: float = 900, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict = {}

    def _purge(self, now: float) -> None:
        for key in [k for k, e in self._entries.items() if now - e["at"] > self._ttl]:
            del self._entries[key]

    def begin(self, key: str):
        """('new', None) si puede seguir; ('running', None) si ya hay una igual en curso;
        ('done', resultado) si ya se resolvió."""
        with self._lock:
            now = self._clock()
            self._purge(now)
            entry = self._entries.get(key)
            if entry is None:
                self._entries[key] = {"state": "running", "at": now, "result": None}
                return "new", None
            if entry["state"] == "running":
                return "running", None
            return "done", entry["result"]

    def finish(self, key: str, result: dict) -> None:
        with self._lock:
            self._entries[key] = {"state": "done", "at": self._clock(), "result": result}

    def release(self, key: str) -> None:
        """Libera la clave (la solicitud no llegó a crear nada y se puede reintentar)."""
        with self._lock:
            self._entries.pop(key, None)
