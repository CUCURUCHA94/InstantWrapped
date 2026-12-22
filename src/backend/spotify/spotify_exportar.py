"""Exporta e importa la caché de Spotify y exporta tablas de análisis a CSV."""
#----| IMPORTS
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json
import re
import tempfile
import uuid

from psycopg2.extras import Json

from config.settings import settings
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado


export_logger = logger_personalizado('SPOTIFY_EXPORT', 'spotify.log')
BATCH_DEF: int = 500
TABLAS_CSV: Tuple[str, ...] = (
    'dim_cancion',
    'dim_artista',
    'dim_album',
    'artista_cancion',
    'cancion_album',
    'album_artista',
    'catalogo_album',
    'catalogo_cancion',
)
CAMPOS_CACHE: Tuple[str, ...] = (
    'clave',
    'tipo',
    'spotify_id',
    'estado',
    'respuesta',
    'intentos',
    'ultimo_error',
    'prioridad',
)
_CAMPOS_VERSION_2 = ('aplicada', 'creado', 'actualizado')
_TIPOS_CACHE = ('track', 'artist', 'artist_albums', 'album_tracks')


def _directorio_exportacion() -> Path:
    """Obtiene el directorio configurado para exports de Spotify.

    Returns:
        Path: Directorio de exportación configurado.
    """
    directorio = getattr(settings, 'SPOTIFY_EXPORT_DIR',
                         settings.DATA_DIR / 'spotify_exports')
    return Path(directorio)


#----| Exportar la caché completa a JSONL
def exportar_cache(destino: Optional[Path] = None) -> Path:
    """Exporta toda la caché de Spotify a JSONL sin cargarla completa en memoria.

    Args:
        destino (Optional[Path]): Carpeta de destino; por defecto usa
            settings.SPOTIFY_EXPORT_DIR.
    Returns:
        Path: Ruta del archivo JSONL creado.
    """
    carpeta = Path(destino) if destino is not None else _directorio_exportacion()
    carpeta.mkdir(parents=True, exist_ok=True)
    marca_tiempo = datetime.now().strftime('%Y%m%d_%H%M%S')
    ruta_final = carpeta / f'cache_{marca_tiempo}_{uuid.uuid4().hex}.jsonl'

    archivo_temporal = tempfile.NamedTemporaryFile(
        mode='w',
        encoding='utf-8',
        newline='\n',
        dir=carpeta,
        prefix=f'.{ruta_final.name}.',
        suffix='.tmp',
        delete=False,
    )
    ruta_temporal = Path(archivo_temporal.name)
    try:
        with archivo_temporal:
            with gestionar_conexion() as conexion:
                nombre_cursor = f'spotify_export_{uuid.uuid4().hex}'
                with conexion.cursor(name=nombre_cursor) as cursor:
                    cursor.itersize = 1000
                    cursor.execute(
                        """
                        SELECT clave, tipo, spotify_id, estado, respuesta,
                               intentos, ultimo_error, prioridad, aplicada,
                               creado, actualizado
                        FROM cache_spotify.peticion
                        """
                    )
                    while True:
                        filas = cursor.fetchmany(cursor.itersize)
                        if not filas:
                            break
                        for fila in filas:
                            registro: Dict[str, Any] = dict(
                                zip(CAMPOS_CACHE + _CAMPOS_VERSION_2, fila))
                            registro['version_formato'] = 2
                            registro['ultimo_error'] = _error_exportable(
                                registro.get('ultimo_error'))
                            archivo_temporal.write(
                                json.dumps(registro, ensure_ascii=False,
                                           default=str) + '\n')

        if ruta_final.exists():
            raise FileExistsError('Ya existe una exportación con ese nombre')
        ruta_temporal.rename(ruta_final)
    except Exception:
        ruta_temporal.unlink(missing_ok=True)
        raise

    export_logger.info('[CACHE_EXPORTADA] --> %s', ruta_final)
    return ruta_final


def _error_exportable(error: Any) -> Optional[str]:
    """Conserva únicamente códigos de error conocidos."""
    if isinstance(error, str) and (
            error in ('ValueError', 'TypeError', 'URLError', 'TimeoutError',
                      'ConnectionError', 'DATOS_INCOMPLETOS')
            or re.fullmatch(r'HTTP [1-5][0-9]{2}', error)):
        return error
    return None


def _insertar_lote_cache(lote: List[Tuple[Any, ...]]) -> int:
    """Inserta o actualiza un lote de registros de caché.

    Args:
        lote (List[Tuple[Any, ...]]): Filas preparadas para el upsert.
    Returns:
        int: Número de filas procesadas.
    """
    if not lote:
        return 0

    consulta = """
        INSERT INTO cache_spotify.peticion AS existente (
            clave, tipo, spotify_id, estado, respuesta, intentos,
            ultimo_error, prioridad, aplicada, creado, actualizado
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, FALSE,
                COALESCE(%s::timestamp, NOW()), COALESCE(%s::timestamp, NOW()))
        ON CONFLICT (clave) DO UPDATE SET
            estado = EXCLUDED.estado,
            respuesta = EXCLUDED.respuesta,
            intentos = GREATEST(existente.intentos, EXCLUDED.intentos),
            ultimo_error = NULL,
            prioridad = GREATEST(existente.prioridad, EXCLUDED.prioridad),
            aplicada = FALSE,
            actualizado = EXCLUDED.actualizado
        WHERE existente.estado IN ('pendiente', 'error')
            AND NOT existente.aplicada
            AND EXCLUDED.estado = 'ok'
            AND jsonb_typeof(EXCLUDED.respuesta) = 'object'
            AND EXCLUDED.respuesta <> '{}'::jsonb
            AND EXCLUDED.actualizado > existente.actualizado
            AND %s
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.executemany(consulta, lote)
            insertadas = cursor.rowcount
    return insertadas


def _preparar_registro(registro: dict, permitir_legacy: bool) -> tuple | None:
    """Valida el formato y prepara una importación conservadora."""
    if not set(CAMPOS_CACHE).issubset(registro):
        raise ValueError('faltan campos requeridos')
    version = registro.get('version_formato', 1)
    if version not in (1, 2):
        raise ValueError('versión desconocida')
    if version == 1 and not permitir_legacy:
        return None
    tipo, identificador = registro['tipo'], registro['spotify_id']
    if (tipo not in _TIPOS_CACHE or not isinstance(identificador, str)
            or not identificador.isalnum()
            or registro['clave'] != f'{tipo}:{identificador}'
            or registro['estado'] not in ('pendiente', 'ok', 'no_existe', 'error')):
        raise ValueError('identidad o estado inválido')
    respuesta = registro['respuesta']
    if registro['estado'] == 'ok' and (
            not isinstance(respuesta, dict) or not respuesta):
        raise ValueError('respuesta resuelta inválida')
    if version == 2:
        if (not set(_CAMPOS_VERSION_2).issubset(registro)
                or not isinstance(registro['aplicada'], bool)):
            raise ValueError('faltan datos de reanudación')
        for campo in ('creado', 'actualizado'):
            try:
                datetime.fromisoformat(registro[campo])
            except (TypeError, ValueError):
                raise ValueError('fecha inválida') from None
    valores = [registro[campo] for campo in CAMPOS_CACHE]
    valores[4] = Json(respuesta if registro['estado'] == 'ok' else None)
    valores[6] = _error_exportable(registro['ultimo_error'])
    valores.extend((registro.get('creado') if version == 2 else None,
                    registro.get('actualizado') if version == 2 else None,
                    version == 2))
    return tuple(valores)


#----| Importar JSONL por lotes
def importar_cache(ruta: Path, permitir_legacy: bool = False) -> int:
    """Importa un JSONL sin sustituir avances más recientes.

    Args:
        ruta (Path): Ruta al archivo JSONL que se va a importar.
        permitir_legacy (bool): Permite insertar registros antiguos ausentes.
    Returns:
        int: Número de registros insertados o actualizados.
    """
    total_importadas: int = 0
    lote: List[Tuple[Any, ...]] = []

    with Path(ruta).open('r', encoding='utf-8') as archivo:
        for numero_linea, linea in enumerate(archivo, start=1):
            try:
                registro = json.loads(linea)
                if not isinstance(registro, dict):
                    raise ValueError('el registro no es un objeto JSON')
                valores = _preparar_registro(registro, permitir_legacy)
                if valores is None:
                    continue
            except (json.JSONDecodeError, ValueError) as error:
                export_logger.warning(
                    '[LINEA_JSONL_INVALIDA] --> %s:%s (%s)',
                    ruta, numero_linea, error)
                continue

            lote.append(valores)
            if len(lote) == BATCH_DEF:
                total_importadas += _insertar_lote_cache(lote)
                lote.clear()

    if lote:
        total_importadas += _insertar_lote_cache(lote)

    export_logger.info(
        '[CACHE_IMPORTADA] --> %s: %s registros', ruta, total_importadas)
    return total_importadas


#----| Exportar tablas de análisis a CSV
def exportar_csv(carpeta: Optional[Path] = None) -> Path:
    """Exporta las tablas de análisis indicadas a CSV con cabecera.

    Args:
        carpeta (Optional[Path]): Carpeta base para los exports; por defecto
            usa settings.SPOTIFY_EXPORT_DIR.
    Returns:
        Path: Carpeta fechada que contiene los CSV.
    """
    carpeta_base = (Path(carpeta) if carpeta is not None else
                    _directorio_exportacion())
    marca_tiempo = datetime.now().strftime('%Y%m%d_%H%M%S')
    carpeta_destino = carpeta_base / f'csv_{marca_tiempo}_{uuid.uuid4().hex}'
    carpeta_destino.mkdir(parents=True, exist_ok=False)

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            for tabla in TABLAS_CSV:
                ruta_csv = carpeta_destino / f'{tabla}.csv'
                consulta = (
                    f'COPY analisis.{tabla} TO STDOUT '
                    'WITH (FORMAT CSV, HEADER TRUE)'
                )
                with ruta_csv.open('x', encoding='utf-8', newline='') as archivo:
                    cursor.copy_expert(consulta, archivo)

    export_logger.info('[CSV_EXPORTADOS] --> %s', carpeta_destino)
    return carpeta_destino
