"""Importa historial de reproducciones de Spotify desde JSON a PostgreSQL."""

## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import json
from pathlib import Path
from typing import Any
#--| Terceros
import psycopg2
from psycopg2.extras import execute_batch
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado

importar_logger = logger_personalizado('IMPORTAR_JSON', 'importar.log')

## -- ## -- ## -- ## --| FUNCIONES PRIVADAS |-- ## -- ## -- ## -- ##


#----| Obtiene el total actual de filas en raw.reproducciones
def _contar_filas_raw(cursor) -> int:
    """Devuelve el número de filas en raw.reproducciones."""
    cursor.execute('SELECT COUNT(*) FROM raw.reproducciones')
    fila = cursor.fetchone()
    return fila[0] if fila else 0


#----| Inserta un lote de eventos en raw.reproducciones con ON CONFLICT
def _insertar_lote_raw(cursor, lote: list[tuple]) -> int:
    """Inserta un lote y devuelve filas realmente insertadas.

    Args:
        cursor: Cursor de psycopg2.
        lote: Lista de tuplas (ts, json_evento).

    Returns:
        int: Filas insertadas (ignora duplicados por hash_evento).
    """
    sql = """
        INSERT INTO raw.reproducciones (ts, json_evento)
        VALUES (%s, %s)
        ON CONFLICT (hash_evento) DO NOTHING
    """
    antes = _contar_filas_raw(cursor)
    execute_batch(cursor, sql, lote)
    despues = _contar_filas_raw(cursor)
    return despues - antes


## -- ## -- ## -- ## --| FUNCION PUBLICA |-- ## -- ## -- ## -- ##


#----| Importa archivos JSON de historial de Spotify a raw.reproducciones
def importar_historial_json(ruta_directorio: str | Path) -> dict[str, int]:
    """Importa todos los JSON de un directorio a raw.reproducciones.

    Args:
        ruta_directorio: Ruta al directorio con archivos JSON de Spotify.

    Returns:
        Dict con 'archivos', 'eventos_leidos', 'eventos_insertados', 'duplicados'.
    """
    ruta = Path(ruta_directorio)
    if not ruta.exists() or not ruta.is_dir():
        importar_logger.error('[IMPORTAR] --> Directorio no existe: %s', ruta)
        raise FileNotFoundError(f'Directorio no encontrado: {ruta}')

    archivos_json = list(ruta.glob('*.json'))
    if not archivos_json:
        importar_logger.warning('[IMPORTAR] --> Sin archivos JSON en: %s', ruta)
        return {'archivos': 0, 'eventos_leidos': 0, 'eventos_insertados': 0, 'duplicados': 0}

    total_leidos = 0
    total_insertados = 0

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            for archivo in archivos_json:
                try:
                    with open(archivo, 'r', encoding='utf-8') as f:
                        datos = json.load(f)
                except json.JSONDecodeError as e:
                    importar_logger.warning('[IMPORTAR] --> JSON inválido %s: %s', archivo.name, e)
                    continue

                if not isinstance(datos, list):
                    importar_logger.warning('[IMPORTAR] --> %s no es lista, se omite', archivo.name)
                    continue

                lote = []
                for evento in datos:
                    if not isinstance(evento, dict):
                        continue
                    ts = evento.get('ts')
                    if not ts:
                        continue
                    lote.append((ts, json.dumps(evento, ensure_ascii=False)))

                if lote:
                    insertados = _insertar_lote_raw(cursor, lote)
                    total_leidos += len(lote)
                    total_insertados += insertados

    duplicados = total_leidos - total_insertados
    importar_logger.info('[IMPORTAR] --> Archivos: %d, Leidos: %d, Insertados: %d, Duplicados: %d',
                         len(archivos_json), total_leidos, total_insertados, duplicados)
    return {'archivos': len(archivos_json),
            'eventos_leidos': total_leidos,
            'eventos_insertados': total_insertados,
            'duplicados': duplicados}