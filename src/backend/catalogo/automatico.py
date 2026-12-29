"""Enriquece desde el catálogo local y las fuentes abiertas por lotes"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
from collections import Counter
import re
import time
from urllib.parse import urlencode
#--| Terceros
import psycopg2
from psycopg2.extras import Json
#--| Mis imports
from src.backend.catalogo import atributos, entidades
from src.backend.catalogo.etiquetas import ampliar_generos
from src.backend.catalogo.almacen import CatalogoOcupado, _invalidar_pendientes
from src.backend.catalogo.fuentes import validar_id
from src.backend.catalogo.identidades import _normalizar, enriquecer
from src.backend.catalogo.remoto import (
    obtener_ediciones, obtener_entidad, obtener_proyeccion, pedir_json, validar_contacto,
)
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado

_LOCK_TRABAJOS = 187946215
_MAX_INTENTOS = 5
_MAX_RECONEXIONES = 5
_LOTE_VINCULOS = 250
_LIMITE_BUSQUEDA = 25
_MAX_CANDIDATOS = 5
trabajos_logger = logger_personalizado('CATALOGO_TRABAJOS', 'catalogo.log')


class ErrorCatalogoBD(RuntimeError):
    """Error de base de datos con información apta para mostrar en la CLI."""

    def __init__(self, etapa: str, tipo: str, codigo: str | None) -> None:
        self.etapa = etapa
        self.tipo = tipo
        self.codigo = codigo
        super().__init__(f'{etapa}, {tipo}, SQLSTATE {codigo or "sin código"}')


#----| Búsqueda literal y comparación de identidades
def _literal(texto: str) -> str:
    """Escapa los caracteres reservados de Lucene."""
    if not isinstance(texto, str) or not texto.strip() or len(texto) > 1024:
        raise ValueError('Texto de búsqueda inválido')
    return '"' + re.sub(r'([+\-!(){}\[\]^"~*?:\\/|&])', r'\\\1',
                         texto.strip()) + '"'


def _url_busqueda(titulo: str, artista: str) -> str:
    """Construye una búsqueda pública sin identificadores personales."""
    consulta = f'recording:{_literal(titulo)} AND artist:{_literal(artista)}'
    parametros = urlencode({'query': consulta, 'fmt': 'json',
                            'limit': _LIMITE_BUSQUEDA})
    return f'https://musicbrainz.org/ws/2/recording/?{parametros}'


def _titulo(texto: str) -> str:
    """Ignora el crédito invitado, conservando versiones y remixes."""
    return re.sub(r'\s*[\[(](?:feat\.?|ft\.?|featuring)\s+[^()\[\]]+[\])]$',
                  '', _normalizar(texto)).strip()


def _elegir(datos: dict, titulo: str, artista: str, album: str,
            por_isrc: bool = False) -> dict:
    """Selecciona solo una coincidencia exacta y conserva la ambigüedad."""
    filas = datos.get('recordings')
    total = datos.get('count')
    if (not isinstance(filas, list) or type(total) is not int
            or total < len(filas)):
        raise ValueError('Búsqueda de MusicBrainz incompleta')
    candidatos = {}
    for fila in filas:
        if not por_isrc and _titulo(fila.get('title')) != _titulo(titulo):
            continue
        creditos = fila.get('artist-credit') or []
        nombres = {_normalizar(nombre) for c in creditos if isinstance(c, dict)
                   for nombre in (c.get('name'),
                                  (c.get('artist') or {}).get('name'))
                   if nombre}
        if _normalizar(artista) not in nombres:
            continue
        mbid = validar_id('musicbrainz', fila.get('id'))
        ediciones = {_normalizar(e.get('title')) for e in fila.get('releases', [])
                     if isinstance(e, dict)}
        candidatos[mbid] = bool(album and _normalizar(album) in ediciones)
    ids = sorted(candidatos)
    if total > _LIMITE_BUSQUEDA or len(filas) < total:
        return {'estado': 'ambiguo', 'candidatos': ids[:_MAX_CANDIDATOS]}
    if len(ids) > 1:
        compatibles = [i for i in ids if candidatos[i]]
        if len(compatibles) == 1:
            ids = compatibles
    estado = 'ok' if len(ids) == 1 else 'ambiguo' if ids else 'sin_datos'
    return {'estado': estado, 'candidatos': ids[:_MAX_CANDIDATOS]}


def _elegir_qid(datos: dict) -> dict:
    """Acepta un QID único y conserva las discrepancias."""
    try:
        filas = datos['results']['bindings']
        ids = set()
        for fila in filas:
            uri = fila['item']['value']
            prefijo = 'http://www.wikidata.org/entity/'
            if not uri.startswith(prefijo):
                raise ValueError('Entidad de Wikidata inválida')
            ids.add(validar_id('wikidata', uri[len(prefijo):]))
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError('Respuesta de Wikidata incompleta') from error
    if len(ids) == 1:
        return {'estado': 'ok', 'qid': ids.pop()}
    return {'estado': 'ambiguo' if ids else 'sin_datos'}


#----| Trabajo persistente sin respuestas privadas del proveedor
def _encolar(cursor, tipo: str, clave: str, parametros: dict,
             prioridad: int = 0) -> None:
    """Reutiliza el resultado de una petición con la misma identidad."""
    cursor.execute("""
        INSERT INTO catalogo.trabajo AS t
            (tipo, clave, firma, parametros, prioridad)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (tipo, clave) DO UPDATE SET
            prioridad = GREATEST(t.prioridad, EXCLUDED.prioridad)
    """, (tipo, clave, clave, Json(parametros), prioridad))


def _sincronizar(cursor, id_artista: int | None = None) -> None:
    """Ordena por actividad sin excluir entidades por tener pocas escuchas."""
    cursor.execute("""
        WITH prioridad AS (
            SELECT r.id_cancion, COUNT(*)::BIGINT AS veces
            FROM analisis.reproduccion r GROUP BY r.id_cancion
        ), nuevos AS (
            SELECT c.id_cancion::TEXT AS clave,
                   md5(concat_ws('|', c.nombre, c.artista_principal,
                                 COALESCE(c.nombre_album, ''), NULLIF(UPPER(TRIM(c.isrc)), ''))) AS firma,
                   p.veces
            FROM catalogo.vinculo v
            JOIN analisis.dim_cancion c USING (id_cancion)
            JOIN prioridad p USING (id_cancion)
            WHERE v.vigente AND v.estado IN ('sin_datos', 'candidato')
              AND NULLIF(TRIM(c.artista_principal), '') IS NOT NULL
              AND NULLIF(TRIM(c.nombre), '') IS NOT NULL
              AND (%s::BIGINT IS NULL OR EXISTS (
                  SELECT 1 FROM analisis.artista_cancion ac
                  WHERE ac.id_cancion = c.id_cancion AND ac.id_artista = %s
              ))
        )
        INSERT INTO catalogo.trabajo AS t (tipo, clave, firma, prioridad)
        SELECT 'buscar', n.clave, n.firma, n.veces FROM nuevos n
        ON CONFLICT (tipo, clave) DO UPDATE SET
            prioridad = GREATEST(t.prioridad, EXCLUDED.prioridad),
            estado = CASE WHEN t.firma <> EXCLUDED.firma THEN 'pendiente'
                          ELSE t.estado END,
            intentos = CASE WHEN t.firma <> EXCLUDED.firma THEN 0
                            ELSE t.intentos END,
            proximo = CASE WHEN t.firma <> EXCLUDED.firma THEN CURRENT_TIMESTAMP
                           ELSE t.proximo END,
            parametros = CASE WHEN t.firma <> EXCLUDED.firma THEN '{}'::JSONB
                              ELSE t.parametros END,
            detalle = CASE WHEN t.firma <> EXCLUDED.firma THEN NULL ELSE t.detalle END,
            firma = EXCLUDED.firma
    """, (id_artista, id_artista))
    # Los negativos caducan. No se repiten ni errores ni ambiguos sin intervención.
    cursor.execute("""
        UPDATE catalogo.trabajo SET estado = 'pendiente', intentos = 0,
            proximo = CURRENT_TIMESTAMP, actualizado = CURRENT_TIMESTAMP,
            detalle = NULL, parametros = parametros - 'por_titulo'
        WHERE estado = 'sin_datos' AND tipo IN ('buscar','wikidata')
          AND actualizado < CURRENT_TIMESTAMP - INTERVAL '90 days'
    """)
    # Solo se reactivan trabajos con referencias vigentes. Se conserva el progreso.
    cursor.execute("""
        UPDATE catalogo.trabajo SET parametros = parametros ||
            '{"habilitado": false}'::JSONB
        WHERE tipo IN ('entidad_musicbrainz', 'wikidata',
                       'entidad_wikidata', 'ediciones')
          AND estado IN ('pendiente', 'espera')
          AND parametros->>'habilitado' IS DISTINCT FROM 'false'
    """)
    cursor.execute("""
        WITH prioridad AS (
            SELECT id_cancion, COUNT(*)::BIGINT AS veces
            FROM analisis.reproduccion GROUP BY id_cancion
        ), referencias AS (
            SELECT e.tipo, e.mbid, SUM(pr.veces)::BIGINT AS prioridad,
                   BOOL_OR(%s::BIGINT IS NULL OR EXISTS (
                       SELECT 1 FROM analisis.artista_cancion ac
                       WHERE ac.id_cancion = v.id_cancion AND ac.id_artista = %s
                   )) AS en_alcance
            FROM catalogo.vinculo v
            JOIN prioridad pr USING (id_cancion)
            JOIN catalogo.registro r ON r.mbid = COALESCE(
                v.grabacion, CASE WHEN cardinality(v.candidatos) = 1
                                  THEN v.candidatos[1] END)
            JOIN catalogo.paquete p ON p.id_paquete = r.id_paquete
            CROSS JOIN LATERAL (
                SELECT 'grabacion' AS tipo, r.mbid::TEXT AS mbid
                UNION
                SELECT 'artista', a->>'mbid' FROM jsonb_array_elements(
                    COALESCE(r.datos->'creditos', '[]'::JSONB)) a
                UNION
                SELECT 'obra', a->>'mbid' FROM jsonb_array_elements(
                    COALESCE(r.datos->'obras', '[]'::JSONB)) a
                UNION
                SELECT 'edicion', a->>'mbid' FROM jsonb_array_elements(
                    COALESCE(r.datos->'ediciones', '[]'::JSONB)) a
                UNION
                SELECT 'edicion', e.edicion::TEXT FROM catalogo.edicion_grabacion e
                WHERE e.grabacion = r.mbid AND e.vigente
            ) e
            WHERE v.vigente AND v.estado IN ('probable', 'manual', 'candidato')
              AND p.activo AND p.fuente = 'musicbrainz'
            GROUP BY e.tipo, e.mbid
        ), trabajos AS (
            SELECT 'entidad_musicbrainz' AS tipo_trabajo, r.*, 'musicbrainz' AS fuente
            FROM referencias r
            WHERE r.tipo IN ('artista', 'edicion', 'obra')
            UNION ALL
            SELECT 'wikidata', r.*, 'wikidata' FROM referencias r
            UNION ALL
            SELECT 'ediciones', r.*, NULL FROM referencias r
            WHERE r.tipo = 'grabacion'
        )
        INSERT INTO catalogo.trabajo AS t
            (tipo, clave, firma, parametros, prioridad)
        SELECT t1.tipo_trabajo, t1.mbid, t1.mbid,
               jsonb_build_object('tipo_entidad', t1.tipo, 'habilitado', true),
               t1.prioridad
        FROM trabajos t1
        WHERE (t1.en_alcance OR EXISTS (
            SELECT 1 FROM catalogo.trabajo previo
            WHERE previo.tipo = t1.tipo_trabajo AND previo.clave = t1.mbid
        )) AND (t1.fuente IS NULL OR NOT EXISTS (
            SELECT 1 FROM catalogo.entidad e
            WHERE e.fuente = t1.fuente AND e.tipo = t1.tipo
              AND e.mbid = t1.mbid::UUID AND e.vigente
        ))
        ON CONFLICT (tipo, clave) DO UPDATE SET
            prioridad = GREATEST(t.prioridad, EXCLUDED.prioridad),
            parametros = t.parametros || '{"habilitado": true}'::JSONB
    """, (id_artista, id_artista))
    cursor.execute("""
        UPDATE catalogo.trabajo t SET parametros = t.parametros ||
            '{"habilitado": true}'::JSONB
        FROM catalogo.trabajo w
        WHERE t.tipo = 'entidad_wikidata' AND w.tipo = 'wikidata'
          AND t.clave = w.clave
          AND t.parametros->>'tipo_entidad' = w.parametros->>'tipo_entidad'
          AND w.parametros->>'habilitado' = 'true'
          AND t.estado IN ('pendiente', 'espera')
    """)
    atributos.sincronizar(cursor, id_artista)


def _siguiente(cursor, id_artista: int | None = None,
               futuro: bool = False) -> tuple | None:
    """Obtiene el siguiente trabajo vencido sin alterar su estado."""
    cursor.execute("""
        SELECT t.tipo, t.clave, t.parametros, t.intentos, t.prioridad,
               GREATEST(t.proximo, COALESCE(p.reanudar_desde, t.proximo))
        FROM catalogo.trabajo t
        LEFT JOIN catalogo.pausa p ON p.fuente = CASE
            WHEN t.tipo = 'buscar' AND split_part(t.clave, ':', 1) IN ('spotify','wikigenero') THEN 'wikidata'
            WHEN t.tipo IN ('buscar', 'grabacion', 'ediciones',
                            'entidad_musicbrainz')
                THEN 'musicbrainz'
            ELSE 'wikidata' END
        WHERE t.estado IN ('pendiente', 'espera')
          AND (t.tipo IN ('buscar', 'grabacion') OR
               t.parametros->>'habilitado' = 'true')
          AND (%s OR GREATEST(t.proximo, COALESCE(p.reanudar_desde, t.proximo))
                      <= clock_timestamp())
          AND (%s::BIGINT IS NULL OR EXISTS (
              SELECT 1 FROM analisis.artista_cancion ac
              JOIN catalogo.vinculo v USING (id_cancion)
              LEFT JOIN catalogo.trabajo b ON b.tipo = 'buscar'
                  AND b.clave = ac.id_cancion::TEXT
              WHERE ac.id_artista = %s AND (
                  (t.tipo = 'buscar' AND (t.clave = ac.id_cancion::TEXT
                      OR t.clave = 'recording:' || v.grabacion::text
                      OR t.clave = 'release:' || v.edicion::text
                      OR EXISTS (
                          SELECT 1 FROM analisis.dim_artista a
                          LEFT JOIN catalogo.trabajo s ON s.tipo='buscar'
                            AND s.clave='spotify:' || split_part(a.spotify_uri, ':', 3)
                          LEFT JOIN catalogo.trabajo n ON n.tipo='buscar'
                            AND n.clave='nombre:' || a.id_artista::text || ':' || md5(a.nombre)
                          WHERE a.id_artista=ac.id_artista AND (t.clave=s.clave OR t.clave=n.clave
                             OR t.clave='artist:' || (n.parametros->>'mbid')
                             OR t.clave='wikigenero:' || (n.parametros->>'mbid')
                             OR t.clave='artist:' || (s.parametros->>'mbid')))
                      OR EXISTS (SELECT 1 FROM catalogo.registro r
                          CROSS JOIN LATERAL jsonb_array_elements(r.datos->'creditos') x
                          WHERE r.mbid=v.grabacion AND t.clave='artist:' || (x->>'mbid'))))
                  OR (t.tipo = 'grabacion' AND (
                      t.clave = ANY(v.candidatos::TEXT[])
                      OR b.parametros->'candidatos' ? t.clave))
                  OR (t.tipo = 'ediciones' AND
                      t.clave = COALESCE(v.grabacion, v.candidatos[1])::TEXT)
                  OR (t.tipo IN ('entidad_musicbrainz', 'wikidata',
                                 'entidad_wikidata') AND EXISTS (
                      SELECT 1 FROM catalogo.registro r
                      JOIN catalogo.paquete p USING (id_paquete)
                      WHERE p.activo AND p.fuente = 'musicbrainz'
                        AND r.mbid = COALESCE(v.grabacion, v.candidatos[1])
                        AND (r.mbid::TEXT = t.clave OR EXISTS (
                            SELECT 1 FROM jsonb_array_elements(
                                COALESCE(r.datos->'creditos', '[]'::JSONB) ||
                                COALESCE(r.datos->'obras', '[]'::JSONB) ||
                                COALESCE(r.datos->'ediciones', '[]'::JSONB)
                            ) a WHERE a->>'mbid' = t.clave
                        ) OR EXISTS (
                            SELECT 1 FROM catalogo.edicion_grabacion e
                            WHERE e.grabacion = r.mbid AND e.vigente
                              AND e.edicion::TEXT = t.clave
                        ))
                  ))
              )
          ))
        ORDER BY CASE WHEN %s THEN
                     GREATEST(t.proximo, COALESCE(p.reanudar_desde, t.proximo))
                 END ASC NULLS LAST,
                 t.prioridad DESC, (left(t.clave,7)='nombre:'), t.proximo, t.tipo, t.clave
        LIMIT 1
    """, (futuro, id_artista, id_artista, futuro))
    return cursor.fetchone()


def _datos_busqueda(cursor, clave: str) -> tuple | None:
    """Lee únicamente título, artista y álbum para la búsqueda local."""
    cursor.execute("""
        SELECT c.nombre, c.artista_principal, c.nombre_album, UPPER(TRIM(c.isrc))
        FROM analisis.dim_cancion c
        JOIN catalogo.vinculo v USING (id_cancion)
        WHERE c.id_cancion = %s::BIGINT AND v.vigente
          AND v.estado IN ('sin_datos', 'candidato')
    """, (clave, ))
    return cursor.fetchone()


def _ejecutar(cursor, trabajo: tuple, contacto: str) -> dict:
    """Ejecuta como máximo una petición HTTP por trabajo."""
    tipo, clave, parametros = trabajo[:3]
    if tipo == 'buscar':
        if clave.startswith('nombre:'):
            return atributos.por_nombre(cursor, clave, contacto, _literal)
        if ':' in clave:
            return atributos.consultar(clave, contacto)
        datos = _datos_busqueda(cursor, clave)
        if not datos:
            return {'estado': 'sin_datos'}
        titulo, artista, album, codigo = datos
        por_isrc = bool(not parametros.get('por_titulo') and
                        re.fullmatch(r'[A-Z]{2}[A-Z0-9]{3}[0-9]{7}', codigo or ''))
        url = _url_busqueda(_titulo(titulo), artista)
        if por_isrc:
            url = 'https://musicbrainz.org/ws/2/recording/?' + urlencode({
                'query': 'isrc:' + codigo, 'fmt': 'json', 'limit': _LIMITE_BUSQUEDA})
        respuesta = pedir_json('musicbrainz', url, contacto)
        if respuesta['estado'] != 'ok':
            return respuesta
        resultado = _elegir(respuesta['datos'], titulo, artista, album, por_isrc)
        if por_isrc and resultado['estado'] == 'sin_datos':
            return {'estado': 'por_titulo'}
        return resultado
    if tipo == 'grabacion':
        return obtener_entidad('musicbrainz', clave, contacto,
                               diferir_invalidacion=True)
    if tipo == 'ediciones':
        return obtener_ediciones(cursor, clave, parametros.get('offset', 0), contacto)
    if tipo == 'entidad_musicbrainz':
        return obtener_proyeccion(cursor, 'musicbrainz',
                                  parametros['tipo_entidad'], clave, contacto)
    if tipo == 'wikidata':
        tipo_entidad = parametros['tipo_entidad']
        if entidades.disponible(cursor, 'wikidata', tipo_entidad, clave):
            return {'estado': 'local'}
        if tipo_entidad == 'artista':
            qids = entidades.qids_artista_local(cursor, clave)
            if len(qids) == 1:
                return {'estado': 'ok', 'qid': qids[0]}
            if len(qids) > 1:
                return {'estado': 'ambiguo'}
        respuesta = pedir_json('wikidata',
                               entidades.url_wikidata(tipo_entidad, clave),
                               contacto)
        if respuesta['estado'] != 'ok':
            return respuesta
        return _elegir_qid(respuesta['datos'])
    if tipo == 'entidad_wikidata':
        return obtener_proyeccion(cursor, 'wikidata', parametros['tipo_entidad'],
                                  clave, contacto, parametros['qid'])
    raise ValueError('Tipo de trabajo desconocido')


def _terminar(cursor, trabajo: tuple, resultado: dict) -> str:
    """Guarda el resultado y programa dependencias o un reintento."""
    tipo, clave, _, intentos, prioridad = trabajo[:5]
    estado = resultado['estado']
    if tipo == 'ediciones' and estado in ('continuar', 'ok'):
        parametros = {'offset': resultado.get('offset', 0)}
        cursor.execute("""
            UPDATE catalogo.trabajo SET estado = %s, parametros = parametros || %s::JSONB,
                proximo = CURRENT_TIMESTAMP, detalle = NULL,
                actualizado = CURRENT_TIMESTAMP
            WHERE tipo = %s AND clave = %s
        """, ('pendiente' if estado == 'continuar' else 'ok',
              Json(parametros), tipo, clave))
        return estado
    proximo = datetime.now(timezone.utc)
    detalle = resultado.get('detalle')
    parametros = dict(trabajo[2])
    if estado == 'por_titulo':
        estado = 'pendiente'
        parametros['por_titulo'] = True
    elif estado in ('pausa', 'ocupado'):
        estado = 'espera'
        proximo = resultado.get('reanudar_desde') or (
            proximo + timedelta(seconds=2))
    elif estado == 'error' and resultado.get('reintentar', False):
        intentos += 1
        if intentos < _MAX_INTENTOS:
            estado = 'espera'
            proximo += timedelta(seconds=min(3600, 30 * 2 ** (intentos - 1)))
        detalle = detalle or 'error_temporal'
    else:
        intentos += 1
        if estado == 'local':
            estado = 'ok'
        if estado == 'no_existe':
            estado = 'sin_datos'
        if estado == 'error' and not detalle:
            codigo = resultado.get('codigo')
            detalle = (f'http_{codigo}' if type(codigo) is int
                       and 100 <= codigo <= 599 else 'error_proveedor')
        if tipo == 'buscar' and ':' in clave and estado == 'ok':
            parametros = resultado.get('atributos', {})
            if clave.startswith('nombre:') and parametros.get('por_nombre'):
                _encolar(cursor, 'buscar', 'wikigenero:' + parametros['mbid'], {}, prioridad + 1)
            if clave.startswith(('spotify:', 'nombre:')) and parametros.get('mbid'):
                _encolar(cursor, 'buscar', 'artist:' + parametros['mbid'], {}, prioridad + 1)
        elif tipo == 'buscar' and estado == 'ok':
            mbid = resultado['candidatos'][0]
            _encolar(cursor, 'grabacion', mbid, {}, prioridad + 1)
        if tipo == 'wikidata' and estado == 'ok' and 'qid' in resultado:
            _encolar(cursor, 'entidad_wikidata', clave,
                     {'qid': resultado['qid'],
                      'tipo_entidad': trabajo[2]['tipo_entidad'],
                      'habilitado': True}, prioridad + 1)
        if tipo == 'buscar' and ':' not in clave and estado in ('ok', 'ambiguo', 'sin_datos'):
            parametros = {'candidatos': resultado.get('candidatos', [])}
    cursor.execute("""
        UPDATE catalogo.trabajo SET estado = %s, intentos = %s,
            proximo = %s, detalle = %s, parametros = CASE
                WHEN tipo = 'buscar' THEN %s::JSONB ELSE parametros END,
            actualizado = CURRENT_TIMESTAMP
        WHERE tipo = %s AND clave = %s
    """, (estado, intentos, proximo, detalle, Json(parametros), tipo, clave))
    return estado


def _resumen(cursor) -> list:
    """Resume el trabajo pendiente y resuelto por etapa."""
    cursor.execute("""
        SELECT CASE WHEN t.tipo='buscar' AND strpos(t.clave, ':') > 0
                    THEN 'buscar_' || split_part(t.clave, ':', 1) ELSE t.tipo END,
               t.estado, COUNT(*)::BIGINT FROM catalogo.trabajo t
        GROUP BY 1, 2 ORDER BY 1, 2
    """)
    return [{'tipo': tipo, 'estado': estado, 'cantidad': cantidad}
            for tipo, estado, cantidad in cursor.fetchall()]


def estado_trabajos() -> list:
    """Consulta la cola sin acceder a proveedores."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            return _resumen(cursor)


def _diagnosticar() -> dict:
    """Resume estados y pausas sin mostrar títulos ni datos de escucha."""
    with gestionar_conexion() as conexion:
        conexion.set_session(readonly=True)
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT tipo, estado, CASE
                    WHEN detalle IN ('error_temporal', 'error_proveedor',
                                     'respuesta_invalida') THEN detalle
                    WHEN detalle ~ '^http_[1-5][0-9][0-9]$' THEN detalle
                    WHEN detalle IS NOT NULL THEN 'otro'
                END AS detalle, COUNT(*)::BIGINT, MIN(proximo) FILTER (
                    WHERE estado = 'espera')
                FROM catalogo.trabajo
                GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
            """)
            trabajos = [
                dict(zip(('tipo', 'estado', 'detalle', 'cantidad', 'proximo'), fila))
                for fila in cursor.fetchall()]
            cursor.execute("""
                SELECT fuente, reanudar_desde FROM catalogo.pausa
                WHERE reanudar_desde > CURRENT_TIMESTAMP ORDER BY fuente
            """)
            pausas = dict(cursor.fetchall())
            cursor.execute("""
                SELECT COUNT(*)::BIGINT FROM catalogo.vinculo WHERE NOT vigente
            """)
            revisiones = cursor.fetchone()[0]
            cursor.execute("""
                SELECT COUNT(*)::BIGINT FROM catalogo.trabajo
                WHERE tipo IN ('grabacion', 'ediciones')
                  AND parametros->>'vinculos_pendientes' = 'true'
            """)
            lotes = cursor.fetchone()[0]
            cursor.execute("""
                SELECT COUNT(*)::BIGINT FROM catalogo.trabajo
                WHERE estado IN ('pendiente', 'espera')
                  AND tipo IN ('entidad_musicbrainz', 'wikidata',
                               'entidad_wikidata', 'ediciones')
                  AND parametros->>'habilitado' IS DISTINCT FROM 'true'
            """)
            aplazados = cursor.fetchone()[0]
            futuro = _siguiente(cursor, futuro=True)
            siguiente = futuro[5] if futuro else None
            cursor.execute('SELECT MAX(actualizado) FROM catalogo.trabajo')
            ultimo = cursor.fetchone()[0]
            cursor.execute("""
                SELECT CASE WHEN tipo='buscar' AND strpos(clave, ':') > 0
                            THEN split_part(clave, ':', 1) ELSE tipo END,
                       estado, COUNT(*), SUM(prioridad)
                FROM catalogo.trabajo
                WHERE estado IN ('error','ambiguo','sin_datos')
                GROUP BY 1, 2 ORDER BY 4 DESC, 1, 2
            """)
            revision = [dict(tipo=t, estado=s, cantidad=n, prioridad_acumulada=int(p or 0))
                        for t, s, n, p in cursor.fetchall()]
    return {'trabajos': trabajos, 'pausas': pausas,
            'vinculos_por_revisar': revisiones, 'cambios_por_aplicar': lotes,
            'trabajos_aplazados': aplazados,
            'resumen': _resumen_operativo(trabajos, aplazados, siguiente, ultimo),
            'revision_por_tipo': revision}


def _resumen_operativo(trabajos, aplazados, siguiente, ultimo):
    """Distingue la cola ejecutable de resultados que requieren revisión."""
    totales = Counter()
    for fila in trabajos:
        totales[fila['estado']] += fila['cantidad']
    activos = totales['pendiente'] + totales['espera'] - aplazados
    ahora = datetime.now(timezone.utc)
    if not activos:
        estado = 'sin_trabajo_activo'
    elif siguiente and siguiente > ahora:
        estado = 'en_espera'
    elif siguiente and ultimo and max(siguiente, ultimo) < ahora - timedelta(minutes=30):
        estado = 'posible_estancamiento'
    else:
        estado = 'con_trabajo'
    return {'estado': estado, 'activos': activos, 'proxima_ejecucion': siguiente,
            'ultima_actividad': ultimo, 'errores': totales['error'],
            'ambiguos': totales['ambiguo'], 'sin_datos': totales['sin_datos']}


def diagnosticar() -> dict:
    """Consulta el diagnóstico con reintentos de conexión."""
    return _con_reconexion(_diagnosticar, 'diagnóstico')


def reintentar(estado: str = 'error', tipo: str | None = None,
               clave: str | None = None) -> dict:
    """Reabre trabajos terminados sin modificar evidencias ni pausas."""
    if estado not in ('error', 'sin_datos', 'ambiguo', 'ok'):
        raise ValueError('Estado inválido')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                UPDATE catalogo.trabajo SET estado = 'pendiente', intentos = 0,
                    parametros = parametros - 'por_titulo',
                    proximo = CURRENT_TIMESTAMP, detalle = NULL,
                    actualizado = CURRENT_TIMESTAMP
                WHERE estado = %s AND (%s::TEXT IS NULL OR tipo = %s)
                  AND (%s::TEXT IS NULL OR clave = %s)
            """, (estado, tipo, tipo, clave, clave))
            return {'reabiertos': cursor.rowcount}


def _resolver_lotes(limite: int, id_artista: int | None) -> dict:
    """Confirma cada lote antes de continuar con el siguiente."""
    estados = Counter()
    cantidad = revision = 0
    while True:
        lote = enriquecer(limite, id_artista)
        cantidad += lote['procesadas']
        estados.update(lote['estados'])
        revision = lote['revision']
        if lote['procesadas'] < limite:
            break
    return {'procesadas': cantidad, 'estados': dict(estados),
            'revision': revision}


def _sumar_local(acumulado: dict, lote: dict) -> None:
    """Acumula las resoluciones realizadas después de descargar datos."""
    acumulado['procesadas'] += lote['procesadas']
    estados = Counter(acumulado['estados'])
    estados.update(lote['estados'])
    acumulado.update(estados=dict(estados), revision=lote['revision'])


def _con_reconexion(operacion, etapa: str, progreso=None, supervisar=False):
    """Reintenta fallos transitorios con conexiones nuevas y mensajes seguros."""
    intento = 0
    while True:
        intento += 1
        try:
            return operacion()
        except (psycopg2.Error, CatalogoOcupado) as error:
            codigo = getattr(error, 'pgcode', None)
            if not isinstance(codigo, str) or not re.fullmatch(r'[A-Z0-9]{5}', codigo):
                codigo = None
            transitorio = (
                isinstance(error, CatalogoOcupado)
                or (codigo is None and isinstance(
                    error, (psycopg2.OperationalError, psycopg2.InterfaceError)))
                or (codigo is not None and
                    (codigo[:2] in ('08', '40', '53') or
                     codigo in ('55P03', '57P01', '57P02', '57P03'))))
            if not transitorio or (intento >= _MAX_RECONEXIONES and not supervisar):
                raise ErrorCatalogoBD(etapa, type(error).__name__, codigo) from error
            demora = min(300, 2 ** min(intento, 9))
            trabajos_logger.warning(
                '[RECONEXION] --> etapa=%s tipo=%s codigo=%s intento=%s',
                etapa, type(error).__name__, codigo or 'sin_codigo', intento)
            if progreso:
                motivo = ('Catálogo ocupado' if isinstance(error, CatalogoOcupado)
                          else 'Error temporal de PostgreSQL')
                progreso(f'{motivo} en {etapa}. Reintentando en {demora} segundos.')
            time.sleep(demora)


def _bloquear_trabajos(conexion) -> bool:
    """Serializa un paso y libera el bloqueo al cerrar la conexión."""
    with conexion.cursor() as cursor:
        cursor.execute('SELECT pg_try_advisory_lock(%s)', (_LOCK_TRABAJOS, ))
        adquirido = cursor.fetchone()[0]
    conexion.commit()
    return adquirido


def _preparar(limite: int, id_artista: int | None) -> dict | None:
    """Confirma invalidaciones pendientes y prepara la cola."""
    with gestionar_conexion() as conexion:
        if not _bloquear_trabajos(conexion):
            return None
        with conexion.cursor() as cursor:
            _invalidar_pendientes(cursor)
        conexion.commit()
        local = _resolver_lotes(limite, id_artista)
        with conexion.cursor() as cursor:
            _sincronizar(cursor, id_artista)
        conexion.commit()
        return local


def _procesar_paso(id_artista: int | None, contacto: str) -> dict:
    """Procesa un trabajo y cierra su conexión antes de la siguiente espera."""
    with gestionar_conexion() as conexion:
        if not _bloquear_trabajos(conexion):
            return {'estado': 'ocupado'}
        with conexion.cursor() as cursor:
            trabajo = _siguiente(cursor, id_artista)
        conexion.commit()
        if not trabajo:
            with conexion.cursor() as cursor:
                futuro = _siguiente(cursor, id_artista, True)
            return {'estado': 'sin_trabajo',
                    'proximo': futuro[5] if futuro else None}
        with conexion.cursor() as cursor:
            try:
                resultado = _ejecutar(cursor, trabajo, contacto)
            except CatalogoOcupado:
                raise
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                resultado = {'estado': 'error', 'detalle': 'respuesta_invalida'}
            estado = _terminar(cursor, trabajo, resultado)
        conexion.commit()
        return {'estado': 'procesado', 'tipo': trabajo[0], 'resultado': estado}


#----| Lotes locales y consultas externas interrumpibles
def enriquecer_automatico(limite: int = 100, max_peticiones: int | None = None,
                          contacto: str | None = None,
                          solo_local: bool = False,
                          id_artista: int | None = None,
                          supervisar: bool = False, progreso=None) -> dict:
    """Resuelve localmente y procesa la cola hasta el límite indicado.

    Args:
        limite: Tamaño de los lotes de resolución local.
        max_peticiones: Máximo de trabajos externos por ejecución.
        contacto: URL pública de contacto para habilitar las consultas.
        solo_local: Impide cualquier consulta externa.
        id_artista: Restringe el trabajo a las canciones del artista local.
        supervisar: Respeta pausas largas y reintenta desconexiones transitorias.
        progreso: Función opcional para comunicar el avance.
    """
    if (limite < 1 or (max_peticiones is not None and max_peticiones < 1)
            or (id_artista is not None and id_artista < 1)):
        raise ValueError('Los límites deben ser positivos')
    if contacto and not solo_local:
        validar_contacto(contacto)
    if progreso:
        progreso('Resolviendo las coincidencias locales.')
        if not contacto and not solo_local:
            progreso('Para consultar la red, configura CATALOGO_CONTACTO '
                     'con una URL HTTPS pública.')

    def reconectar(operacion, etapa):
        return _con_reconexion(operacion, etapa, progreso, supervisar)

    local = reconectar(lambda: _preparar(limite, id_artista),
                       'preparación')
    if local is None:
        return {'estado': 'ocupado'}
    hechas = cambios = 0
    estado_final = 'local' if solo_local or not contacto else 'procesado'
    ultimo_aviso = time.monotonic()

    def actualizar_vinculos():
        """Refresca el lote local y conserva el progreso acumulado.

        Args:
            Esta función no recibe argumentos.

        Returns:
            True si el lote se actualizó; False si la base está ocupada.
        """
        lote = reconectar(lambda: _preparar(limite, id_artista),
                          'actualización de vínculos')
        if lote is None:
            return False
        _sumar_local(local, lote)
        return True

    consultados = set()
    if contacto and not solo_local:
        siguiente_revision = 0
        while max_peticiones is None or hechas < max_peticiones:
            if supervisar and id_artista is None and hechas >= siguiente_revision:
                siguiente_revision = hechas + 250
                try:
                    if reconectar(lambda: ampliar_generos(contacto, consultados),
                                  'nombres de géneros'):
                        hechas += 1
                        continue
                except (OSError, ValueError, AttributeError, TypeError):
                    if progreso:
                        progreso('No se pudieron actualizar los nombres de géneros.')

            if cambios >= _LOTE_VINCULOS:
                if not actualizar_vinculos():
                    estado_final = 'ocupado'
                    break
                cambios = 0
            paso = reconectar(lambda: _procesar_paso(id_artista, contacto),
                               'trabajo de catálogo')
            if paso['estado'] == 'ocupado':
                estado_final = 'ocupado'
                break
            if paso['estado'] == 'sin_trabajo':
                if cambios:
                    if not actualizar_vinculos():
                        estado_final = 'ocupado'
                        break
                    cambios = 0
                    continue
                futuro = paso['proximo']
                if not futuro:
                    break
                segundos = max(0, (futuro - datetime.now(timezone.utc)).total_seconds())
                if not supervisar and segundos > 2:
                    break
                ahora = time.monotonic()
                if progreso and segundos > 2 and ahora - ultimo_aviso >= 30:
                    progreso(f'Esperando al proveedor. Quedan {segundos:.0f} segundos.')
                    ultimo_aviso = ahora
                time.sleep(min(60 if supervisar else 2, max(0.1, segundos)))
                continue
            hechas += 1
            if paso['tipo'] in ('grabacion', 'ediciones') and paso['resultado'] == 'ok':
                cambios += 1
            ahora = time.monotonic()
            if progreso and ahora - ultimo_aviso >= 10:
                progreso(f'Trabajos procesados {hechas}. Última etapa {paso["tipo"]}.')
                ultimo_aviso = ahora
        if cambios and estado_final != 'ocupado' and not actualizar_vinculos():
            estado_final = 'ocupado'
    resumen = reconectar(estado_trabajos, 'resumen')
    return {'estado': estado_final, 'local': local, 'trabajos_procesados': hechas,
            'requiere_contacto': not contacto and not solo_local, 'cola': resumen}
