"""Publica análisis locales y días afectados en una transacción PostgreSQL"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from config.settings import settings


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
                id_cancion = coalesce((SELECT c.id_cancion FROM analisis.dim_cancion c
                    WHERE c.uri_original = r.spotify_track_uri), a.id_cancion),
                id_contexto = (SELECT d.id_contexto FROM analisis.dim_contexto d
                    WHERE d.shuffle = coalesce(r.shuffle, false)
                      AND d.skipped = coalesce(r.skipped, false)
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
                r.ms_played AS ms, raw.master_metadata_track_name AS nombre,
                raw.master_metadata_album_artist_name AS artista,
                CASE WHEN raw.id_raw IS NOT NULL THEN raw.platform
                     ELSE ctx.platform END AS plataforma,
                CASE WHEN raw.id_raw IS NOT NULL THEN raw.incognito_mode
                     ELSE ctx.incognito END AS incognito,
                CASE WHEN raw.ts ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$'
                     THEN raw.ts::timestamptz
                     WHEN raw.ts IS NOT NULL THEN raw.ts::timestamp AT TIME ZONE %s
                     ELSE r.ts AT TIME ZONE %s END AS instante
            FROM analisis.reproduccion r
            JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
            LEFT JOIN raw.reproducciones raw ON raw.hash_evento = r.hash_evento
            LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
            WHERE c.uri_original ~ '^spotify:track:[A-Za-z0-9]{22}$'
              AND r.ms_played > 0
            ORDER BY r.hash_evento, r.ts, r.id_reproduccion
        )
        SELECT hash_evento, instante, (instante AT TIME ZONE %s)::date AS fecha,
               id_cancion, ms, nombre, artista, plataforma, incognito
        FROM fuente
        WHERE NOT (ms < 30000 AND lower(trim(coalesce(plataforma, ''))) = 'unknown')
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
               EXTRACT(EPOCH FROM (a.instante - previo.instante)) * 1000 - a.ms > 300000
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
