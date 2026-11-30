"""Se encarga de pedir los datos a la api de spotify para enriquecer las tablas dim"""
# pylint: disable=too-few-public-methods
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional
import urllib.request
import urllib.parse
import urllib.error
import base64
import json
import random
import time
from email.utils import parsedate_to_datetime
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from config.settings import settings
#----| Variables importantes
api_logger = logger_personalizado('SPOTIFY_API', 'spotify.log')


#TODO: probar y meterle test


#----| Errores específicos de la API de Spotify
class CuotaExcedida(Exception):
    """Indica que Spotify ha agotado la cuota de la aplicación."""

    def __init__(
        self,
        motivo: str,
        peticiones_ultima_hora: int = 0,
        hora_429: str = '',
    ) -> None:
        """Inicializa el error con el conteo de peticiones y la hora del 429.

        Args:
            motivo (str): Cuerpo o descripción devuelta por Spotify.
            peticiones_ultima_hora (int): Peticiones hechas en los últimos 3600s.
            hora_429 (str): Marca temporal ISO del momento del 429.
        """
        self.peticiones_ultima_hora: int = peticiones_ultima_hora
        self.hora_429: str = hora_429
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


#----| Cliente HTTP mínimo con Client Credentials y reintentos
class ClienteSpotify:
    """Cliente sencillo para consultar la API Web de Spotify con reintentos.

    Gestiona la obtención y renovación del token mediante Client Credentials
    y aplica esperas ante respuestas 429 o errores temporales del servidor.
    """

    #----| Constructor de la clase
    def __init__(self, client_id: str, client_secret: str) -> None:
        """Inicializa el cliente con las credenciales de Spotify.

        Args:
            client_id (str): Client ID de la aplicación en Spotify.
            client_secret (str): Client Secret de la aplicación en Spotify.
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
        self._reintentos_cuota: int = 0

    #----| Renovar el token de Spotify
    def _renovar_token(self) -> None:
        """Solicita un nuevo token de acceso mediante Client Credentials."""
        cuerpo = urllib.parse.urlencode({
            'grant_type': 'client_credentials'
        }).encode('utf-8')
        peticion = urllib.request.Request(settings.SPOTIFY_TOKEN_URL,
                                          data=cuerpo,
                                          method='POST')
        credenciales = base64.b64encode(
            f'{self.client_id}:{self.client_secret}'.encode('utf-8')).decode(
                'utf-8')
        peticion.add_header('Authorization', f'Basic {credenciales}')
        peticion.add_header('Content-Type',
                            'application/x-www-form-urlencoded')

        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            datos = json.loads(respuesta.read().decode('utf-8'))

        self.token = datos['access_token']
        #Margen de 60 segundos para evitar usar un token justo al expirar
        self.token_expires = time.time() + int(datos.get('expires_in',
                                                         3600)) - 60

    #----| Espera si se alcanza el límite de peticiones por hora
    def _esperar_si_limite_hora(self) -> None:
        """Duerme hasta que la petición más antigua salga de la ventana de 60 min.

        Respeta SPOTIFY_MAX_POR_HORA y loguea la hora estimada de reanudación.
        """
        ahora = time.time()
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
                time.sleep(espera)

    #----| Obtiene el JSON recibido por la API
    def obtener_json(self,
                     ruta: str,
                     params: Optional[Dict[str, Any]] = None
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
            url = f'{settings.SPOTIFY_API_BASE}{ruta}'
        if params:
            separador = '&' if '?' in url else '?'
            url = f'{url}{separador}{urllib.parse.urlencode(params, doseq=True)}'

        espera_error: float = 2
        espera_limite: float = 2
        intentos_error = 0
        intentos_token = 0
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
                        time.sleep(pausa_minima - transcurrido)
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
                with urllib.request.urlopen(peticion, timeout=30) as respuesta:
                    datos = json.loads(respuesta.read().decode('utf-8'))
                # Petición exitosa: resetea contador de reintentos de cuota
                self._reintentos_cuota = 0
                return datos
            except urllib.error.HTTPError as e:
                if e.code == 404:  #Ruta no encontrada
                    api_logger.warning('[404] --> Ruta no encontrada: %s',
                                       ruta)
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
                        self._reintentos_cuota += 1
                        api_logger.warning(
                            '[CUOTA_EXCEDIDA] --> motivo=%s '
                            'peticiones_ultima_hora=%s reintento=%s/3',
                            cuerpo, peticiones_ultima_hora,
                            self._reintentos_cuota)
                        if self._reintentos_cuota >= 3:
                            raise CuotaExcedida(
                                cuerpo,
                                peticiones_ultima_hora=peticiones_ultima_hora,
                                hora_429=hora_429,
                            )
                        # Duerme 10 minutos antes de reintentar la misma petición
                        api_logger.warning(
                            '[CUOTA_REINTENTO] --> Durmiendo 600s antes de '
                            'reintentar la misma petición (%s/3)',
                            self._reintentos_cuota)
                        time.sleep(600)
                        continue
                    retry_after = e.headers.get('Retry-After')
                    try:
                        espera = (float(retry_after)
                                  if retry_after else espera_limite)
                    except (TypeError, ValueError):
                        try:
                            fecha_reintento = parsedate_to_datetime(retry_after)
                            espera = fecha_reintento.timestamp() - time.time()
                        except (TypeError, ValueError, OverflowError):
                            espera = espera_limite
                    if espera > settings.SPOTIFY_ESPERA_MAX_S:
                        raise EsperaExcesiva(espera)
                    espera = max(0, espera) + random.uniform(1, 3)
                    api_logger.warning(
                        '[RATE_LIMIT_429] --> Esperando %ss en %s',
                        espera, ruta)
                    time.sleep(espera)
                    espera_limite = min(espera_limite * 2, 60)
                    continue
                if e.code == 401:  #Forzamos renovación de token si fue rechazado
                    intentos_token += 1
                    if intentos_token >= 8:
                        raise
                    self.token = None
                    api_logger.warning('[TOKEN_401] --> Renovando token')
                    continue
                if 500 <= e.code < 600:  #Errores temporales del servidor
                    intentos_error += 1
                    if intentos_error >= 8:
                        raise
                    api_logger.warning(
                        '[ERROR_SERVIDOR_%s] --> Reintentando en %ss',
                        e.code, espera_error)
                    time.sleep(espera_error)
                    espera_error = min(espera_error * 2, 60)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                intentos_error += 1
                if intentos_error >= 8:
                    raise
                api_logger.warning(
                    '[ERROR_RED] --> Reintentando en %ss (%s)',
                    espera_error, e)
                time.sleep(espera_error)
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
        while siguiente is not None:
            elementos.extend(siguiente.get('items', []))
            url_siguiente = siguiente.get('next')
            siguiente = (self.obtener_json(url_siguiente)
                         if url_siguiente else None)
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
    return uri.rsplit(':', 1)[-1]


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
    except (CuotaExcedida, EsperaExcesiva):
        raise
    except urllib.error.HTTPError as error:
        cuerpo = error.read().decode('utf-8', errors='replace')
        detalle = f'{error} | url={error.url} | body={cuerpo}'
        api_logger.error(
            '[CACHE_ERROR] --> Falló %s:%s: %s', tipo, spotify_id, detalle)
        estado = 'error'
        respuesta_json = None
        ultimo_error = detalle
    except Exception as error:
        api_logger.error(
            '[CACHE_ERROR] --> Falló %s:%s: %s', tipo, spotify_id, error)
        estado = 'error'
        respuesta_json = None
        ultimo_error = str(error)
    else:
        estado = 'ok' if respuesta is not None else 'no_existe'
        respuesta_json = json.dumps(respuesta) if respuesta is not None else None
        ultimo_error = None

    consulta = """
        UPDATE cache_spotify.peticion
        SET estado = %s,
            respuesta = %s::jsonb,
            ultimo_error = %s,
            intentos = intentos + 1,
            aplicada = FALSE,
            actualizado = NOW()
        WHERE clave = %s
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
          AND (
              ultimo_error IS NULL
              OR (
                  ultimo_error NOT ILIKE '%%QUOTA_EXCEEDED%%'
                  AND ultimo_error NOT ILIKE '%%cuota%%'
              )
          )
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (max_intentos, ))
            return cursor.rowcount