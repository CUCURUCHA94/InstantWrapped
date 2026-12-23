"""Importa historial de reproducciones de Spotify desde JSON a PostgreSQL."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import json
import shutil
from pathlib import Path
from typing import Any
#--| Terceros
from psycopg2.extras import execute_values
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from config.settings import settings

importar_logger = logger_personalizado('IMPORTAR_JSON', 'importar.log')

## -- ## -- ## -- ## --| VARIABLES IMPORTANTES |-- ## -- ## -- ## -- ##

#----| Tamaño de lote por defecto para inserción masiva
BATCH_DEF: int = 5000

## -- ## -- ## -- ## --| FUNCIONES PRIVADAS |-- ## -- ## -- ## -- ##


#----| Inserta un lote de eventos en raw.reproducciones con ON CONFLICT
def _insertar_lote_raw(cursor, lote: list[tuple]) -> int:
    """Inserta un lote y devuelve filas realmente insertadas.

    Args:
        cursor: Cursor de psycopg2.
        lote: Lista de tuplas con 15 campos tipados de raw.reproducciones.

    Returns:
        int: Filas insertadas (ignora duplicados por hash_evento).
    """
    if not lote:
        return 0
    sql = """
        INSERT INTO raw.reproducciones (
            ts, platform, ms_played, conn_country,
            master_metadata_track_name, master_metadata_album_artist_name,
            master_metadata_album_album_name, spotify_track_uri,
            reason_start, reason_end, shuffle, skipped,
            offline, offline_timestamp, incognito_mode
        )
        VALUES %s
        ON CONFLICT (hash_evento) DO NOTHING
        RETURNING 1
    """
    filas = execute_values(cursor, sql, lote, page_size=len(lote), fetch=True)
    return len(filas)


#----| Extrae los 15 campos tipados de un evento JSON de Spotify
def _extraer_campos_raw(evento: dict[str, Any]) -> tuple:
    """Convierte un evento JSON en tupla para raw.reproducciones.

    Args:
        evento: Diccionario con claves del historial de Spotify.

    Returns:
        Tupla de 15 valores en el orden de columnas de la tabla.
    """
    return (
        evento.get('ts'),
        evento.get('platform'),
        evento.get('ms_played'),
        evento.get('conn_country'),
        evento.get('master_metadata_track_name'),
        evento.get('master_metadata_album_artist_name'),
        evento.get('master_metadata_album_album_name'),
        evento.get('spotify_track_uri'),
        evento.get('reason_start'),
        evento.get('reason_end'),
        evento.get('shuffle'),
        evento.get('skipped'),
        evento.get('offline'),
        evento.get('offline_timestamp'),
        evento.get('incognito_mode'),
    )


#----| Inserta un lote en una transacción propia y devuelve (leidos, insertados)
def _procesar_lote_transaccion(lote: list[tuple]) -> tuple[int, int]:
    """Ejecuta la inserción de un lote dentro de una transacción."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            insertados = _insertar_lote_raw(cursor, lote)
    return len(lote), insertados


## -- ## -- ## -- ## --| FUNCIONES PUBLICAS |-- ## -- ## -- ## -- ##


#----| Importa lotes compartidos y conserva el resultado de cada archivo
def _importar_directorio(
    ruta_directorio: str | Path,
    tamano_lote: int,
) -> tuple[dict[str, int], dict[Path, tuple[int, int]]]:
    """Devuelve el resumen y las huellas de los archivos completos."""
    if tamano_lote <= 0:
        raise ValueError('El tamaño de lote debe ser positivo')
    ruta = Path(ruta_directorio)
    if not ruta.exists() or not ruta.is_dir():
        importar_logger.error('[IMPORTAR] --> Directorio no existe: %s', ruta)
        raise FileNotFoundError(f'Directorio no encontrado: {ruta}')

    archivos_json = sorted(ruta.glob('*.json'))
    if not archivos_json:
        importar_logger.warning('[IMPORTAR] --> Sin archivos JSON en: %s', ruta)
        return ({'archivos': 0, 'eventos_leidos': 0, 'eventos_insertados': 0,
                'duplicados': 0}, {})

    total_leidos = 0
    total_insertados = 0
    lote: list[tuple] = []
    origenes_lote: list[Path] = []
    leidos_por_archivo: dict[Path, int] = {}
    confirmados: dict[Path, int] = {}
    candidatos: dict[Path, tuple[int, int]] = {}

    for archivo in archivos_json:
        if archivo.is_symlink() or not archivo.is_file():
            importar_logger.warning('[IMPORTAR] --> Archivo no admitido: %s',
                                    archivo.name)
            continue
        try:
            estado = archivo.stat()
            huella = (estado.st_size, estado.st_mtime_ns)
            with open(archivo, 'r', encoding='utf-8') as f:
                datos = json.load(f)
            estado = archivo.stat()
            if huella != (estado.st_size, estado.st_mtime_ns):
                importar_logger.warning('[IMPORTAR] --> Archivo modificado: %s',
                                        archivo.name)
                continue
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            importar_logger.warning('[IMPORTAR] --> Archivo inválido %s: %s',
                                    archivo.name, type(error).__name__)
            continue

        if not isinstance(datos, list):
            importar_logger.warning('[IMPORTAR] --> %s no es lista, se omite', archivo.name)
            continue

        omitidos = 0
        leidos_por_archivo[archivo] = 0
        for evento in datos:
            if not isinstance(evento, dict) or not evento.get('ts'):
                omitidos += 1
                continue
            lote.append(_extraer_campos_raw(evento))
            origenes_lote.append(archivo)
            leidos_por_archivo[archivo] += 1
            if len(lote) >= tamano_lote:
                leidos, insertados = _procesar_lote_transaccion(lote)
                total_leidos += leidos
                total_insertados += insertados
                for origen in origenes_lote:
                    confirmados[origen] = confirmados.get(origen, 0) + 1
                lote = []
                origenes_lote = []

        if omitidos or not datos:
            importar_logger.warning(
                '[IMPORTAR] --> %s conserva el original. Omitidos: %s',
                archivo.name, omitidos)
        else:
            candidatos[archivo] = huella

    if lote:
        leidos, insertados = _procesar_lote_transaccion(lote)
        total_leidos += leidos
        total_insertados += insertados
        for origen in origenes_lote:
            confirmados[origen] = confirmados.get(origen, 0) + 1

    duplicados = total_leidos - total_insertados
    importar_logger.info('[IMPORTAR] --> Archivos: %d, Leidos: %d, Insertados: %d, Duplicados: %d',
                         len(archivos_json), total_leidos, total_insertados, duplicados)
    completos = {
        archivo: huella for archivo, huella in candidatos.items()
        if leidos_por_archivo[archivo] > 0
        and confirmados.get(archivo, 0) == leidos_por_archivo[archivo]
    }
    return ({'archivos': len(archivos_json), 'eventos_leidos': total_leidos,
             'eventos_insertados': total_insertados, 'duplicados': duplicados},
            completos)


#----| Mueve un archivo completo sin reemplazar destinos existentes
def _mover_sin_sobrescribir(archivo: Path, carpeta: Path,
                            huella: tuple[int, int]) -> None:
    """Copia a un nombre libre y retira el origen solo si sigue intacto."""
    estado = archivo.stat()
    if (estado.st_size, estado.st_mtime_ns) != huella or archivo.is_symlink():
        raise OSError('El archivo de origen cambió')
    numero = 0
    while True:
        nombre = (archivo.name if numero == 0 else
                  f'{archivo.stem} ({numero}){archivo.suffix}')
        destino = carpeta / nombre
        try:
            salida = destino.open('xb')
            break
        except FileExistsError:
            numero += 1

    try:
        with salida, archivo.open('rb') as entrada:
            shutil.copyfileobj(entrada, salida)
        estado = archivo.stat()
        if (estado.st_size, estado.st_mtime_ns) != huella:
            raise OSError('El archivo de origen cambió durante la copia')
    except Exception:
        destino.unlink(missing_ok=True)
        raise

    archivo.unlink()
    importar_logger.info('[ARCHIVO_MOVIDO] --> %s -> %s', archivo.name, destino)


## -- ## -- ## -- ## --| FUNCIONES PUBLICAS |-- ## -- ## -- ## -- ##


_CAMPOS_RAW = ('ts', 'platform', 'ms_played', 'conn_country',
               'master_metadata_track_name', 'master_metadata_album_artist_name',
               'master_metadata_album_album_name', 'spotify_track_uri',
               'reason_start', 'reason_end', 'shuffle', 'skipped', 'offline',
               'offline_timestamp', 'incognito_mode')
_TIPOS_RAW = ('text', 'text', 'int', 'text', 'text', 'text', 'text', 'text',
              'text', 'text', 'boolean', 'boolean', 'boolean', 'bigint', 'boolean')
_IDENTIDAD_RAW = {'ts', 'platform', 'ms_played', 'spotify_track_uri'}


def _consolidar_lote(lote: list[tuple]) -> list[tuple]:
    """Agrupa identidades repetidas y conserva las marcas de incógnito."""
    consolidados = {}
    for fila in lote:
        clave = (fila[0] or '', fila[7] or '',
                 '' if fila[2] is None else str(fila[2]), fila[1] or '')
        if clave not in consolidados:
            consolidados[clave] = fila
            continue
        anterior = consolidados[clave]
        nueva = [b if b is not None else a for a, b in zip(anterior, fila)]
        if anterior[-1] is True or fila[-1] is True:
            nueva[-1] = True
        consolidados[clave] = tuple(nueva)
    return list(consolidados.values())


def _procesar_lote_con_correcciones(lote: list[tuple]) -> tuple[int, int]:
    """Confirma filas nuevas y registra correcciones en la misma transacción."""
    lote = _consolidar_lote(lote)
    campos = [c for c in _CAMPOS_RAW if c not in _IDENTIDAD_RAW]
    valores = [
        '(CASE WHEN r.incognito_mode IS TRUE OR v.incognito_mode IS TRUE THEN TRUE '
        'ELSE COALESCE(v.incognito_mode, r.incognito_mode) END)'
        if c == 'incognito_mode' else f'COALESCE(v.{c}, r.{c})' for c in campos
    ]
    asignaciones = ', '.join(f'{c} = {v}' for c, v in zip(campos, valores))
    anteriores = ', '.join(f'r.{c}' for c in campos)
    siguientes = ', '.join(valores)
    columnas = ', '.join(_CAMPOS_RAW)
    plantilla = '(' + ', '.join(f'%s::{tipo}' for tipo in _TIPOS_RAW) + ')'
    sql = f"""
        WITH entrada ({columnas}) AS (VALUES %s), cambios AS (
            UPDATE raw.reproducciones r SET {asignaciones}
            FROM entrada v
            WHERE r.hash_evento = md5(coalesce(v.ts, '') || '|' ||
                coalesce(v.spotify_track_uri, '') || '|' ||
                coalesce(v.ms_played::text, '') || '|' || coalesce(v.platform, ''))
              AND (r.incognito_mode IS NOT TRUE OR v.incognito_mode IS TRUE)
              AND ROW({anteriores}) IS DISTINCT FROM ROW({siguientes})
            RETURNING r.hash_evento
        ), cola AS (
            INSERT INTO procesamiento.cambio_raw (hash_evento)
            SELECT hash_evento FROM cambios ON CONFLICT DO NOTHING
        )
        SELECT count(*) FROM cambios
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            nuevos = _insertar_lote_raw(cursor, lote)
            resultados = execute_values(cursor, sql, lote, template=plantilla,
                                       page_size=len(lote), fetch=True)
            corregidos = resultados[0][0]
    return nuevos, corregidos


#----| Importa una lectura validada sin mover sus archivos
def importar_eventos(eventos: list[dict[str, Any]], tamano_lote: int = BATCH_DEF) -> dict:
    """Importa una lectura validada en lotes idempotentes, sin mover su origen."""
    if tamano_lote <= 0:
        raise ValueError('El tamaño de lote debe ser positivo')
    insertados = corregidos = 0
    for inicio in range(0, len(eventos), tamano_lote):
        lote = [_extraer_campos_raw(e) for e in eventos[inicio:inicio + tamano_lote]]
        nuevos, cambios = _procesar_lote_con_correcciones(lote)
        insertados += nuevos
        corregidos += cambios
    return {'eventos_leidos': len(eventos), 'eventos_insertados': insertados,
            'eventos_corregidos': corregidos,
            'duplicados': len(eventos) - insertados}


#----| Importa archivos JSON de Spotify a raw.reproducciones
def importar_historial_json(
    ruta_directorio: str | Path,
    tamano_lote: int = BATCH_DEF,
) -> dict[str, int]:
    """Importa los JSON y devuelve los conteos de eventos y duplicados.

    Args:
        ruta_directorio: Ruta al directorio con archivos JSON de Spotify.
        tamano_lote: Cantidad de eventos procesados por transacción.
    Returns:
        Dict con archivos, eventos leídos, insertados y duplicados.
    """
    resultado, _ = _importar_directorio(ruta_directorio, tamano_lote)
    return resultado


#----| Entrada principal CLI: importar desde ENTR_DIR y mover a PROC_DIR
def importar_json_entrante(
    carpeta_entrada: Path | None = None,
    carpeta_procesado: Path | None = None,
    mover_procesados: bool = True,
    tamano_lote: int = BATCH_DEF,
) -> int:
    """Importa todos los .json de ENTR_DIR y opcionalmente los mueve a PROC_DIR."""
    origen = Path(carpeta_entrada or settings.ENTR_DIR)
    destino_base = Path(carpeta_procesado or settings.PROC_DIR)
    resultado, completos = _importar_directorio(origen, tamano_lote)

    if mover_procesados and completos:
        if origen.resolve() == destino_base.resolve():
            importar_logger.warning('[IMPORTAR] --> Origen y destino coinciden')
            return resultado['eventos_insertados']
        destino_base.mkdir(parents=True, exist_ok=True)
        for archivo, huella in completos.items():
            try:
                _mover_sin_sobrescribir(archivo, destino_base, huella)
            except OSError as error:
                importar_logger.error('[ARCHIVO_NO_MOVIDO] --> %s: %s',
                                      archivo.name, type(error).__name__)

    return resultado['eventos_insertados']
