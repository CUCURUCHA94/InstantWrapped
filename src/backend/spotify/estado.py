"""Consulta el progreso local y conserva las pausas de Spotify"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
import re
#--| Mis imports
from src.backend.conexdb import gestionar_conexion

LOCK_ENRIQUECIMIENTO = 187946211
_MOTIVOS = ('cuota', 'espera', 'cuota_sin_espera', 'acceso_denegado')
_ERRORES = {
    'DATOS_INCOMPLETOS': 'datos_incompletos',
    'ValueError': 'datos_incompletos',
    'TypeError': 'datos_incompletos',
    'TimeoutError': 'red',
    'URLError': 'red',
    'ConnectionError': 'red',
}


#----| Clasificación de errores sin mostrar mensajes del proveedor
def _sanear_error(error: str | None) -> str:
    """Clasifica errores conocidos sin devolver texto libre de la caché."""
    if not error:
        return 'sin_detalle'
    if re.fullmatch(r'HTTP [1-5][0-9]{2}', error):
        return error
    return _ERRORES.get(error, 'otro')


#----| Estado técnico de la pausa
def guardar_pausa(motivo: str, segundos: float | None = None) -> None:
    """Guarda la pausa del proveedor sin modificar respuestas ni progreso."""
    if motivo not in _MOTIVOS:
        raise ValueError('Motivo de pausa no válido')
    hasta = (datetime.now(timezone.utc) + timedelta(seconds=max(0, segundos))
             if segundos is not None else None)
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                INSERT INTO cache_spotify.control_reanudacion AS existente
                    (proveedor, motivo, reanudar_desde)
                VALUES ('spotify', %s, %s)
                ON CONFLICT (proveedor) DO UPDATE SET
                    motivo = EXCLUDED.motivo,
                    reanudar_desde = EXCLUDED.reanudar_desde,
                    actualizado = CURRENT_TIMESTAMP
            """, (motivo, hasta))


def _obtener_pausa(cursor) -> dict | None:
    """Lee la pausa independiente y las esperas antiguas aún pendientes."""
    cursor.execute("""
        SELECT motivo, reanudar_desde
        FROM cache_spotify.control_reanudacion
        WHERE proveedor = 'spotify'
    """)
    fila = cursor.fetchone()
    cursor.execute("""
        SELECT MAX(NULLIF(SPLIT_PART(ultimo_error, ':', 2), '')::BIGINT),
               BOOL_OR(ultimo_error = 'CUOTA_EXCEDIDA')
        FROM cache_spotify.peticion
        WHERE estado = 'pendiente'
          AND (ultimo_error ~ '^ESPERA_SPOTIFY:[0-9]{1,12}$'
               OR ultimo_error = 'CUOTA_EXCEDIDA')
    """)
    antigua = cursor.fetchone()
    ahora = datetime.now(timezone.utc)
    if antigua:
        if antigua[0]:
            hasta = datetime.fromtimestamp(antigua[0], timezone.utc)
            if hasta > ahora:
                return {'motivo': 'espera', 'reanudar_desde': hasta}
    if fila and (fila[1] is None or fila[1] > ahora):
        return {'motivo': fila[0], 'reanudar_desde': fila[1]}
    if antigua and antigua[1]:
        return {'motivo': 'cuota_sin_espera', 'reanudar_desde': None}
    return None


def obtener_pausa() -> dict | None:
    """Obtiene la pausa vigente sin consultar servicios externos."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            return _obtener_pausa(cursor)


def reanudar_pausa() -> None:
    """Retira una pausa manual con el enriquecimiento bloqueado.

    Una espera futura indicada por Spotify no se puede acortar.
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_xact_lock(%s)',
                            (LOCK_ENRIQUECIMIENTO,))
            if not cursor.fetchone()[0]:
                raise ValueError('Hay un enriquecimiento activo')
            pausa = _obtener_pausa(cursor)
            if pausa and pausa['reanudar_desde'] is not None:
                raise ValueError('La espera indicada sigue vigente')
            cursor.execute("""
                DELETE FROM cache_spotify.control_reanudacion
                WHERE proveedor = 'spotify'
            """)
            cursor.execute("""
                UPDATE cache_spotify.peticion SET ultimo_error = NULL
                WHERE estado = 'pendiente'
                    AND (ultimo_error = 'CUOTA_EXCEDIDA'
                        OR ultimo_error ~ '^ESPERA_SPOTIFY:[0-9]{1,12}$')
            """)


#----| Diagnóstico local de solicitudes y cobertura
def obtener_diagnostico() -> dict:
    """Resume la cola y los campos locales de pistas del historial."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT tipo, estado, aplicada, COUNT(*)::BIGINT
                FROM cache_spotify.peticion
                GROUP BY tipo, estado, aplicada
                ORDER BY tipo, estado, aplicada
            """)
            peticiones = [
                {'tipo': tipo, 'estado': estado, 'aplicada': aplicada,
                 'cantidad': cantidad}
                for tipo, estado, aplicada, cantidad in cursor.fetchall()
            ]
            cursor.execute("""
                SELECT ultimo_error, COUNT(*)::BIGINT
                FROM cache_spotify.peticion
                WHERE estado = 'error'
                GROUP BY ultimo_error
            """)
            errores = {}
            for error, cantidad in cursor.fetchall():
                clase = _sanear_error(error)
                errores[clase] = errores.get(clase, 0) + cantidad
            cursor.execute("""
                WITH pistas AS (
                    SELECT c.enriquecida_api, c.duracion_ms, c.explicita,
                           c.numero_pista, c.isrc,
                           EXISTS (SELECT 1 FROM analisis.artista_cancion AS ac
                                   WHERE ac.id_cancion = c.id_cancion) AS artistas,
                           EXISTS (SELECT 1 FROM analisis.cancion_album AS ca
                                   WHERE ca.id_cancion = c.id_cancion) AS albumes
                    FROM analisis.dim_cancion AS c
                    WHERE c.uri_original LIKE %s
                      AND EXISTS (SELECT 1 FROM analisis.reproduccion AS r
                                  WHERE r.id_cancion = c.id_cancion)
                )
                SELECT COUNT(*)::BIGINT,
                       COUNT(*) FILTER (WHERE enriquecida_api)::BIGINT,
                       COUNT(*) FILTER (WHERE duracion_ms > 0)::BIGINT,
                       COUNT(explicita)::BIGINT, COUNT(numero_pista)::BIGINT,
                       COUNT(NULLIF(TRIM(isrc), ''))::BIGINT,
                       COUNT(*) FILTER (WHERE artistas)::BIGINT,
                       COUNT(*) FILTER (WHERE albumes)::BIGINT
                FROM pistas
            """, ('spotify:track:%',))
            fila = cursor.fetchone()
            nombres = ('total', 'enriquecida_api', 'duracion_ms', 'explicita',
                       'numero_pista', 'isrc', 'artistas', 'albumes')
            cobertura = dict(zip(nombres, fila or (0,) * len(nombres)))
            pausa = _obtener_pausa(cursor)
    return {'peticiones': peticiones, 'errores': errores,
            'cobertura': cobertura, 'pausa': pausa}
