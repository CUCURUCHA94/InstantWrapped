"""Reanuda el enriquecimiento cuando termina una espera de Spotify"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timezone
import threading
#--| Mis imports
from src.backend.logs import logger_personalizado
from src.backend.spotify.enriquecimiento import ejecutar_enriquecimiento
from src.backend.spotify.estado import obtener_pausa

supervisor_logger = logger_personalizado('SPOTIFY_SUPERVISOR', 'spotify.log')


def supervisar(limite_canciones=None, catalogo=False, esperar=None) -> int:
    """Reanuda esperas con fecha y avisa por log si hace falta intervenir."""
    esperar = esperar or threading.Event().wait
    while True:
        codigo = ejecutar_enriquecimiento(limite_canciones, catalogo)
        if codigo != 3:
            if codigo not in (0, 130):
                supervisor_logger.error('[REVISION_NECESARIA] --> código=%s', codigo)
            return codigo
        pausa = obtener_pausa()
        if not pausa or pausa['reanudar_desde'] is None:
            supervisor_logger.error(
                '[REVISION_NECESARIA] --> acceso, credenciales o cuota sin fecha')
            return codigo
        segundos = max(0, (pausa['reanudar_desde'] -
                            datetime.now(timezone.utc)).total_seconds())
        supervisor_logger.info('[REANUDACION] --> espera=%s segundos', segundos)
        if esperar(segundos):
            return 130
