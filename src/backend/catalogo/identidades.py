"""Vincula pistas privadas con entidades abiertas sin alterar sus dimensiones"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from collections import Counter
from typing import Optional
#--| Terceros
from psycopg2.extras import execute_values
#--| Mis imports
from src.backend.catalogo.almacen import _bloquear, _obtener_ficha
from src.backend.catalogo.fuentes import validar_id
from src.backend.conexdb import gestionar_conexion

#----| Evidencias de la pista y del artista acreditado
def _normalizar(texto: Optional[str]) -> str:
    """Conserva acentos y sufijos que distinguen versiones."""
    return (texto or '').strip().casefold()


def _resolver(artista: str, album: str, fichas: list[dict],
              manual: Optional[str] = None) -> dict:
    """Evalúa grabaciones con título coincidente o una selección explícita.

    Una coincidencia de nombres nunca acredita por sí sola el MBID.
    Una edición con el mismo título puede corresponder a varios países.
    """
    candidatos, artistas, ediciones = set(), set(), set()
    principal = _normalizar(artista)
    titulo_album = _normalizar(album)
    # Un ISRC verificado distingue versiones incluso si difiere el álbum.
    por_codigo = [f for f in fichas if f.get('_isrc_coincide')]
    if not manual and por_codigo:
        fichas = por_codigo
    for ficha in fichas:
        nombres = {a['mbid'] for a in ficha['creditos']
                   if principal and principal in (
                       _normalizar(a['nombre']),
                       _normalizar(a.get('acreditado_como')))}
        if manual and ficha['mbid'] != manual:
            continue
        if not manual and not nombres:
            continue
        candidatos.add(ficha['mbid'])
        artistas.update(nombres)
        ediciones.update(e['mbid'] for e in ficha['ediciones']
                         if _normalizar(e['titulo']) == titulo_album)

    resultado = {'estado': 'sin_datos', 'confianza': 0.0,
                 'candidatos': sorted(candidatos), 'grabacion': None,
                 'edicion': None}
    if manual:
        if not candidatos:
            raise ValueError('Grabación manual ausente del catálogo activo')
        resultado.update(estado='manual', confianza=1.0, grabacion=manual)
    elif len(candidatos) > 1 or len(artistas) > 1:
        resultado.update(estado='ambiguo')
    elif candidatos and (ediciones or por_codigo):
        resultado.update(estado='probable', confianza=0.8,
                         grabacion=next(iter(candidatos)))
    elif candidatos:
        resultado.update(estado='candidato', confianza=0.5)
    if resultado['grabacion'] and len(ediciones) == 1:
        resultado['edicion'] = ediciones.pop()
    return resultado


#----| Prioridad por actividad local y reanudación tras cambios de revisión
def _obtener_pendientes(cursor, limite: int,
                        id_artista: Optional[int]) -> list:
    """Agrupa por nombre principal solo para ordenar, nunca para fusionar."""
    cursor.execute("""
        WITH escuchas AS (
            SELECT c.id_cancion, c.artista_principal, r.ts, r.ms_played
            FROM analisis.reproduccion r
            JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
            WHERE NULLIF(TRIM(c.artista_principal), '') IS NOT NULL
              AND (%s::BIGINT IS NULL OR EXISTS (
                  SELECT 1 FROM analisis.artista_cancion ac
                  WHERE ac.id_cancion = c.id_cancion AND ac.id_artista = %s
              ))
        ), prioridad AS (
            SELECT e.artista_principal, COUNT(*)::BIGINT AS veces,
                   COUNT(DISTINCT e.ts::DATE)::BIGINT AS dias,
                   SUM(GREATEST(e.ms_played, 0))::BIGINT AS tiempo
            FROM escuchas e GROUP BY e.artista_principal
        ), pistas AS (
            SELECT c.id_cancion, c.nombre, c.artista_principal, c.nombre_album, UPPER(TRIM(c.isrc)) AS codigo,
                   4 AS nivel,
                   p.veces, p.dias, p.tiempo
            FROM (SELECT DISTINCT id_cancion FROM escuchas) e
            JOIN analisis.dim_cancion c USING (id_cancion)
            JOIN prioridad p USING (artista_principal)
        ), lote AS (
            SELECT t.*, CASE WHEN v.estado = 'manual' THEN v.grabacion
                             END AS manual
            FROM pistas t
            LEFT JOIN catalogo.vinculo v USING (id_cancion)
            WHERE v.vigente IS NOT TRUE OR v.nivel < t.nivel
            ORDER BY t.veces DESC, t.dias DESC,
                     t.tiempo DESC, t.id_cancion
            LIMIT %s
        )
        SELECT l.id_cancion, l.artista_principal, l.nombre_album, l.nivel,
               l.manual::TEXT, r.datos || jsonb_build_object(
                   '_isrc_coincide', COALESCE(r.datos->'isrc' ? l.codigo, FALSE),
                   'ediciones', COALESCE(r.datos->'ediciones', '[]'::JSONB) ||
                   COALESCE((
                       SELECT jsonb_agg(e.datos) FROM catalogo.edicion_grabacion e
                       WHERE e.grabacion = r.mbid AND e.vigente
                         AND LOWER(e.datos->>'titulo') = LOWER(TRIM(l.nombre_album))
                   ), '[]'::JSONB))
        FROM lote l
        LEFT JOIN (
            SELECT g.mbid, g.datos FROM catalogo.registro g
            JOIN catalogo.paquete p USING (id_paquete)
            WHERE p.activo AND p.fuente = 'musicbrainz'
        ) r ON (l.manual IS NULL AND
                (LOWER(r.datos->>'titulo') = LOWER(TRIM(l.nombre))
                 OR LOWER(r.datos->>'titulo') = regexp_replace(LOWER(TRIM(l.nombre)),
                    '[[:space:]]*[(](feat[.]?|ft[.]?|featuring) [^()]+[)]$', '')
                 OR (l.codigo ~ '^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}'
                     AND r.datos->'isrc' ? l.codigo)))
            OR r.mbid = l.manual
        ORDER BY l.id_cancion
    """, (id_artista, id_artista, limite))
    return cursor.fetchall()


def _obtener_revision(cursor) -> int:
    """Registra hasta qué instalación se evaluó la correspondencia."""
    cursor.execute("""
        SELECT COALESCE(MAX(p.id_paquete), 0) FROM catalogo.paquete p
        WHERE p.activo
    """)
    return cursor.fetchone()[0]


def _guardar(cursor, revision: int, resultados: dict) -> None:
    """Confirma el progreso de un único lote sin rebajar ampliaciones."""
    if not resultados:
        return
    filas = [(clave, revision, nivel, d['estado'], d['confianza'],
              d['candidatos'], d['grabacion'], d['edicion'])
             for clave, (nivel, d) in resultados.items()]
    execute_values(cursor, """
        INSERT INTO catalogo.vinculo AS v
            (id_cancion, revision, nivel, estado, confianza, candidatos,
             grabacion, edicion)
        VALUES %s
        ON CONFLICT (id_cancion) DO UPDATE SET
            revision = EXCLUDED.revision, vigente = TRUE,
            nivel = GREATEST(v.nivel, EXCLUDED.nivel),
            estado = EXCLUDED.estado, confianza = EXCLUDED.confianza,
            candidatos = EXCLUDED.candidatos, grabacion = EXCLUDED.grabacion,
            edicion = EXCLUDED.edicion, actualizado = CURRENT_TIMESTAMP
    """, filas, template='(%s,%s,%s,%s,%s,%s::uuid[],%s,%s)', page_size=500)


def enriquecer(limite: int = 100, id_artista: Optional[int] = None) -> dict:
    """Resuelve primero las pistas más escuchadas, todas con detalle completo."""
    if limite < 1 or (id_artista is not None and id_artista < 1):
        raise ValueError('Límite o artista inválido')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            _bloquear(cursor)
            revision = _obtener_revision(cursor)
            filas = _obtener_pendientes(cursor, limite, id_artista)
            grupos = {}
            resultados = {}
            for clave, artista, album, nivel, manual, ficha in filas:
                grupo = grupos.setdefault(
                    (clave, artista, album, nivel, manual), [])
                if ficha:
                    grupo.append(ficha)
            for (clave, artista, album, nivel, manual), fichas in grupos.items():
                if manual and not fichas:
                    #Mantener la elección sin atribuir la edición anterior.
                    datos = {'estado': 'manual', 'confianza': 1.0,
                             'candidatos': [manual], 'grabacion': manual,
                             'edicion': None}
                else:
                    datos = _resolver(artista, album, fichas, manual)
                resultados[clave] = (nivel, datos)
            _guardar(cursor, revision, resultados)
    estados = Counter(d['estado'] for _, d in resultados.values())
    return {'procesadas': len(resultados), 'estados': dict(estados),
            'revision': revision}


def vincular(id_cancion: int, mbid: str) -> dict:
    """Registra una selección local explícita con una grabación instalada."""
    validar_id('musicbrainz', mbid)
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            _bloquear(cursor)
            revision = _obtener_revision(cursor)
            cursor.execute("""
                SELECT c.artista_principal, c.nombre_album, r.datos
                FROM analisis.dim_cancion c
                CROSS JOIN catalogo.registro r
                JOIN catalogo.paquete p ON p.id_paquete = r.id_paquete
                WHERE c.id_cancion = %s AND r.mbid = %s::UUID
                  AND p.activo AND p.fuente = 'musicbrainz'
            """, (id_cancion, mbid))
            filas = cursor.fetchall()
            if not filas:
                raise ValueError('Canción o grabación desconocida')
            datos = _resolver(filas[0][0], filas[0][1],
                              [fila[2] for fila in filas], mbid)
            _guardar(cursor, revision, {id_cancion: (4, datos)})
    return datos


def _obtener_busqueda(cursor, id_cancion: int) -> dict | None:
    """Consulta el estado de búsqueda incluso si el vínculo requiere revisión."""
    cursor.execute("""
        SELECT estado, COALESCE(parametros->'candidatos', '[]'::JSONB),
               detalle, proximo
        FROM catalogo.trabajo WHERE tipo = 'buscar' AND clave = %s
    """, (str(id_cancion), ))
    fila = cursor.fetchone()
    if not fila:
        return None
    return dict(zip(('estado', 'candidatos', 'detalle', 'proximo'), fila))


def consultar_cancion(id_cancion: int, completa: bool = False) -> dict:
    """Muestra el vínculo y las evidencias del nivel de detalle alcanzado."""
    with gestionar_conexion() as conexion:
        conexion.set_session(isolation_level='REPEATABLE READ', readonly=True)
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT v.estado, v.confianza::DOUBLE PRECISION, v.nivel,
                       v.candidatos::TEXT[], v.grabacion::TEXT, v.edicion::TEXT,
                       v.actualizado, v.revision, v.vigente
                FROM catalogo.vinculo v WHERE v.id_cancion = %s
            """, (id_cancion, ))
            fila = cursor.fetchone()
            if not fila or not fila[8]:
                datos = {'estado': 'pendiente', 'metadatos': [],
                         'motivo': 'revision_pendiente' if fila else 'sin_vinculo'}
                if fila:
                    datos['estado_anterior'] = fila[0]
                    datos['actualizado'] = fila[6]
                if completa:
                    datos['busqueda'] = _obtener_busqueda(cursor, id_cancion)
                return datos
            claves = ('estado', 'confianza', 'nivel', 'candidatos',
                      'grabacion', 'edicion', 'actualizado', 'revision')
            datos = dict(zip(claves, fila))
            nivel = 4 if completa else fila[2]
            campos = _obtener_ficha(cursor, fila[4], nivel, completa) if fila[4] else []
            candidatos = {}
            if completa and not fila[4]:
                for mbid in (fila[3] or [])[:5]:
                    candidatos[mbid] = _obtener_ficha(cursor, mbid, 4, True)
            busqueda = None
            if completa:
                busqueda = _obtener_busqueda(cursor, id_cancion)
    return {**datos, 'metadatos': campos, 'catalogo_completo': False,
            'disponible': bool(campos), 'metadatos_candidatos': candidatos,
            **({'busqueda': busqueda} if completa else {})}
