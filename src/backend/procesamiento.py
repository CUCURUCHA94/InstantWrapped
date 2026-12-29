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
from src.backend.importar import (
    BATCH_DEF, _mover_sin_sobrescribir, importar_eventos,
)
from src.backend.logs import logger_personalizado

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


def _transformar_pendientes(cursor) -> int:
    """Reutiliza la transformación histórica sobre las filas aún no publicadas."""
    cursor.execute("""
        CREATE TEMP TABLE iw_lote ON COMMIT DROP AS
        SELECT r.* FROM raw.v_reproducciones_validas r
        WHERE r.spotify_track_uri ~ '^spotify:track:[A-Za-z0-9]{22}$'
          AND (NOT EXISTS (SELECT 1 FROM analisis.reproduccion a
                           WHERE a.hash_evento = r.hash_evento)
               OR EXISTS (SELECT 1 FROM procesamiento.cambio_raw c
                          WHERE c.hash_evento = r.hash_evento))
    """)
    cursor.execute('SELECT count(*) FROM iw_lote')
    cantidad = cursor.fetchone()[0]
    if cantidad:
        sql = (settings.SQL_DIR / '3_transformacion.sql').read_text(encoding='utf-8')
        cursor.execute(sql.replace('raw.v_reproducciones_validas', 'pg_temp.iw_lote'))
        cursor.execute("""
            UPDATE analisis.reproduccion a SET
                instante_original = r.ts::timestamptz,
                id_cancion = coalesce((SELECT c.id_cancion FROM analisis.dim_cancion c
                    WHERE c.uri_original = r.spotify_track_uri), a.id_cancion),
                id_contexto = (SELECT d.id_contexto FROM analisis.dim_contexto d
                    WHERE d.shuffle IS NOT DISTINCT FROM r.shuffle
                      AND d.skipped IS NOT DISTINCT FROM r.skipped
                      AND d.incognito = coalesce(r.incognito_mode, false)
                      AND d.reason_start IS NOT DISTINCT FROM r.reason_start
                      AND d.reason_end IS NOT DISTINCT FROM r.reason_end
                      AND d.conn_country IS NOT DISTINCT FROM r.conn_country
                      AND d.platform IS NOT DISTINCT FROM r.platform
                    ORDER BY d.id_contexto LIMIT 1)
            FROM iw_lote r WHERE a.hash_evento = r.hash_evento
        """)
        cursor.execute("""
            UPDATE analisis.dim_cancion c SET
                nombre = coalesce(nullif(trim(r.master_metadata_track_name), ''), c.nombre),
                artista_principal = coalesce(nullif(trim(r.master_metadata_album_artist_name), ''),
                                             c.artista_principal),
                nombre_album = coalesce(nullif(trim(r.master_metadata_album_album_name), ''),
                                        c.nombre_album)
            FROM (SELECT DISTINCT ON (spotify_track_uri) * FROM iw_lote
                  WHERE hash_evento IN (SELECT hash_evento FROM procesamiento.cambio_raw)
                  ORDER BY spotify_track_uri, ts DESC, hash_evento DESC) r
            WHERE c.uri_original = r.spotify_track_uri AND NOT c.enriquecida_api
        """)
    cursor.execute('DELETE FROM procesamiento.cambio_raw')
    return cantidad


def _crear_fuente(cursor, zona: str, zona_origen: str) -> None:
    """Normaliza la evidencia local sin incorporar metadatos de proveedores."""
    cursor.execute("""
        CREATE TEMP TABLE iw_actual ON COMMIT DROP AS
        WITH fuente AS (
            SELECT DISTINCT ON (r.hash_evento) r.hash_evento, r.id_cancion,
                r.ms_played AS ms, r.ms_tramo, raw.master_metadata_track_name AS nombre,
                raw.master_metadata_album_artist_name AS artista,
                CASE WHEN raw.id_raw IS NOT NULL THEN raw.platform
                     ELSE ctx.platform END AS plataforma,
                CASE WHEN raw.id_raw IS NOT NULL THEN raw.incognito_mode
                     ELSE ctx.incognito END AS incognito,
                CASE WHEN raw.ts ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$'
                     THEN raw.ts::timestamptz
                     WHEN raw.ts IS NOT NULL THEN raw.ts::timestamp AT TIME ZONE %s
                     ELSE r.ts AT TIME ZONE %s END AS instante
            FROM analisis.v_reproduccion_efectiva r
            JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
            LEFT JOIN raw.reproducciones raw ON raw.hash_evento = r.hash_evento
            LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
            WHERE c.uri_original ~ '^spotify:track:[A-Za-z0-9]{22}$'
              AND r.ms_played > 0
            ORDER BY r.hash_evento, r.ts, r.id_reproduccion
        )
        SELECT hash_evento, instante, (instante AT TIME ZONE %s)::date AS fecha,
               id_cancion, ms, ms_tramo, nombre, artista, plataforma, incognito
        FROM fuente
        WHERE NOT (ms_tramo < 30000 AND lower(trim(coalesce(plataforma, ''))) = 'unknown')
    """, (zona_origen, zona_origen, zona))
    cursor.execute('CREATE UNIQUE INDEX ON iw_actual (hash_evento)')
    cursor.execute('CREATE INDEX ON iw_actual (instante, hash_evento)')
    cursor.execute('ANALYZE iw_actual')


def _dias_afectados(cursor) -> list:
    """Incluye días anteriores y el siguiente evento que puede cambiar de sesión."""
    cursor.execute("""
        CREATE TEMP TABLE iw_cambios ON COMMIT DROP AS
        SELECT v.hash_evento AS anterior_hash, a.hash_evento AS nuevo_hash,
               v.instante AS anterior_instante, a.instante AS nuevo_instante,
               v.fecha AS anterior_fecha, a.fecha AS nueva_fecha
        FROM procesamiento.evento v FULL JOIN iw_actual a USING (hash_evento)
        WHERE ROW(v.instante, v.fecha, v.id_cancion, v.ms, v.nombre, v.artista,
                  v.plataforma, v.incognito) IS DISTINCT FROM
              ROW(a.instante, a.fecha, a.id_cancion, a.ms, a.nombre, a.artista,
                  a.plataforma, a.incognito)
    """)
    cursor.execute("""
        WITH posiciones AS (
            SELECT anterior_instante AS instante, anterior_hash AS hash FROM iw_cambios
            WHERE anterior_hash IS NOT NULL
            UNION ALL
            SELECT nuevo_instante, nuevo_hash FROM iw_cambios WHERE nuevo_hash IS NOT NULL
        ), fechas AS (
            SELECT anterior_fecha AS fecha FROM iw_cambios
            UNION SELECT nueva_fecha FROM iw_cambios
            UNION
            SELECT siguiente.fecha FROM posiciones p
            CROSS JOIN LATERAL (
                SELECT a.fecha FROM iw_actual a
                WHERE (a.instante, a.hash_evento) > (p.instante, p.hash)
                ORDER BY a.instante, a.hash_evento LIMIT 1
            ) siguiente
        )
        SELECT fecha FROM fechas WHERE fecha IS NOT NULL ORDER BY fecha
    """)
    return [fila[0] for fila in cursor.fetchall()]


def _actualizar_dias(cursor, dias: list) -> None:
    """Recalcula únicamente días afectados y sus límites de sesión."""
    if not dias:
        return
    cursor.execute('DELETE FROM procesamiento.evento WHERE fecha = ANY(%s::date[])', (dias,))
    cursor.execute('DELETE FROM procesamiento.dia WHERE fecha = ANY(%s::date[])', (dias,))
    cursor.execute("""
        INSERT INTO procesamiento.evento
            (hash_evento, instante, fecha, id_cancion, ms, nombre, artista,
             plataforma, incognito, sesion_inicio)
        SELECT a.hash_evento, a.instante, a.fecha, a.id_cancion, a.ms, a.nombre,
               a.artista, a.plataforma, a.incognito,
               previo.instante IS NULL OR
               EXTRACT(EPOCH FROM (a.instante - previo.instante)) * 1000 - a.ms_tramo > 300000
        FROM iw_actual a
        LEFT JOIN LATERAL (
            SELECT p.instante FROM iw_actual p
            WHERE (p.instante, p.hash_evento) < (a.instante, a.hash_evento)
            ORDER BY p.instante DESC, p.hash_evento DESC LIMIT 1
        ) previo ON TRUE
        WHERE a.fecha = ANY(%s::date[])
    """, (dias,))
    cursor.execute("""
        INSERT INTO procesamiento.dia
            (fecha, reproducciones, tiempo_ms, canciones, artistas, sesiones_iniciadas)
        SELECT fecha, count(*), sum(ms)::bigint, count(DISTINCT id_cancion),
               count(DISTINCT artista), count(*) FILTER (WHERE sesion_inicio)
        FROM procesamiento.evento WHERE fecha = ANY(%s::date[]) GROUP BY fecha
    """, (dias,))


def publicar(conexion, zona: str, zona_origen: str, reconstruir: bool = False) -> dict:
    """Publica transformación, días y versión juntos. La conexión controla el commit."""
    with conexion.cursor() as cursor:
        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        cursor.execute("SELECT set_config('TimeZone', %s, true)", (zona_origen,))
        cursor.execute('SELECT version, zona, zona_origen, ultimo_raw '
                       'FROM procesamiento.publicacion WHERE id')
        anterior = cursor.fetchone()
        if anterior and anterior[1:3] != (zona, zona_origen) and not reconstruir:
            raise ValueError('La zona cambió. Usa --reconstruir para regenerar los derivados.')
        cursor.execute('SELECT coalesce(max(id_raw), 0) FROM raw.reproducciones')
        ultimo_raw = cursor.fetchone()[0]
        cursor.execute('SELECT EXISTS (SELECT 1 FROM procesamiento.cambio_raw)')
        hay_correcciones = cursor.fetchone()[0]
        if (anterior and anterior[3] == ultimo_raw and not hay_correcciones
                and not reconstruir):
            return {'version': anterior[0], 'dias_actualizados': 0, 'transformados': 0}
        if reconstruir:
            cursor.execute('DELETE FROM procesamiento.evento')
            cursor.execute('DELETE FROM procesamiento.dia')
        transformados = _transformar_pendientes(cursor)
        cursor.execute('REFRESH MATERIALIZED VIEW analisis.reparto_tiempo')
        _crear_fuente(cursor, zona, zona_origen)
        dias = _dias_afectados(cursor)
        _actualizar_dias(cursor, dias)
        if dias or transformados or reconstruir or not anterior:
            version = (anterior[0] if anterior else 0) + 1
            cursor.execute("""
                INSERT INTO procesamiento.publicacion (id, version, zona, zona_origen, ultimo_raw)
                VALUES (TRUE, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version,
                    zona = EXCLUDED.zona, zona_origen = EXCLUDED.zona_origen,
                    ultimo_raw = EXCLUDED.ultimo_raw, publicada = now()
            """, (version, zona, zona_origen, ultimo_raw))
        else:
            version = anterior[0]
            cursor.execute('UPDATE procesamiento.publicacion SET ultimo_raw = %s WHERE id',
                           (ultimo_raw,))
    return {'version': version, 'dias_actualizados': len(dias), 'transformados': transformados}


def ejecutar_procesamiento(entrada: Path, zona: str = settings.ZONA_HORARIA,
                           zona_origen: str = settings.ZONA_ORIGEN, estabilidad: int = 10,
                           lote: int = BATCH_DEF, reconstruir: bool = False,
                           mover_procesados: bool = False,
                           carpeta_procesado: Path | None = None) -> dict:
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
        publicados = []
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
                if estado == ('publicado', None):
                    if mover_procesados:
                        publicados.append((ruta, huella))
                    continue
                if estado == ('error', 'archivo_invalido'):
                    continue
                try:
                    eventos = validar_historial(contenido)
                except ValueError:
                    _registrar(conexion, huella, ruta.name, 'error', 'archivo_invalido')
                    resultado['archivos_invalidos'] += 1
                    continue
                _registrar(conexion, huella, ruta.name, 'en_proceso')
                pendientes.append((huella, ruta.name, ruta))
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
                    for huella, _, _ in pendientes:
                        cursor.execute("""
                            UPDATE procesamiento.archivo SET estado = 'publicado', error = NULL,
                                actualizado = now() WHERE sha256 = %s
                        """, (huella,))
                conexion.commit()
            except Exception:
                conexion.rollback()
                for huella, nombre, _ in pendientes:
                    _registrar(conexion, huella, nombre, 'error', 'publicacion_fallida')
                raise
            publicados.extend((ruta, huella) for huella, _, ruta in pendientes)
            if mover_procesados and publicados:
                destino = Path(carpeta_procesado or settings.PROC_DIR)
                try:
                    destino.mkdir(parents=True, exist_ok=True)
                except OSError as error:
                    procesamiento_logger.error(
                        '[ARCHIVOS_NO_MOVIDOS] --> %s', type(error).__name__)
                else:
                    for ruta, huella in publicados:
                        try:
                            contenido = ruta.read_bytes()
                            if sha256(contenido).hexdigest() != huella:
                                raise OSError('El archivo cambió tras su publicación')
                            estado_archivo = ruta.stat()
                            _mover_sin_sobrescribir(
                                ruta, destino, (estado_archivo.st_size, estado_archivo.st_mtime_ns))
                        except OSError as error:
                            procesamiento_logger.error(
                                '[ARCHIVO_NO_MOVIDO] --> %s: %s', ruta.name, type(error).__name__)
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
