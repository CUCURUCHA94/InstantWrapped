"""Autenticación, permisos y límites de consulta de la API privada."""
from collections import deque
from contextlib import contextmanager
import hashlib
import hmac
import json
import re
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config.settings import settings
from src.backend.conexdb import consulta_api_solo_lectura

PERMISOS_API = frozenset({
    'health', 'analisis:general', 'analisis:temporal', 'artistas:listar',
    'artistas:estadisticas', 'canciones:listar', 'canciones:estadisticas',
    'albumes:listar', 'albumes:estadisticas',
})
esquema_bearer = HTTPBearer(auto_error=False)


#----| Valida la configuración antes de aceptar peticiones
def cargar_clientes(configuracion: str, requerida: bool = False) -> dict[str, frozenset[str]]:
    """Indexa permisos por SHA-256 del token. Una cadena vacía conserva el modo anterior."""
    if configuracion == '':
        if requerida:
            raise ValueError('La autenticación requiere configurar clientes privados.')
        return {}
    try:
        datos = json.loads(configuracion)
    except (ValueError, TypeError):
        raise ValueError('API_CLIENTES_JSON no contiene JSON válido.') from None
    if not isinstance(datos, dict) or not datos:
        raise ValueError('API_CLIENTES_JSON debe contener al menos un cliente.')
    clientes = {}
    for nombre, cliente in datos.items():
        if (not isinstance(nombre, str) or not nombre.strip()
                or not isinstance(cliente, dict)
                or set(cliente) != {'token_sha256', 'permisos'}):
            raise ValueError('La configuración de un cliente de API es inválida.')
        resumen = cliente['token_sha256']
        permisos = cliente['permisos']
        if (not isinstance(resumen, str)
                or not re.fullmatch(r'[0-9a-f]{64}', resumen)
                or resumen in clientes):
            raise ValueError('Los hashes de los clientes deben ser SHA-256 únicos.')
        if (not isinstance(permisos, list) or not permisos
                or any(not isinstance(p, str) or p not in PERMISOS_API
                       for p in permisos)):
            raise ValueError('Un cliente contiene permisos de API inválidos.')
        clientes[resumen] = frozenset(permisos)
    return clientes


# La opción solo llega al servicio del perfil miniweb, cuyo puerto Compose se
# publica en 127.0.0.1. El servicio API habitual conserva la autenticación.
CLIENTES_API = ({} if settings.IW_MINIWEB_LOCAL else
                cargar_clientes(settings.API_CLIENTES_JSON, settings.API_AUTH_REQUERIDA))


#----| Comprueba el token y el permiso antes de consultar datos
def requerir_permiso(permiso: str):
    """Crea una dependencia de FastAPI para una operación de lectura."""
    if permiso not in PERMISOS_API:
        raise ValueError('Permiso de API desconocido.')

    def comprobar(
        credenciales: HTTPAuthorizationCredentials | None = Security(esquema_bearer),
    ) -> None:
        """Valida las credenciales cuando la autenticación está configurada."""
        if not CLIENTES_API:
            return
        permisos = None
        if credenciales is not None:
            resumen = hashlib.sha256(credenciales.credentials.encode('utf-8')).hexdigest()
            for esperado, autorizados in CLIENTES_API.items():
                if hmac.compare_digest(resumen, esperado):
                    permisos = autorizados
        if permisos is None:
            raise HTTPException(
                status_code=401, detail='Autenticación requerida.',
                headers={'WWW-Authenticate': 'Bearer'},
            )
        if permiso not in permisos:
            raise HTTPException(status_code=403, detail='Permiso insuficiente.')

    return comprobar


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
