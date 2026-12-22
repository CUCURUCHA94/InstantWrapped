"""Instala y consulta versiones completas del catálogo abierto"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
#--| Terceros
from psycopg2.extras import Json, execute_values
#--| Mis imports
from src.backend.catalogo.fuentes import validar_id
from src.backend.catalogo.paquetes import MAX_BYTES, verificar_paquete
from src.backend.conexdb import gestionar_conexion

LOCK_CATALOGO = 187946212


class CatalogoOcupado(ValueError):
    """Otra transacción está actualizando el catálogo."""


#----| Escritura serializada e independiente de Spotify
def _bloquear(cursor) -> None:
    """Evita calcular vínculos con dos revisiones distintas en un lote."""
    cursor.execute('SELECT pg_try_advisory_xact_lock(%s)', (LOCK_CATALOGO, ))
    if not cursor.fetchone()[0]:
        raise CatalogoOcupado('Hay una actualización del catálogo activa')


def _invalidar_vinculos(cursor, modulo: str, nuevo: int) -> None:
    """Revisa títulos añadidos o retirados y selecciones manuales afectadas."""
    cursor.execute("""
        WITH cambios AS (
            SELECT r.mbid, LOWER(r.datos->>'titulo') AS titulo
            FROM catalogo.registro r JOIN catalogo.paquete p USING (id_paquete)
            WHERE p.fuente = 'musicbrainz' AND p.modulo = %s
              AND (p.activo OR p.id_paquete = %s)
        )
        UPDATE catalogo.vinculo v SET vigente = FALSE
        FROM analisis.dim_cancion c
        WHERE v.id_cancion = c.id_cancion AND v.vigente
          AND (LOWER(TRIM(c.nombre)) IN (SELECT titulo FROM cambios)
               OR v.grabacion IN (SELECT mbid FROM cambios))
    """, (modulo, nuevo))


def _invalidar_pendientes(cursor) -> None:
    """Revisa juntas las grabaciones descargadas desde el último lote."""
    cursor.execute("""
        SELECT 1 FROM catalogo.trabajo
        WHERE tipo IN ('grabacion', 'ediciones')
          AND parametros->>'vinculos_pendientes' = 'true' LIMIT 1
    """)
    if not cursor.fetchone():
        return
    _bloquear(cursor)
    cursor.execute("""
        WITH pendientes AS (
            SELECT tipo, CASE WHEN tipo IN ('grabacion', 'ediciones')
                              THEN clave::UUID END AS mbid
            FROM catalogo.trabajo
            WHERE tipo IN ('grabacion', 'ediciones')
              AND parametros->>'vinculos_pendientes' = 'true'
        ), cambios AS (
            SELECT r.mbid, LOWER(r.datos->>'titulo') AS titulo
            FROM pendientes t JOIN catalogo.registro r ON r.mbid = t.mbid
            JOIN catalogo.paquete p USING (id_paquete)
            WHERE t.tipo = 'grabacion' AND p.activo AND p.fuente = 'musicbrainz'
        )
        UPDATE catalogo.vinculo v SET vigente = FALSE
        FROM analisis.dim_cancion c
        WHERE v.id_cancion = c.id_cancion AND v.vigente AND (
            LOWER(TRIM(c.nombre)) IN (SELECT titulo FROM cambios)
            OR v.grabacion IN (SELECT mbid FROM cambios)
            OR v.grabacion IN (SELECT mbid FROM pendientes WHERE tipo = 'ediciones')
            OR (cardinality(v.candidatos) = 1 AND v.candidatos[1] IN
                (SELECT mbid FROM pendientes WHERE tipo = 'ediciones'))
        )
    """)
    cursor.execute("""
        UPDATE catalogo.trabajo SET parametros = parametros - 'vinculos_pendientes'
        WHERE tipo IN ('grabacion', 'ediciones')
          AND parametros->>'vinculos_pendientes' = 'true'
    """)


def _instalar(cursor, datos: dict, invalidar: bool = True) -> dict:
    """Activa solo un conjunto completo, conservando la revisión anterior."""
    _bloquear(cursor)
    fuente, modulo = datos['fuente'], datos['modulo']
    version = datos['version']
    cursor.execute("""
        SELECT p.version, p.sha256 FROM catalogo.paquete p
        WHERE p.fuente = %s AND p.modulo = %s AND p.activo
    """, (fuente, modulo))
    anterior = cursor.fetchone()
    resultado = {'fuente': fuente, 'modulo': modulo, 'version': version}
    if anterior:
        if anterior == (version, datos['sha256']):
            return {**resultado, 'estado': 'vigente'}
        if anterior[0] >= version:
            raise ValueError('Versión antigua o reutilizada con otros datos')

    cursor.execute("""
        INSERT INTO catalogo.paquete
            (fuente, modulo, version, licencia, fecha, sha256, cantidad)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id_paquete
    """, (fuente, modulo, version, datos['licencia'], datos['fecha'],
          datos['sha256'], datos['cantidad']))
    nuevo = cursor.fetchone()[0]
    filas = ((nuevo, ficha.get('qid', ficha['mbid']), ficha['mbid'], Json(ficha))
             for ficha in datos['registros'])
    execute_values(cursor, """
        INSERT INTO catalogo.registro (id_paquete, identificador, mbid, datos)
        VALUES %s
    """, filas, page_size=500)
    cursor.execute("""
        SELECT COUNT(*)::BIGINT FROM catalogo.registro r
        WHERE r.id_paquete = %s
    """, (nuevo, ))
    if cursor.fetchone()[0] != datos['cantidad']:
        raise ValueError('Instalación incompleta')
    if fuente == 'musicbrainz' and invalidar:
        _invalidar_vinculos(cursor, modulo, nuevo)
    cursor.execute("""
        UPDATE catalogo.paquete SET activo = FALSE
        WHERE fuente = %s AND modulo = %s AND activo
    """, (fuente, modulo))
    cursor.execute("""
        UPDATE catalogo.paquete SET activo = TRUE WHERE id_paquete = %s
    """, (nuevo, ))
    return {**resultado, 'estado': 'instalado'}


def instalar_paquete(ruta: Path) -> dict:
    """Verifica el archivo antes de abrir la transacción de actualización."""
    with ruta.open('rb') as archivo:
        datos = verificar_paquete(archivo.read(MAX_BYTES + 1))
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            if datos['formato'] == 2:
                return _instalar_entidades(cursor, datos)
            return _instalar(cursor, datos)


def _instalar_entidades(cursor, datos: dict) -> dict:
    """Activa una versión completa de un módulo de entidades."""
    _bloquear(cursor)
    fuente, modulo, version = datos['fuente'], datos['modulo'], datos['version']
    resultado = {'fuente': fuente, 'modulo': modulo, 'version': version}
    cursor.execute("""
        SELECT version, sha256 FROM catalogo.paquete
        WHERE fuente = %s AND modulo = %s AND activo
    """, (fuente, modulo))
    anterior = cursor.fetchone()
    if anterior:
        if anterior == (version, datos['sha256']):
            return {**resultado, 'estado': 'vigente'}
        if anterior[0] >= version:
            raise ValueError('Versión antigua o reutilizada con otros datos')
    cursor.execute("""
        INSERT INTO catalogo.paquete
            (fuente, modulo, version, licencia, fecha, sha256, cantidad)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id_paquete
    """, (fuente, modulo, version, datos['licencia'], datos['fecha'],
          datos['sha256'], datos['cantidad']))
    cursor.fetchone()
    cursor.execute("""
        UPDATE catalogo.entidad SET vigente = FALSE
        WHERE fuente = %s AND modulo = %s AND vigente
    """, (fuente, modulo))
    filas = ((fuente, datos['tipo'], r['mbid'], modulo, version,
              r['identificador'], Json(r['datos']), datos['licencia'], datos['fecha'])
             for r in datos['registros'])
    execute_values(cursor, """
        INSERT INTO catalogo.entidad
            (fuente, tipo, mbid, modulo, version, identificador, datos, licencia, fecha)
        VALUES %s
    """, filas, page_size=500)
    cursor.execute("""
        UPDATE catalogo.paquete SET activo = FALSE
        WHERE fuente = %s AND modulo = %s AND activo
    """, (fuente, modulo))
    cursor.execute("""
        UPDATE catalogo.paquete SET activo = TRUE
        WHERE fuente = %s AND modulo = %s AND version = %s
    """, (fuente, modulo, version))
    return {**resultado, 'estado': 'instalado'}


#----| Consulta sin historial ni acceso a proveedores
def obtener_estado() -> dict:
    """Informa de la cobertura parcial, las pausas y el progreso vigente."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT p.fuente, p.modulo, p.version, p.fecha, p.cantidad
                FROM catalogo.paquete p WHERE p.activo
                ORDER BY p.fuente, p.modulo
            """)
            modulos = cursor.fetchall()
            cursor.execute("""
                SELECT CASE WHEN v.vigente THEN v.estado ELSE 'pendiente' END,
                       COUNT(*)::BIGINT FROM catalogo.vinculo v
                GROUP BY 1
            """)
            resumen = dict(cursor.fetchall())
            cursor.execute("""
                SELECT t.fuente, t.reanudar_desde FROM catalogo.pausa t
                WHERE t.reanudar_desde > CURRENT_TIMESTAMP
            """)
            pausas = dict(cursor.fetchall())
    claves = ('fuente', 'modulo', 'version', 'fecha', 'cantidad')
    return {'modulos': [dict(zip(claves, fila)) for fila in modulos],
            'vinculos': resumen, 'pausas': pausas, 'catalogo_completo': False}


def _obtener_campos(cursor, mbids: list[str], fuente: str,
                    campos: list[str]) -> list[dict]:
    """Conserva las evidencias de cada módulo sin mezclar valores en conflicto."""
    cursor.execute("""
        SELECT m.mbid::TEXT, m.identificador, m.campo, m.valor, m.fuente,
               m.modulo, m.version, m.licencia, m.fecha,
               m.confianza::DOUBLE PRECISION, m.estado
        FROM catalogo.v_metadato m
        WHERE m.mbid = ANY(%s::uuid[]) AND m.fuente = %s
          AND m.campo = ANY(%s)
        ORDER BY m.mbid, m.fecha DESC, m.modulo, m.identificador, m.campo
    """, (mbids, fuente, campos))
    claves = ('mbid', 'identificador', 'campo', 'valor', 'fuente', 'modulo',
              'version', 'licencia', 'fecha', 'confianza', 'estado')
    return [dict(zip(claves, fila)) for fila in cursor.fetchall()]


def _obtener_entidades(cursor, mbid: str, campos: list[dict]) -> list[dict]:
    """Consulta la procedencia de la grabación y sus entidades relacionadas."""
    ids = {mbid}
    for campo in campos:
        if campo['campo'] in ('creditos', 'obras', 'ediciones'):
            ids.update(e['mbid'] for e in campo['valor'])
    cursor.execute("""
        SELECT e.datos, e.fecha FROM catalogo.edicion_grabacion e
        WHERE e.grabacion = %s::UUID AND e.vigente ORDER BY e.edicion
    """, (mbid, ))
    ediciones = cursor.fetchall()
    ids.update(d['mbid'] for d, _ in ediciones)
    cursor.execute("""
        SELECT e.mbid::TEXT, e.tipo, e.identificador, e.campo, e.valor,
               e.fuente, e.modulo, e.version, e.licencia, e.fecha,
               e.confianza::DOUBLE PRECISION, e.estado
        FROM catalogo.v_metadato_entidad e
        WHERE e.mbid = ANY(%s::UUID[])
        ORDER BY e.tipo, e.mbid, e.fuente, e.campo
    """, (sorted(ids), ))
    claves = ('mbid', 'tipo', 'identificador', 'campo', 'valor', 'fuente',
              'modulo', 'version', 'licencia', 'fecha', 'confianza', 'estado')
    datos = [dict(zip(claves, fila)) for fila in cursor.fetchall()]
    datos.extend({'mbid': mbid, 'tipo': 'grabacion', 'identificador': mbid,
                  'campo': 'edicion', 'valor': edicion, 'fuente': 'musicbrainz',
                  'modulo': 'consulta-paginada', 'version': None,
                  'licencia': 'CC0-1.0', 'fecha': fecha, 'confianza': 1.0,
                  'estado': 'observado'} for edicion, fecha in ediciones)
    return datos


def _obtener_ficha(cursor, mbid: str, nivel: int,
                   completa: bool = False) -> list[dict]:
    """Amplía la identidad con duración, ediciones, obras y Wikidata."""
    campos = ['mbid', 'titulo', 'creditos']
    grupos = (['duracion_ms', 'isrc', 'desambiguacion'],
              ['ediciones', 'primera_publicacion'], ['obras'])
    for grupo in grupos[:nivel]:
        campos.extend(grupo)
    datos = _obtener_campos(cursor, [mbid], 'musicbrainz', campos)
    if nivel >= 4:
        artistas = {a['mbid'] for d in datos if d['campo'] == 'creditos'
                    for a in d['valor']}
        if artistas:
            datos.extend(_obtener_campos(
                cursor, sorted(artistas), 'wikidata',
                ['qid', 'etiqueta', 'idioma_etiqueta', 'tipos', 'generos',
                 'paises_origen', 'ciudadanias', 'nacimiento', 'fundacion',
                 'fallecimiento']))
    if completa:
        datos.extend(_obtener_entidades(cursor, mbid, datos))
    return datos


def consultar_grabacion(mbid: str, completa: bool = False) -> dict:
    """Consulta directamente el catálogo aunque no haya escuchas importadas."""
    validar_id('musicbrainz', mbid)
    with gestionar_conexion() as conexion:
        conexion.set_session(isolation_level='REPEATABLE READ', readonly=True)
        with conexion.cursor() as cursor:
            datos = _obtener_ficha(cursor, mbid, 4, completa)
    return {'metadatos': datos, 'catalogo_completo': False}
