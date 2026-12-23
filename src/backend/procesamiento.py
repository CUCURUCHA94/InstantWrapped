"""Importa JSON estables y conserva publicaciones locales recuperables"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import time
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.conexdb import gestionar_conexion
from src.backend.importar import BATCH_DEF, importar_eventos
from src.backend.logs import logger_personalizado
from src.backend.procesamiento_sql import publicar

procesamiento_logger = logger_personalizado('PROCESAMIENTO', 'procesamiento.log')
MAX_ARCHIVO = 256 * 1024 * 1024
TEXTOS = {'platform': 100, 'conn_country': 50, 'master_metadata_track_name': 255,
          'master_metadata_album_artist_name': 255, 'master_metadata_album_album_name': 255,
          'spotify_track_uri': 255, 'reason_start': 50, 'reason_end': 50}
BOOLEANOS = ('shuffle', 'skipped', 'offline', 'incognito_mode')


def leer_archivo_estable(ruta: Path, espera: int, ahora: float | None = None):
    """Lee una sola versión estable de un archivo regular, sin modificarlo."""
    if espera < 0:
        raise ValueError('La espera de estabilidad no puede ser negativa.')
    if ruta.is_symlink() or not ruta.is_file():
        return None
    antes = ruta.stat()
    if (time.time() if ahora is None else ahora) - antes.st_mtime < espera:
        return None
    if antes.st_size > MAX_ARCHIVO:
        raise ValueError('El archivo supera el límite de 256 MiB.')
    with ruta.open('rb') as archivo:
        contenido = archivo.read(MAX_ARCHIVO + 1)
    despues = ruta.stat()
    if (ruta.is_symlink() or len(contenido) != antes.st_size
            or (antes.st_size, antes.st_mtime_ns, antes.st_ino)
            != (despues.st_size, despues.st_mtime_ns, despues.st_ino)):
        return None
    return sha256(contenido).hexdigest(), contenido


def validar_historial(contenido: bytes) -> list[dict]:
    """Valida los campos que PostgreSQL recibe antes de insertar un lote."""
    try:
        datos = json.loads(contenido.decode('utf-8-sig'))
    except (UnicodeError, ValueError):
        raise ValueError('JSON inválido.') from None
    if not isinstance(datos, list):
        raise ValueError('El historial debe ser una lista.')
    for evento in datos:
        if not isinstance(evento, dict):
            raise ValueError('El historial contiene un evento inválido.')
        ts = evento.get('ts')
        if not isinstance(ts, str) or len(ts) > 50 or len(ts) < 16:
            raise ValueError('La fecha de un evento es inválida.')
        try:
            datetime.fromisoformat(ts.replace('Z', '+00:00'))
        except ValueError:
            raise ValueError('La fecha de un evento es inválida.') from None
        for campo, limite in TEXTOS.items():
            valor = evento.get(campo)
            if valor is not None and (not isinstance(valor, str) or len(valor) > limite):
                raise ValueError('Un campo de texto es inválido.')
        for campo in BOOLEANOS:
            if evento.get(campo) is not None and not isinstance(evento[campo], bool):
                raise ValueError('Un campo booleano es inválido.')
        for campo, limite in (('ms_played', 2**31 - 1), ('offline_timestamp', 2**63 - 1)):
            valor = evento.get(campo)
            if valor is not None and (not isinstance(valor, int) or isinstance(valor, bool)
                                      or not -limite - 1 <= valor <= limite):
                raise ValueError('Un campo numérico es inválido.')
    return datos


def _registrar(conexion, huella: str, nombre: str, estado: str,
               error: str | None = None) -> None:
    """Confirma el estado técnico sin guardar el contenido del archivo."""
    with conexion.cursor() as cursor:
        cursor.execute("""
            INSERT INTO procesamiento.archivo (sha256, nombre, estado, error)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (sha256) DO UPDATE SET nombre = EXCLUDED.nombre,
                estado = EXCLUDED.estado, error = EXCLUDED.error, actualizado = now()
        """, (huella, nombre, estado, error))
    conexion.commit()


def _estado_archivo(conexion, huella: str) -> tuple | None:
    """Consulta si el contenido ya fue publicado o rechazado por formato."""
    with conexion.cursor() as cursor:
        cursor.execute('SELECT estado, error FROM procesamiento.archivo WHERE sha256 = %s',
                       (huella,))
        return cursor.fetchone()


def ejecutar_procesamiento(entrada: Path, zona: str = settings.ZONA_HORARIA,
                           zona_origen: str = settings.ZONA_ORIGEN, estabilidad: int = 10,
                           lote: int = BATCH_DEF, reconstruir: bool = False) -> dict:
    """Procesa una pasada bajo un bloqueo de sesión y publica solo al completar."""
    ZoneInfo(zona)
    ZoneInfo(zona_origen)
    if estabilidad < 0 or lote < 1 or not entrada.is_dir():
        raise ValueError('Entrada, estabilidad o lote inválidos.')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(184721, 160)')
            if not cursor.fetchone()[0]:
                raise ValueError('Ya hay un procesamiento activo.')
        conexion.commit()
        pendientes = []
        resultado = {'archivos_importados': 0, 'archivos_invalidos': 0,
                     'archivos_inestables': 0, 'eventos_insertados': 0, 'eventos_corregidos': 0}
        vistos = set()
        try:
            for ruta in sorted(entrada.glob('*.json')):
                try:
                    lectura = leer_archivo_estable(ruta, estabilidad)
                except (OSError, ValueError):
                    resultado['archivos_invalidos'] += 1
                    continue
                if lectura is None:
                    resultado['archivos_inestables'] += 1
                    continue
                huella, contenido = lectura
                if huella in vistos:
                    continue
                vistos.add(huella)
                estado = _estado_archivo(conexion, huella)
                if estado in (('publicado', None), ('error', 'archivo_invalido')):
                    continue
                try:
                    eventos = validar_historial(contenido)
                except ValueError:
                    _registrar(conexion, huella, ruta.name, 'error', 'archivo_invalido')
                    resultado['archivos_invalidos'] += 1
                    continue
                _registrar(conexion, huella, ruta.name, 'en_proceso')
                pendientes.append((huella, ruta.name))
                try:
                    importacion = importar_eventos(eventos, lote)
                except Exception:
                    _registrar(conexion, huella, ruta.name, 'error', 'importacion_fallida')
                    raise
                resultado['archivos_importados'] += 1
                resultado['eventos_insertados'] += importacion['eventos_insertados']
                resultado['eventos_corregidos'] += importacion['eventos_corregidos']
            conexion.commit()
            try:
                resultado.update(publicar(conexion, zona, zona_origen, reconstruir))
                with conexion.cursor() as cursor:
                    for huella, _ in pendientes:
                        cursor.execute("""
                            UPDATE procesamiento.archivo SET estado = 'publicado', error = NULL,
                                actualizado = now() WHERE sha256 = %s
                        """, (huella,))
                conexion.commit()
            except Exception:
                conexion.rollback()
                for huella, nombre in pendientes:
                    _registrar(conexion, huella, nombre, 'error', 'publicacion_fallida')
                raise
            procesamiento_logger.info('[PROCESAMIENTO] --> versión=%s días=%s',
                                      resultado['version'], resultado['dias_actualizados'])
            return resultado
        finally:
            conexion.rollback()
            with conexion.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_unlock(184721, 160)')
            conexion.commit()


def estado_procesamiento() -> dict:
    """Devuelve el estado local sin leer los historiales de entrada."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT version, zona, zona_origen, publicada '
                           'FROM procesamiento.publicacion WHERE id')
            publicacion = cursor.fetchone()
            cursor.execute('SELECT estado, count(*) FROM procesamiento.archivo GROUP BY estado')
            archivos = dict(cursor.fetchall())
            cursor.execute("""
                SELECT nombre, error FROM procesamiento.archivo
                WHERE estado = 'error' ORDER BY actualizado DESC LIMIT 20
            """)
            errores = [{'archivo': nombre, 'error': error} for nombre, error in cursor.fetchall()]
    return {'publicacion': (dict(zip(('version', 'zona', 'zona_origen', 'publicada'), publicacion))
                            if publicacion else None), 'archivos': archivos, 'errores': errores}


def resumen_publicado(desde=None, hasta=None) -> dict:
    """Lee los días de la última publicación coherente."""
    if desde and hasta and desde > hasta:
        raise ValueError('El intervalo está invertido.')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            cursor.execute('SELECT version FROM procesamiento.publicacion WHERE id')
            version = cursor.fetchone()
            if not version:
                raise ValueError('Todavía no hay una publicación local.')
            cursor.execute("""
                SELECT fecha, reproducciones, tiempo_ms, canciones, artistas, sesiones_iniciadas
                FROM procesamiento.dia WHERE (%s::date IS NULL OR fecha >= %s)
                  AND (%s::date IS NULL OR fecha <= %s) ORDER BY fecha
            """, (desde, desde, hasta, hasta))
            campos = ('fecha', 'reproducciones', 'tiempo_ms', 'canciones',
                      'artistas', 'sesiones_iniciadas')
            dias = [dict(zip(campos, fila)) for fila in cursor.fetchall()]
    return {'version': version[0], 'dias': dias}


def vigilar(entrada: Path, intervalo: int = 30, **opciones) -> None:
    """Reintenta pasadas locales hasta que el propietario detiene el proceso."""
    if intervalo < 1:
        raise ValueError('El intervalo debe ser positivo.')
    while True:
        try:
            ejecutar_procesamiento(entrada, **opciones)
        except Exception as error:
            procesamiento_logger.error('[VIGILANCIA] --> Fallo de tipo %s', type(error).__name__)
        time.sleep(intervalo)
