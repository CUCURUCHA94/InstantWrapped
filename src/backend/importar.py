"""Se encarga de la importación de todos los datos a la BD"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List, Optional, Tuple
from pathlib import Path
import shutil
import json
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from config.settings import settings

#----| Variables importantes
importar_logger = logger_personalizado('IMPORTAR_JSON', 'importar.log')
BATCH_DEF: int = 5000


#TODO: Hacer inicialización del esquema
#TODO: Filtrado de los datos (menor <15s + >7m etc.)


#----| Evitar sobrescribir archivos con el mismo nombre en PROC_DIR
def obtener_ruta_destino(carpeta_destino: Path, nombre_archivo: str) -> Path:
    """Devuelve una ruta en carpeta_destino que sobrescribiendo si ya existe.

    Args:
        carpeta_destino (Path): Carpeta donde se moverá el archivo procesado.
        nombre_archivo (str): Nombre original del archivo.
    Returns:
        Path: Ruta final disponible sin colisión de nombres.
    """
    destino = carpeta_destino / nombre_archivo
    if destino.exists():
        destino.unlink()
    return destino


#----| Transformación de un registro JSON a tupla para raw.reproducciones
def mapear_reproduccion(registro: Dict[str, Any]) -> Optional[Tuple[Any, ...]]:
    """Convierte un objeto JSON de reproducción a la tupla esperada por raw.reproducciones.

    Args:
        registro (Dict[str, Any]): Diccionario con los campos de una reproducción.
    Returns:
        Optional[Tuple[Any, ...]]: Tupla ordenada de columnas o None si falta 'ts'.
    """
    ts: Optional[str] = registro.get('ts')
    if not ts:
        return None

    return (ts, registro.get('platform'), registro.get('ms_played'),
            registro.get('conn_country'),
            registro.get('master_metadata_track_name'),
            registro.get('master_metadata_album_artist_name'),
            registro.get('master_metadata_album_album_name'),
            registro.get('spotify_track_uri'), registro.get('reason_start'),
            registro.get('reason_end'), registro.get('shuffle'),
            registro.get('skipped'), registro.get('offline'),
            registro.get('offline_timestamp'), registro.get('incognito_mode'))


#----| Inserción por lotes en PostgreSQL
def insertar_lote_reproducciones(lote: List[Tuple[Any, ...]]) -> int:
    """Inserta un lote de reproducciones en raw.reproducciones.

    Args:
        lote (List[Tuple[Any, ...]]): Lista de tuplas listas para insertar.
    Returns:
        int: Cantidad de filas enviadas en el lote.
    """
    if not lote:
        return 0
    consulta: str = """
        INSERT INTO raw.reproducciones (
            ts,
            platform,
            ms_played,
            conn_country,
            master_metadata_track_name,
            master_metadata_album_artist_name,
            master_metadata_album_album_name,
            spotify_track_uri,
            reason_start,
            reason_end,
            shuffle,
            skipped,
            offline,
            offline_timestamp,
            incognito_mode)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.executemany(consulta, lote)
    return len(lote)


#----| Procesamiento de un archivo JSON completo en bloques
def importar_archivo_json(ruta_archivo: Path,
                            tamano_lote: int = BATCH_DEF) -> int:
    """Lee un archivo JSON en bloques e inserta sus reproducciones en raw.reproducciones.

    Args:
        ruta_archivo (Path): Ruta del archivo JSON a procesar.
        tamano_lote (int): Número máximo de registros por lote de inserción.
    Returns:
        int: Total de reproducciones insertadas desde este archivo.
    """
    with ruta_archivo.open('r', encoding='utf-8') as archivo:
        contenido = json.load(archivo)
    if not isinstance(contenido, list):
        importar_logger.warning(
            '[FORMATO_INVALIDO] --> %s no contiene una lista JSON',
            ruta_archivo)
        return 0

    insertadas_archivo: int = 0
    lote: List[Tuple[Any, ...]] = []

    for elemento in contenido:
        if not isinstance(elemento, dict):
            continue
        fila = mapear_reproduccion(elemento)
        if fila is None:
            continue
        lote.append(fila)
        if len(lote) >= tamano_lote:
            insertadas_archivo += insertar_lote_reproducciones(lote)
            lote.clear()
    if lote:
        insertadas_archivo += insertar_lote_reproducciones(lote)
        lote.clear()
    importar_logger.info(
        '[ARCHIVO_IMPORTADO] --> %s: %s reproducciones',
        ruta_archivo.name, insertadas_archivo
    )
    return insertadas_archivo


#----| Entrada principal: recorrer ENTR_DIR y mover a PROC_DIR
def importar_json_entrante(carpeta_entrada: Optional[Path] = None,
                            carpeta_procesado: Optional[Path] = None,
                            mover_procesados: bool = True,
                            tamano_lote: int = BATCH_DEF) -> int:
    """Importa todos los archivos .json de ENTR_DIR y opcionalmente los mueve a PROC_DIR.

    Args:
        carpeta_entrada (Optional[Path]): Carpeta origen; por defecto usa settings.ENTR_DIR.
        carpeta_procesado (Optional[Path]): Carpeta destino; por defecto usa settings.PROC_DIR.
        mover_procesados (bool): Si es True, mueve cada archivo tras insertarlo sin error.
        tamano_lote (int): Tamaño de cada lote de inserción en base de datos.
    Returns:
        int: Total acumulado de reproducciones insertadas en todos los archivos.
    """
    origen = Path(carpeta_entrada or settings.ENTR_DIR)
    destino_base = Path(carpeta_procesado or settings.PROC_DIR)
    archivos_json = sorted(origen.glob('*.json'))
    if not archivos_json:
        importar_logger.info(
            '[SIN_ARCHIVOS] --> No hay archivos .json en %s', origen)
        return 0

    total_insertadas: int = 0
    importar_logger.info(
        '[INICIO_IMPORTACION] --> Archivos encontrados: %s', len(archivos_json))
    for archivo in archivos_json:
        insertadas = importar_archivo_json(archivo, tamano_lote=tamano_lote)
        total_insertadas += insertadas

        if mover_procesados:
            ruta_final = obtener_ruta_destino(destino_base, archivo.name)
            shutil.move(str(archivo), str(ruta_final))
            importar_logger.info(
                '[ARCHIVO_MOVIDO] --> %s -> %s',
                archivo.name, ruta_final)
    importar_logger.info(
        '[FIN_IMPORTACION] --> Total reproducciones insertadas: %s', total_insertadas
    )
    return total_insertadas
