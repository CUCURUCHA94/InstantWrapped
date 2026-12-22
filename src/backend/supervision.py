"""Interpreta y supervisa las esperas indicadas por cada proveedor"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from logging import Logger
import math
import threading
import time
from typing import Callable, Optional


#----| Espera HTTP compartida
def obtener_espera(cabecera: Optional[str]) -> Optional[float]:
    """Interpreta Retry-After en segundos o como fecha HTTP."""
    if not cabecera:
        return None
    try:
        segundos = float(cabecera)
    except ValueError:
        try:
            segundos = parsedate_to_datetime(cabecera).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, segundos) if math.isfinite(segundos) else None


#----| Reanudación interrumpible sin compartir colas ni credenciales
def esperar_reanudacion(hasta: datetime, logger: Logger,
                        esperar: Optional[Callable] = None) -> bool:
    """Devuelve falso si se interrumpe la espera del proveedor."""
    esperar = esperar or threading.Event().wait
    segundos = max(0, (hasta - datetime.now(timezone.utc)).total_seconds())
    logger.info('[REANUDACION] --> espera=%s segundos', segundos)
    return not esperar(segundos)
