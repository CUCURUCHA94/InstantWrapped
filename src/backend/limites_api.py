"""Limita consultas HTTP por proceso y protege el acceso a PostgreSQL"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import deque
from contextlib import contextmanager
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException
from config.settings import settings
from src.backend.conexdb import consulta_api_solo_lectura


# pylint: disable=too-few-public-methods
class LimitesAPI:
    """Controla concurrencia y frecuencia sin bloquear el hilo HTTP."""

    def __init__(self, concurrencia: int, por_minuto: int, timeout_ms: int):
        if min(concurrencia, por_minuto, timeout_ms) < 1:
            raise ValueError('Los límites de la API deben ser positivos.')
        self._plazas = BoundedSemaphore(concurrencia)
        self._ventana = deque()
        self._bloqueo = Lock()
        self._por_minuto = por_minuto
        self._timeout = timeout_ms

    @contextmanager
    def admitir(self, contar: bool = True):
        """Reserva una plaza y aplica el tiempo máximo a cada sentencia SQL."""
        if not self._plazas.acquire(blocking=False):
            raise HTTPException(503, 'Servicio ocupado.', headers={'Retry-After': '1'})
        try:
            if contar:
                with self._bloqueo:
                    ahora = monotonic()
                    while self._ventana and self._ventana[0] <= ahora - 60:
                        self._ventana.popleft()
                    if len(self._ventana) >= self._por_minuto:
                        raise HTTPException(429, 'Demasiadas consultas.',
                                            headers={'Retry-After': '60'})
                    self._ventana.append(ahora)
            with consulta_api_solo_lectura(self._timeout):
                yield
        finally:
            self._plazas.release()


limites_api = LimitesAPI(settings.API_CONCURRENCIA, settings.API_CONSULTAS_POR_MINUTO,
                        settings.API_TIMEOUT_SQL_MS)
