"""Se encarga de pedir los datos a la api de spotify para enriquecer las tablas dim"""
# pylint: disable=too-few-public-methods
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from collections import deque
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional
import math
import posixpath
import threading
import urllib.request
import urllib.parse
import urllib.error
import base64
import json
import time
from email.utils import parsedate_to_datetime
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from config.settings import settings
from src.backend.spotify.estado import obtener_pausa
#----| Variables importantes
api_logger = logger_personalizado('SPOTIFY_API', 'spotify.log')


#----| Errores específicos de la API de Spotify
class CuotaExcedida(Exception):
    """Indica que Spotify ha agotado la cuota de la aplicación."""

    def __init__(
        self,
        motivo: str,
        peticiones_ultima_hora: int = 0,
        hora_429: str = '',
        segundos: Optional[float] = None,
    ) -> None:
        """Inicializa el error con el conteo de peticiones y la hora del 429.

        Args:
            motivo (str): Cuerpo o descripción devuelta por Spotify.
            peticiones_ultima_hora (int): Peticiones hechas en los últimos 3600s.
            hora_429 (str): Marca temporal ISO del momento del 429.
            segundos (Optional[float]): Espera indicada por Spotify.
        """
        self.peticiones_ultima_hora: int = peticiones_ultima_hora
        self.hora_429: str = hora_429
        self.segundos: Optional[float] = segundos
        super().__init__(motivo)


class EsperaExcesiva(Exception):
    """Indica que Spotify ha solicitado una espera demasiado larga."""

    def __init__(self, segundos: float) -> None:
        """Inicializa el error con la duración de espera solicitada.

        Args:
            segundos (float): Segundos que Spotify indicó esperar.
        """
        self.segundos: float = segundos
        super().__init__(f'Espera de Spotify demasiado larga: {segundos}s')


class PermisoSpotify(Exception):
    """Indica que Spotify rechazó los permisos de la aplicación."""


#----| Validación de destinos y esperas
def _validar_url_api(url: str) -> str:
    """Valida que un destino pertenezca a la API configurada."""
    base = urllib.parse.urlsplit(settings.SPOTIFY_API_BASE)
    destino = urllib.parse.urlsplit(url)
    ruta = urllib.parse.unquote(destino.path)
    ruta_base = base.path.rstrip('/')
    if (destino.scheme not in ('http', 'https')
            or destino.scheme != base.scheme
            or destino.netloc.lower() != base.netloc.lower()
            or destino.username is not None or destino.password is not None
            or destino.fragment or '\\' in ruta
            or '..' in ruta.split('/')
            or not (ruta == ruta_base or ruta.startswith(ruta_base + '/'))
            or posixpath.normpath(ruta) != ruta.rstrip('/')):
        raise ValueError('Destino de Spotify no permitido')
    return url


def _obtener_espera(cabecera: Optional[str]) -> Optional[float]:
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


class _RedireccionSpotify(urllib.request.HTTPRedirectHandler):
    """Impide enviar autorización a un destino ajeno a la API."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Valida la redirección antes de delegar su tratamiento."""
        _validar_url_api(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    """Evita reenviar las credenciales del token mediante redirecciones."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Rechaza la redirección de la petición de credenciales."""
        return None


#----| Cliente HTTP mínimo con Client Credentials y reintentos
class ClienteSpotify:
    """Cliente sencillo para consultar la API Web de Spotify con reintentos.

    Gestiona la obtención y renovación del token mediante Client Credentials
    y aplica esperas ante respuestas 429 o errores temporales del servidor.
    """

    #----| Constructor de la clase
    def __init__(self, client_id: str, client_secret: str,
                 evento_parada: Optional[threading.Event] = None,
                 registrar_espera: Optional[Callable[[float], None]] = None
                 ) -> None:
        """Inicializa el cliente con las credenciales de Spotify.

        Args:
            client_id (str): Client ID de la aplicación en Spotify.
            client_secret (str): Client Secret de la aplicación en Spotify.
            evento_parada (Optional[threading.Event]): Señal de interrupción.
        Returns:
            None: Inicializa los atributos internos del cliente.
        """
        self.client_id: str = client_id
        self.client_secret: str = client_secret
        self.token: Optional[str] = None
        self.token_expires: float = 0.0
        self.requests_made: int = 0
        self._ultima_peticion: float = 0.0
        self._timestamps_peticiones: Deque[float] = deque()
        self._evento_parada = evento_parada
        self._registrar_espera = registrar_espera
        self._abridor = urllib.request.build_opener(_RedireccionSpotify())
        self._abridor_token = urllib.request.build_opener(_SinRedireccion())

    #----| Espera interrumpible
    def _esperar(self, segundos: float) -> None:
        """Espera sin impedir una parada solicitada."""
        if self._evento_parada is None:
            time.sleep(segundos)
        elif self._evento_parada.wait(segundos):
            raise InterruptedError('Parada solicitada')

    #----| Renovar el token de Spotify
    def _renovar_token(self) -> None:
        """Solicita un nuevo token de acceso mediante Client Credentials."""
        cuerpo = urllib.parse.urlencode({
            'grant_type': 'client_credentials'
        }).encode('utf-8')
        peticion = urllib.request.Request(settings.SPOTIFY_TOKEN_URL,
                                          data=cuerpo, method='POST')
        credenciales = base64.b64encode(
            f'{self.client_id}:{self.client_secret}'.encode('utf-8')).decode(
                'utf-8')
        peticion.add_header('Authorization', f'Basic {credenciales}')
        peticion.add_header('Content-Type',
                            'application/x-www-form-urlencoded')

        try:
            with self._abridor_token.open(peticion, timeout=30) as respuesta:
                datos = json.loads(respuesta.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            if 300 <= error.code < 500 and error.code != 429:
                raise PermisoSpotify('Autenticación de Spotify rechazada') from None
            raise

        self.token = datos['access_token']
        #Margen de 60 segundos para evitar usar un token justo al expirar
        self.token_expires = time.time() + int(datos.get('expires_in', 3600)) - 60

    #----| Espera si se alcanza el límite de peticiones por hora
    def _esperar_si_limite_hora(self) -> None:
        """Duerme hasta que la petición más antigua salga de la ventana de 60 min.

        Respeta SPOTIFY_MAX_POR_HORA y loguea la hora estimada de reanudación.
        """
        ahora = time.time()
        if settings.SPOTIFY_MAX_POR_HORA <= 0:
            raise ValueError('SPOTIFY_MAX_POR_HORA debe ser positivo')
        hace_una_hora = ahora - 3600
        while (self._timestamps_peticiones
                and self._timestamps_peticiones[0] < hace_una_hora):
            self._timestamps_peticiones.popleft()

        if len(self._timestamps_peticiones) >= settings.SPOTIFY_MAX_POR_HORA:
            mas_antigua = self._timestamps_peticiones[0]
            reanudacion = mas_antigua + 3600
            espera = reanudacion - ahora
            if espera > 0:
                hora_reanudacion = datetime.fromtimestamp(reanudacion).strftime(
                    '%H:%M:%S')
                api_logger.warning(
                    '[LIMITE_HORA] --> Alcanzado %s peticiones/hora. '
                    'Durmiendo %.1fs hasta %s',
                    settings.SPOTIFY_MAX_POR_HORA, espera, hora_reanudacion)
                raise EsperaExcesiva(espera)

    #----| Obtiene el JSON recibido por la API
    def obtener_json(self, ruta: str, params: Optional[Dict[str, Any]] = None
                    ) -> Optional[Dict[str, Any]]:
        """Ejecuta un GET contra la API de Spotify y devuelve el JSON parseado.

        Args:
            ruta (str): Ruta relativa del endpoint, por ejemplo '/tracks/<id>'.
            params (Optional[Dict[str, Any]]): Parámetros de la petición.
        Returns:
            Optional[Dict[str, Any]]: Diccionario con la respuesta o None si devuelve 404.
        """
        if ruta.startswith(('http://', 'https://')):
            url: str = ruta
        else:
            if not ruta.startswith('/') or ruta.startswith('//'):
                raise ValueError('Ruta de Spotify no válida')
            url = f'{settings.SPOTIFY_API_BASE}{ruta}'
        _validar_url_api(url)
        if params:
            separador = '&' if '?' in url else '?'
            url = f'{url}{separador}{urllib.parse.urlencode(params, doseq=True)}'

        espera_error: float = 2
        espera_limite: float = 2
        intentos_error = 0
        intentos_token = 0
        intentos_limite = 0
        while True:
            try:
                if not self.token or time.time() >= self.token_expires:
                    self._renovar_token()
                # Espera si se alcanzó el límite por hora antes de la petición
                self._esperar_si_limite_hora()
                ahora_mono = time.monotonic()
                pausa_minima = max(1.0, settings.SPOTIFY_PAUSA_S)
                if self._ultima_peticion > 0:
                    transcurrido = ahora_mono - self._ultima_peticion
                    if transcurrido < pausa_minima:
                        self._esperar(pausa_minima - transcurrido)
                self._ultima_peticion = time.monotonic()
                peticion = urllib.request.Request(url)
                peticion.add_header('Authorization', f'Bearer {self.token}')
                self.requests_made += 1
                ahora_wall = time.time()
                self._timestamps_peticiones.append(ahora_wall)
                hace_una_hora = ahora_wall - 3600
                while (self._timestamps_peticiones
                        and self._timestamps_peticiones[0] < hace_una_hora):
                    self._timestamps_peticiones.popleft()
                with self._abridor.open(peticion, timeout=30) as respuesta:
                    datos = json.loads(respuesta.read().decode('utf-8'))
                return datos
            except urllib.error.HTTPError as e:
                if e.code == 404:  #Ruta no encontrada
                    api_logger.warning('[404] --> Recurso no encontrado')
                    return None
                if e.code == 429:  #Limite de peticiones
                    cuerpo = e.read().decode('utf-8', errors='replace')
                    if 'QUOTA_EXCEEDED' in cuerpo.upper():
                        ahora_429 = time.time()
                        hace_una_hora = ahora_429 - 3600
                        peticiones_ultima_hora = sum(
                            1 for ts in self._timestamps_peticiones
                            if ts >= hace_una_hora)
                        hora_429 = datetime.now().astimezone().isoformat(
                            timespec='seconds')
                        api_logger.warning(
                            '[CUOTA_EXCEDIDA] --> peticiones_ultima_hora=%s',
                            peticiones_ultima_hora)
                        raise CuotaExcedida(
                            'Cuota de Spotify agotada',
                            peticiones_ultima_hora=peticiones_ultima_hora,
                            hora_429=hora_429,
                            segundos=_obtener_espera(
                                (e.headers or {}).get('Retry-After')),
                        ) from None
                    espera = _obtener_espera(
                        (e.headers or {}).get('Retry-After'))
                    if espera is None:
                        espera = espera_limite
                    if espera > settings.SPOTIFY_ESPERA_MAX_S:
                        raise EsperaExcesiva(espera)
                    intentos_limite += 1
                    if intentos_limite >= 5:
                        raise EsperaExcesiva(espera)
                    api_logger.warning(
                        '[RATE_LIMIT_429] --> Esperando %ss', espera)
                    if self._registrar_espera is not None:
                        self._registrar_espera(espera)
                    self._esperar(espera)
                    espera_limite = min(espera_limite * 2, 60)
                    continue
                if e.code == 401:  #Forzamos renovación de token si fue rechazado
                    intentos_token += 1
                    if intentos_token >= 2:
                        raise PermisoSpotify('Token de Spotify rechazado') from None
                    self.token = None
                    api_logger.warning('[TOKEN_401] --> Renovando token')
                    continue
                if e.code == 403:
                    raise PermisoSpotify('Permisos de Spotify insuficientes') from None
                if 500 <= e.code < 600:  #Errores temporales del servidor
                    intentos_error += 1
                    if intentos_error >= 8:
                        raise
                    api_logger.warning(
                        '[ERROR_SERVIDOR_%s] --> Reintentando en %ss',
                        e.code, espera_error)
                    self._esperar(espera_error)
                    espera_error = min(espera_error * 2, 60)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                intentos_error += 1
                if intentos_error >= 8:
                    raise
                api_logger.warning(
                    '[ERROR_RED] --> Reintentando en %ss (%s)',
                    espera_error, type(e).__name__)
                self._esperar(espera_error)
                espera_error = min(espera_error * 2, 60)

    #----| Recuperación de todos los elementos de una respuesta paginada
    def obtener_paginado(
            self,
            ruta: str,
            params: Optional[Dict[str, Any]] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """Recorre una colección hasta que no exista una página siguiente.

        Args:
            ruta (str): Ruta relativa del endpoint.
            params (Optional[Dict[str, Any]]): Parámetros iniciales de la petición.
        Returns:
            Optional[List[Dict[str, Any]]]: Elementos concatenados o None si el primer GET devuelve 404.
        """
        parametros = dict(params or {})
        parametros.setdefault('limit', 50)
        respuesta = self.obtener_json(ruta, parametros)
        if respuesta is None:
            return None

        elementos: List[Dict[str, Any]] = []
        siguiente = respuesta
        visitadas = set()
        total = respuesta.get('total')
        while True:
            if not isinstance(siguiente, dict) or not isinstance(
                    siguiente.get('items'), list):
                raise ValueError('Página de Spotify incompleta')
            elementos.extend(siguiente['items'])
            url_siguiente = siguiente.get('next')
            if not url_siguiente:
                break
            if not isinstance(url_siguiente, str) or url_siguiente in visitadas:
                raise ValueError('Paginación de Spotify no válida')
            _validar_url_api(url_siguiente)
            visitadas.add(url_siguiente)
            siguiente = self.obtener_json(url_siguiente)
        if isinstance(total, int) and len(elementos) != total:
            raise ValueError('Cobertura de Spotify incompleta')
        return elementos


#----| Extracción de IDs desde URI
def extraer_id_spotify(uri: Optional[str], prefijo: str) -> Optional[str]:
    """Extrae el identificador alfanumérico final de una URI de Spotify.

    Args:
        uri (Optional[str]): URI completa, por ejemplo 'spotify:track:123abc'.
        prefijo (str): Prefijo esperado, por ejemplo 'spotify:track:'.
    Returns:
        Optional[str]: ID extraído o None si la URI no coincide con el prefijo.
    """
    if not uri or not uri.startswith(prefijo):
        return None
    identificador = uri[len(prefijo):]
    return identificador if identificador.isalnum() else None


#----| Operaciones de caché en PostgreSQL
def encolar(tipo: str, spotify_id: str, prioridad: int = 0) -> None:
    """Añade una petición a la cola o aumenta su prioridad existente.

    Args:
        tipo (str): Tipo de recurso Spotify.
        spotify_id (str): Identificador del recurso Spotify.
        prioridad (int): Prioridad de procesamiento.
    Returns:
        None: Inserta o actualiza la prioridad de la petición.
    """
    consulta = """
        INSERT INTO cache_spotify.peticion AS existente (
            clave, tipo, spotify_id, estado, intentos, prioridad, aplicada,
            creado, actualizado
        )
        VALUES (%s, %s, %s, 'pendiente', 0, %s, FALSE, NOW(), NOW())
        ON CONFLICT (clave) DO UPDATE SET
            prioridad = GREATEST(existente.prioridad, EXCLUDED.prioridad)
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (
                f'{tipo}:{spotify_id}',
                tipo,
                spotify_id,
                prioridad,
            ))


def siguientes_pendientes(tipo: str, limite: int) -> List[str]:
    """Obtiene identificadores pendientes en orden de prioridad y antigüedad.

    Args:
        tipo (str): Tipo de recurso Spotify.
        limite (int): Máximo de identificadores a devolver.
    Returns:
        List[str]: Identificadores de las peticiones pendientes.
    """
    consulta = """
        SELECT spotify_id
        FROM cache_spotify.peticion
        WHERE tipo = %s AND estado = 'pendiente'
        ORDER BY prioridad DESC, creado ASC
        LIMIT %s
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (tipo, limite))
            filas = cursor.fetchall()
    return [fila[0] for fila in filas]


def _respuesta_completa(tipo: str, respuesta: Any, spotify_id: str) -> bool:
    """Comprueba los datos esenciales antes de resolver una petición."""
    if not isinstance(respuesta, dict):
        return False
    if tipo in ('track', 'artist'):
        return (respuesta.get('id') == spotify_id
                and isinstance(respuesta.get('name'), str)
                and bool(respuesta['name'].strip()))
    items = respuesta.get('items')
    return (isinstance(items, list) and all(
        isinstance(item, dict) and (item.get('id') or item.get('uri'))
        and isinstance(item.get('name'), str) and item['name'].strip()
        for item in items))


def consultar_y_cachear(cliente: ClienteSpotify, tipo: str,
                        spotify_id: str) -> str:
    """Consulta un recurso Spotify y persiste el resultado en la caché.

    Args:
        cliente (ClienteSpotify): Cliente que consulta la API.
        tipo (str): Tipo de recurso Spotify.
        spotify_id (str): Identificador del recurso Spotify.
    Returns:
        str: Estado guardado para la petición.
    """
    try:
        if tipo == 'track':
            respuesta = cliente.obtener_json(f'/tracks/{spotify_id}')
        elif tipo == 'artist':
            respuesta = cliente.obtener_json(f'/artists/{spotify_id}')
        elif tipo == 'artist_albums':
            elementos = cliente.obtener_paginado(
                f'/artists/{spotify_id}/albums',
                {
                    'include_groups': 'album,single,compilation',
                    'limit': 10,
                },
            )
            respuesta = {'items': elementos} if elementos is not None else None
        elif tipo == 'album_tracks':
            elementos = cliente.obtener_paginado(
                f'/albums/{spotify_id}/tracks')
            respuesta = {'items': elementos} if elementos is not None else None
        else:
            raise ValueError(f'Tipo de petición Spotify no válido: {tipo}')
    except (CuotaExcedida, EsperaExcesiva) as error:
        segundos = error.segundos
        marca = ('ESPERA_SPOTIFY:%s' % math.ceil(time.time() + segundos)
                 if segundos is not None else 'CUOTA_EXCEDIDA')
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute("""
                    UPDATE cache_spotify.peticion
                    SET ultimo_error = %s, intentos = intentos + 1,
                        actualizado = NOW()
                    WHERE clave = %s AND estado = 'pendiente'
                """, (marca, f'{tipo}:{spotify_id}'))
        raise
    except (PermisoSpotify, InterruptedError):
        raise
    except urllib.error.HTTPError as error:
        detalle = f'HTTP {error.code}'
        api_logger.error(
            '[CACHE_ERROR] --> Falló %s:%s: %s', tipo, spotify_id, detalle)
        estado = 'error'
        respuesta_json = None
        ultimo_error = detalle
    except Exception as error:
        api_logger.error(
            '[CACHE_ERROR] --> Falló %s:%s: %s',
            tipo, spotify_id, type(error).__name__)
        estado = 'error'
        respuesta_json = None
        ultimo_error = type(error).__name__
    else:
        if respuesta is None:
            estado, respuesta_json, ultimo_error = 'no_existe', None, None
        elif not _respuesta_completa(tipo, respuesta, spotify_id):
            estado, respuesta_json, ultimo_error = (
                'error', None, 'DATOS_INCOMPLETOS')
        else:
            estado, respuesta_json, ultimo_error = (
                'ok', json.dumps(respuesta), None)

    consulta = """
        UPDATE cache_spotify.peticion
        SET estado = %s,
            respuesta = %s::jsonb,
            ultimo_error = %s,
            intentos = intentos + 1,
            aplicada = FALSE,
            actualizado = NOW()
        WHERE clave = %s
          AND estado = 'pendiente'
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (
                estado,
                respuesta_json,
                ultimo_error,
                f'{tipo}:{spotify_id}',
            ))
    return estado


#----| Recupera la espera persistida sin modificar la cola
def _comprobar_espera_cache() -> None:
    """Respeta la espera de Spotify al reanudar el enriquecimiento."""
    pausa = obtener_pausa()
    if not pausa:
        return
    if pausa['reanudar_desde'] is not None:
        segundos = (pausa['reanudar_desde'] -
                    datetime.now().astimezone()).total_seconds()
        if segundos > 0:
            raise EsperaExcesiva(segundos)
    elif pausa['motivo'] == 'acceso_denegado':
        raise PermisoSpotify('Acceso a Spotify pendiente de revisión')
    else:
        raise CuotaExcedida('Cuota sin espera indicada')


def reintentar_errores(max_intentos: int = 3) -> int:
    """Devuelve a pendiente las peticiones que aún admiten reintentos.

    Args:
        max_intentos (int): Límite exclusivo de intentos para reintentar.
    Returns:
        int: Número de filas que volvieron a estado pendiente.
    """
    consulta = """
        UPDATE cache_spotify.peticion
        SET estado = 'pendiente', actualizado = NOW()
        WHERE estado = 'error'
            AND intentos < %s
            AND (ultimo_error IN ('URLError', 'TimeoutError', 'ConnectionError')
                 OR ultimo_error ~ '^HTTP 5[0-9]{2}$')
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (max_intentos, ))
            return cursor.rowcount
