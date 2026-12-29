"""Comprueba las consultas personales en una base PostgreSQL vacía de pruebas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from contextlib import closing
from datetime import date
import json
from pathlib import Path
#--| Utilidades de pruebas
from test.helpers import comprobar_esquemas_libres, valor_consulta
from test.test_fuentes import grabacion
#--| Terceros
import psycopg2
import pytest
#--| Mis imports
from src.backend import conexdb
from src.backend.analisis.albumes import obtener_estadisticas_album
from src.backend.analisis.artistas import obtener_estadisticas_artistas
from src.backend.analisis.canciones import obtener_estadisticas_cancion
from src.backend.analisis.temporal import obtener_estadisticas_temporales
from src.backend.analisis.albumes import album_favorito, rankings_albumes
from src.backend.analisis.metricas import FILTRO_ARTISTA_SQL, RANGO_SQL
from src.backend.analisis.artistas import _obtener_metricas_canciones
from src.backend.analisis.canciones import _obtener_albumes_cancion
from src.backend.analisis.catalogos import listar_canciones
from src.backend.analisis.general import _obtener_albumes_distintos
from src.backend.analisis.personales import BLOQUES, obtener_estadisticas_personales
from src.backend.analisis.perfil_personal import OpcionesIdentidad, ejecutar_identidad
from src.backend.analisis.temporal import _obtener_totales
from src.backend.spotify.spotify_guardado import _guardar_album_track
from src.backend.catalogo.portabilidad_bd import exportar_catalogo, instalar_directorio
from src.backend.catalogo.paquetes import crear_paquete, verificar_paquete
from src.backend.catalogo.entidades import proyectar_musicbrainz

pytestmark = pytest.mark.ejecucion_real
RAIZ = Path(__file__).resolve().parents[1]
GRABACION = '20000000-0000-4000-8000-000000000001'
ARTISTA = '30000000-0000-4000-8000-000000000001'
EDICION = '10000000-0000-4000-8000-000000000001'


@pytest.fixture
def postgres_personal(monkeypatch, dsn_postgres):
    """Exige una base local vacía creada expresamente para esta prueba."""
    dsn = dsn_postgres
    with closing(psycopg2.connect(dsn, connect_timeout=3)) as conexion:
        with conexion.cursor() as cursor:
            comprobar_esquemas_libres(cursor)
            for nombre in ('1_raw.sql', '2_analisis.sql', '4_spotify_cache.sql',
                           '6_catalogo_abierto.sql', '7_catalogo_trabajos.sql',
                           '9_identidad_grabacion.sql','11_tiempo_efectivo.sql'):
                cursor.execute((RAIZ / 'sql' / nombre).read_text(encoding='utf-8'))
            cursor.execute("""
                INSERT INTO analisis.dim_cancion
                    (uri_original, nombre, artista_principal, enriquecida_api)
                VALUES ('spotify:track:AAAAAAAAAAAAAAAAAAAAAA', 'Pista A', 'Artista A', TRUE)
                RETURNING id_cancion
            """)
            cancion = valor_consulta(cursor)
            cursor.execute("""
                INSERT INTO analisis.dim_artista (nombre) VALUES ('Artista A')
                RETURNING id_artista
            """)
            artista = valor_consulta(cursor)
            cursor.execute('INSERT INTO analisis.artista_cancion (id_cancion, id_artista) '
                           'VALUES (%s, %s)',
                           (cancion, artista))
            cursor.execute("""
                INSERT INTO analisis.dim_album (nombre, spotify_uri, tipo_album)
                VALUES ('Álbum A', 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA', 'album')
                RETURNING id_album
            """)
            album = valor_consulta(cursor)
            cursor.execute('INSERT INTO analisis.cancion_album VALUES (%s, %s)',
                           (cancion, album))
            cursor.execute("""
                INSERT INTO cache_spotify.peticion
                    (clave, tipo, spotify_id, estado, respuesta, aplicada)
                VALUES ('track:AAAAAAAAAAAAAAAAAAAAAA', 'track',
                        'AAAAAAAAAAAAAAAAAAAAAA', 'ok', %s::jsonb, TRUE)
            """, (json.dumps({'album': {'uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA',
                                         'album_type': 'album'}}),))
            cursor.execute("""
                INSERT INTO analisis.dim_contexto (platform, skipped, reason_end)
                VALUES ('web', FALSE, 'trackdone') RETURNING id_contexto
            """)
            contexto = valor_consulta(cursor)
            cursor.execute("""
                INSERT INTO catalogo.vinculo
                    (id_cancion, revision, nivel, estado, confianza, candidatos,
                     grabacion, edicion)
                VALUES (%s, 1, 4, 'manual', 1, ARRAY[%s::uuid], %s::uuid, %s::uuid)
            """, (cancion, GRABACION, GRABACION, EDICION))
            cursor.execute("""
                INSERT INTO catalogo.paquete
                    (fuente, modulo, version, licencia, fecha, sha256, cantidad, activo)
                VALUES ('musicbrainz', 'sintetico', 1, 'CC0-1.0', '2025-01-01',
                        %s, 1, TRUE) RETURNING id_paquete
            """, ('0' * 64,))
            paquete = valor_consulta(cursor)
            ficha = {'mbid': GRABACION, 'titulo': 'Pista A', 'duracion_ms': 120000,
                     'primera_publicacion': '1995',
                     'creditos': [{'mbid': ARTISTA, 'nombre': 'Artista A'}],
                     'ediciones': [{'mbid': EDICION, 'titulo': 'Álbum A'}], 'obras': []}
            cursor.execute("""
                INSERT INTO catalogo.registro VALUES (%s, %s, %s::uuid, %s::jsonb)
            """, (paquete, GRABACION, GRABACION, json.dumps(ficha)))
            cursor.execute("""
                INSERT INTO catalogo.entidad
                    (fuente, tipo, mbid, modulo, version, identificador, datos, licencia)
                VALUES ('wikidata', 'artista', %s::uuid, 'sintetico', 1, 'Q1',
                        %s::jsonb, 'CC0-1.0')
            """, (ARTISTA, json.dumps({'mbid': ARTISTA, 'qid': 'Q1',
                                       'generos': ['Q2'], 'paises_origen': ['Q3']})))
            for instante, ms, plataforma in (
                    ('2025-12-31T23:59:00Z', 120000, 'web'),
                    ('2026-01-01T00:01:00Z', 120000, 'web'),
                    ('2026-01-01T00:02:00Z', 10000, 'unknown')):
                cursor.execute("""
                    INSERT INTO raw.reproducciones
                        (ts, ms_played, platform, spotify_track_uri, skipped, reason_end)
                    VALUES (%s, %s, %s, 'spotify:track:AAAAAAAAAAAAAAAAAAAAAA',
                            FALSE, 'trackdone')
                    RETURNING hash_evento
                """, (instante, ms, plataforma))
                huella = valor_consulta(cursor)
                cursor.execute("""
                    INSERT INTO analisis.reproduccion
                        (ts, hash_evento, id_cancion, id_contexto, ms_played)
                    VALUES (%s::timestamptz AT TIME ZONE 'UTC', %s, %s, %s, %s)
                """, (instante, huella, cancion, contexto, ms))
            # La migración debe reconocer el crédito principal del historial anterior.
            cursor.execute((RAIZ / 'sql' / '10_creditos_artista.sql').read_text(encoding='utf-8'))
            cursor.execute('SELECT orden_credito FROM analisis.artista_cancion '
                           'WHERE id_cancion = %s AND id_artista = %s', (cancion, artista))
            assert cursor.fetchone() == (0,)
        conexion.commit()
    monkeypatch.setattr(conexdb, 'crear_conexion',
                        lambda: psycopg2.connect(dsn, connect_timeout=3))
    return True


@pytest.mark.usefixtures('postgres_personal')
def test_bloques_con_postgres_sintetico(tmp_path):
    """Ejecuta los seis bloques contra los esquemas reales con datos sintéticos."""
    for bloque in BLOQUES:
        salida = obtener_estadisticas_personales(bloque, zona='Europe/Madrid')
        assert salida['coste']['eventos_leidos'] == 2
        assert salida['calidad_historial_hasta_corte']['validas'] == 2
        assert salida['resultado']
    sesiones = obtener_estadisticas_personales('sesiones')['resultado']
    assert len(sesiones['grupos']['sesion']) == 1
    diversidad = obtener_estadisticas_personales('diversidad')['resultado']
    assert diversidad['diversidad']['generos']['cobertura'] == 1
    estado = tmp_path / 'estado.json'
    obtener_estadisticas_personales('rankings', estado=estado)
    repetido = obtener_estadisticas_personales('rankings', estado=estado)
    assert repetido['secuencia'] == {'reutilizados': 2, 'recalculados': 0}


    ruta = tmp_path / 'identidad.json'
    opciones = OpcionesIdentidad(fecha=date(2026, 1, 1))
    perfil = ejecutar_identidad('perfil', ruta, zona='UTC', opciones=opciones)
    assert perfil['evidencia']['escuchas_validas'] == 2
    assert not ruta.exists()
    nuevos = ejecutar_identidad('actualizar', ruta, zona='UTC')
    assert nuevos['logros_nuevos'] >= 1
    assert ejecutar_identidad('actualizar', ruta, zona='UTC')['logros_nuevos'] == 0


@pytest.mark.usefixtures('postgres_personal')
def test_identidad_grabacion_y_creditos_con_postgres():
    """Agrupa una edición equivalente y conserva versiones y créditos."""
    with closing(conexdb.crear_conexion()) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("SELECT id_artista FROM analisis.dim_artista WHERE nombre = 'Artista A'")
            artista_a = valor_consulta(cursor)
            cursor.execute("INSERT INTO analisis.dim_artista (nombre) VALUES ('Artista B') "
                           "RETURNING id_artista")
            artista_b = valor_consulta(cursor)
            filas = (
                ('BBBBBBBBBBBBBBBBBBBBBB', 'Tema', 120000, 'ESAAA2600001'),
                ('CCCCCCCCCCCCCCCCCCCCCC', 'Tema', 121000, 'ESAAA2600001'),
                ('DDDDDDDDDDDDDDDDDDDDDD', 'Tema (En directo)', 120000, 'ESAAA2600001'),
                ('EEEEEEEEEEEEEEEEEEEEEE', 'Tema', 120000, 'ESAAA2600001'),
                ('FFFFFFFFFFFFFFFFFFFFFF', 'Tema', 130000, 'ESAAA2600001'),
                ('GGGGGGGGGGGGGGGGGGGGGG', 'Tema', 120000, 'ESAAA2600002'),
            )
            ids = []
            for uri, titulo, duracion, isrc in filas:
                cursor.execute("""
                    INSERT INTO analisis.dim_cancion
                        (uri_original, nombre, duracion_ms, artista_principal, isrc)
                    VALUES (%s, %s, %s, 'Artista A', %s) RETURNING id_cancion
                """, ('spotify:track:' + uri, titulo, duracion, isrc))
                ids.append(valor_consulta(cursor))
            for cancion in ids[:2]:
                cursor.execute("""
                    INSERT INTO analisis.artista_cancion
                        (id_cancion, id_artista, orden_credito)
                    VALUES (%s, %s, 0), (%s, %s, 1)
                """, (cancion, artista_a, cancion, artista_b))
            for cancion in ids[2:]:
                artista = artista_b if cancion == ids[3] else artista_a
                cursor.execute("""
                    INSERT INTO analisis.artista_cancion
                        (id_cancion, id_artista, orden_credito)
                    VALUES (%s, %s, 0)
                """, (cancion, artista))
            cursor.execute("""
                SELECT id_cancion_identidad, pistas_equivalentes
                FROM analisis.v_cancion_identidad WHERE id_cancion = ANY(%s)
                ORDER BY id_cancion
            """, (ids,))
            identidades = cursor.fetchall()
            assert identidades[0] == identidades[1]
            assert identidades[0][1] == 2
            assert len({fila[0] for fila in identidades[2:]}) == 4

            cursor.execute("""
                INSERT INTO analisis.reproduccion (ts, hash_evento, id_cancion, ms_played)
                VALUES ('2026-03-01 10:00', %s, %s, 100000),
                       ('2026-03-01 10:10', %s, %s, 80000)
            """, ('a' * 64, ids[0], 'b' * 64, ids[1]))
            cursor.execute("""
                SELECT COUNT(*), COUNT(DISTINCT vi.id_cancion_identidad), SUM(r.ms_played)
                FROM analisis.reproduccion r
                JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
                WHERE r.id_cancion = ANY(%s)
            """, (ids[:2],))
            assert cursor.fetchone() == (2, 1, 180000)
            cursor.execute("""
                SELECT COUNT(*), COUNT(DISTINCT vi.id_cancion_identidad)
                FROM analisis.reproduccion r
                JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            """)
            assert cursor.fetchone() == (5, 2)
            assert _obtener_metricas_canciones(cursor, artista_a) == (2, 2, 0)
            assert _obtener_metricas_canciones(cursor, artista_b) == (1, 0, 1)

            for nombre, tipo in (('Single', 'single'), ('Álbum', 'album')):
                cursor.execute("""
                    INSERT INTO analisis.dim_album (nombre, tipo_album)
                    VALUES (%s, %s) RETURNING id_album
                """, (nombre, tipo))
                album = valor_consulta(cursor)
                cursor.execute("INSERT INTO analisis.cancion_album VALUES (%s, %s)",
                               (ids[0] if tipo == 'single' else ids[1], album))
            cursor.execute("""
                SELECT COUNT(DISTINCT id_album) FROM analisis.cancion_album
                WHERE id_cancion = ANY(%s)
            """, (ids[:2],))
            assert valor_consulta(cursor) == 2
        conexion.commit()

    # Una sola fila por grabación al buscar y paginar, también si hubo dos lanzamientos.
    pagina = listar_canciones('Tema', limite=3)
    resto = listar_canciones('Tema', limite=3, desplazamiento=3)
    resultados = pagina['items'] + resto['items']
    assert pagina['total'] == resto['total'] == len(resultados) == 5
    assert {item['id'] for item in resultados} == {ids[0], *ids[2:]}


@pytest.mark.usefixtures('postgres_personal')
def test_exportar_catalogo_portatil_es_reimportable(tmp_path):
    """Transporta módulos y relaciones públicas en una importación idempotente."""
    modulo = verificar_paquete(crear_paquete('musicbrainz', 'portatil', 1,
                                               [grabacion()]))
    with closing(conexdb.crear_conexion()) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("UPDATE catalogo.paquete SET activo = FALSE")
            cursor.execute("""
                INSERT INTO catalogo.paquete
                    (fuente, modulo, version, licencia, fecha, sha256, cantidad, activo)
                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                RETURNING id_paquete
            """, (modulo['fuente'], modulo['modulo'], modulo['version'],
                  modulo['licencia'], modulo['fecha'], modulo['sha256'],
                  modulo['cantidad']))
            paquete = valor_consulta(cursor)
            ficha = modulo['registros'][0]
            cursor.execute("""
                INSERT INTO catalogo.registro (id_paquete, identificador, mbid, datos)
                VALUES (%s, %s, %s::uuid, %s::jsonb)
            """, (paquete, ficha.get('qid', ficha['mbid']), ficha['mbid'],
                  json.dumps(ficha)))
            cursor.execute("""
                INSERT INTO catalogo.edicion_grabacion (grabacion, edicion, datos)
                VALUES (%s::uuid, %s::uuid, %s::jsonb)
            """, (ficha['mbid'], EDICION, json.dumps({'fuente': 'prueba'})))
            edicion = proyectar_musicbrainz('edicion', EDICION, {'id': EDICION, 'title': 'Sol'})
            cursor.execute("""
                INSERT INTO catalogo.entidad
                    (fuente, tipo, mbid, modulo, version, identificador,
                     datos, licencia, vigente)
                VALUES ('musicbrainz', 'edicion', %s::uuid, 'consulta', 3,
                        %s, %s::jsonb, 'CC0-1.0', TRUE)
            """, (EDICION, EDICION, json.dumps(edicion)))
        conexion.commit()

    carpeta = tmp_path / 'catalogo'
    salida = exportar_catalogo(carpeta)
    assert salida['paquetes'] == 1
    assert salida['relaciones'] == 1
    assert salida['entidades_consulta'] == 1
    with closing(conexdb.crear_conexion()) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                DELETE FROM catalogo.entidad
                WHERE fuente = 'musicbrainz' AND tipo = 'edicion'
                  AND mbid = %s::uuid AND modulo = 'consulta'
            """, (EDICION,))
        conexion.commit()
    instalado = instalar_directorio(carpeta)
    assert instalado['relaciones_instaladas'] == 1
    assert instalado['paquetes'][0]['estado'] == 'vigente'
    assert instalado['entidades_consulta_instaladas'] == 1
    repetido = instalar_directorio(carpeta)
    assert repetido['entidades_consulta_instaladas'] == 0
    assert repetido['entidades_consulta_conservadas'] == 1

    with closing(conexdb.crear_conexion()) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT id_cancion FROM analisis.dim_cancion LIMIT 1')
            cancion = valor_consulta(cursor)
            cursor.execute('SELECT id_artista FROM analisis.dim_artista LIMIT 1')
            artista = valor_consulta(cursor)
            cursor.execute("""
                UPDATE cache_spotify.peticion SET respuesta = %s::jsonb
                WHERE clave = 'track:AAAAAAAAAAAAAAAAAAAAAA'
            """, (json.dumps({'album': {'uri': 'spotify:album:BBBBBBBBBBBBBBBBBBBBBB',
                                         'album_type': 'single'}}),))
            assert _obtener_albumes_distintos(cursor) == 0
            assert not _obtener_albumes_cancion(cursor, cancion)
            for tipo in ('single', 'ep', 'compilation', None):
                cursor.execute("""
                    UPDATE cache_spotify.peticion SET respuesta = %s::jsonb
                    WHERE clave = 'track:AAAAAAAAAAAAAAAAAAAAAA'
                """, (json.dumps({'album': {'uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA',
                                             'album_type': tipo}}),))
                assert _obtener_albumes_distintos(cursor) == 0
            cursor.execute("""
                UPDATE cache_spotify.peticion SET respuesta = %s::jsonb
                WHERE clave = 'track:AAAAAAAAAAAAAAAAAAAAAA'
            """, (json.dumps({'album': {'uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA',
                                         'album_type': 'album'}}),))
            cursor.execute('DELETE FROM analisis.cancion_album WHERE id_cancion = %s',
                           (cancion,))
            assert _obtener_albumes_distintos(cursor) == 1
            cursor.execute("""
                INSERT INTO analisis.cancion_album (id_cancion, id_album)
                SELECT %s, id_album FROM analisis.dim_album
                WHERE spotify_uri = 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA'
            """, (cancion,))
            for numero, tipo in enumerate(('single', 'ep', 'compilation', None)):
                cursor.execute("""
                    INSERT INTO analisis.dim_album (nombre, tipo_album, spotify_uri)
                    VALUES (%s, %s, %s) RETURNING id_album
                """, (f'Prueba {tipo}', tipo, f'spotify:album:prueba{numero}'))
                cursor.execute('INSERT INTO analisis.cancion_album VALUES (%s, %s)',
                               (cancion, valor_consulta(cursor)))
            assert _obtener_albumes_distintos(cursor) == 1
            assert album_favorito(cursor, artista)[1] == 'Álbum A'
            assert rankings_albumes(
                cursor, (date(2025, 12, 31), date(2026, 1, 1)), FILTRO_ARTISTA_SQL,
                (artista,), 5, artista=True)[1][0] == 'Álbum A'
            assert len(_obtener_albumes_cancion(cursor, cancion)) == 1
            totales = _obtener_totales(cursor, 'WHERE TRUE' + RANGO_SQL,
                                       (date(2025, 12, 31), date(2026, 1, 1)), incluir_fechas=False)
            assert totales[3] == 1
            _guardar_album_track(cursor, cancion, {
                'uri': 'spotify:album:CCCCCCCCCCCCCCCCCCCCCC', 'name': 'Otro sencillo',
                'album_type': 'single'})
            cursor.execute("""
                SELECT tipo_album FROM analisis.dim_album
                WHERE spotify_uri = 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA'
            """)
            assert valor_consulta(cursor) == 'album'
            cursor.execute("""
                INSERT INTO raw.reproducciones
                    (ts, platform, ms_played, master_metadata_track_name,
                     master_metadata_album_artist_name, master_metadata_album_album_name,
                     spotify_track_uri)
                VALUES ('2026-01-02T10:00:00Z', 'web', 60000, 'Pista sin enriquecer',
                        'Otro artista', 'Álbum A', 'spotify:track:BBBBBBBBBBBBBBBBBBBBBB')
            """)
            cursor.execute((RAIZ / 'sql' / '3_transformacion.sql').read_text(encoding='utf-8'))
            cursor.execute("""
                SELECT al.spotify_uri FROM analisis.cancion_album ca
                JOIN analisis.dim_album al USING (id_album)
                JOIN analisis.dim_cancion c USING (id_cancion)
                WHERE c.uri_original = 'spotify:track:BBBBBBBBBBBBBBBBBBBBBB'
            """)
            assert cursor.fetchall() == [(None,)]
            cursor.execute("""
                INSERT INTO analisis.dim_album (nombre, tipo_album, spotify_uri)
                VALUES ('Enlace antiguo', 'album', 'spotify:album:DDDDDDDDDDDDDDDDDDDDDD')
            """)
            cursor.execute("""
                INSERT INTO analisis.cancion_album (id_cancion, id_album)
                SELECT c.id_cancion, al.id_album FROM analisis.dim_cancion c
                CROSS JOIN analisis.dim_album al
                WHERE c.uri_original = 'spotify:track:BBBBBBBBBBBBBBBBBBBBBB'
                  AND al.spotify_uri = 'spotify:album:DDDDDDDDDDDDDDDDDDDDDD'
            """)
            assert _obtener_albumes_distintos(cursor) == 1
        conexion.commit()


@pytest.mark.usefixtures('postgres_personal')
def test_albumes_empatados_con_tiempo_nulo():
    """Un crédito colaborativo entra en los tops aunque la duración sea nula."""
    dia = date(2025, 12, 31)
    with conexdb.gestionar_conexion() as conexion, conexion.cursor() as cursor:
        clave = 'B' * 22
        cursor.execute("""
            INSERT INTO analisis.dim_cancion
                (nombre, artista_principal, uri_original, enriquecida_api)
            VALUES ('Pista B', 'Otro', %s, TRUE) RETURNING id_cancion
        """, ('spotify:track:' + clave,))
        pista = valor_consulta(cursor)
        cursor.execute("""
            INSERT INTO analisis.artista_cancion (id_cancion, id_artista, orden_credito)
            VALUES (%s, 1, 1)
        """, (pista,))
        cursor.execute("""
            INSERT INTO analisis.dim_album (nombre, spotify_uri, tipo_album)
            VALUES ('Álbum B', %s, 'album')
        """, ('spotify:album:' + clave,))
        cursor.execute("""
            INSERT INTO cache_spotify.peticion (clave, tipo, spotify_id, estado, respuesta, aplicada)
            VALUES (%s, 'track', %s, 'ok', %s::jsonb, TRUE)
        """, ('track:' + clave, clave, json.dumps({'album': {'id': clave, 'album_type': 'album'}})))
        cursor.execute("""
            INSERT INTO analisis.reproduccion (ts, hash_evento, id_cancion, ms_played)
            VALUES (%s, 'sin-tiempo', %s, NULL)
        """, (dia, pista))
        tops, favorito = rankings_albumes(
            cursor, (dia, dia), FILTRO_ARTISTA_SQL, (1,), 1, artista=True)
        assert tops == {'reproducciones': [('Álbum B', 1)], 'tiempo_ms': [('Álbum B', 0)]}
        assert favorito == ('Álbum A', 1, 120000)


@pytest.mark.usefixtures('postgres_personal')
def test_criterios_fichas():
    """Contrasta las fichas y los intervalos con motivos y saltos distintos."""
    with conexdb.gestionar_conexion() as conexion, conexion.cursor() as cursor:
        for hora, ms, fin, salto in [
                ('00:03:10', 10000, 'trackdone', None),
                ('00:04:20.001', 10000, 'trackdone', True),
                ('00:05:00', None, 'fwdbtn', False),
                ('00:05:01', 1000, 'endplay', False)]:
            cursor.execute("""
                INSERT INTO analisis.dim_contexto (reason_end, skipped)
                VALUES (%s, %s) RETURNING id_contexto
            """, (fin, salto))
            cursor.execute("""
                INSERT INTO analisis.reproduccion (ts, hash_evento, id_cancion, id_contexto, ms_played)
                VALUES (%s, %s, 1, %s, %s)
            """, ('2026-01-01 ' + hora, hora, valor_consulta(cursor), ms))
    pista = obtener_estadisticas_cancion(1)
    artista = obtener_estadisticas_artistas(1)
    periodo = obtener_estadisticas_temporales(id_cancion=1)
    ventana = obtener_estadisticas_temporales(id_artista=1)
    grupo = ventana['artista']
    assert grupo['tops']['ranking_canciones'] == artista['tops']['ranking_canciones']
    assert ventana['tops']['canciones_reproducciones'] == [
        fila[:2] for fila in grupo['tops']['ranking_canciones']]
    assert grupo['cobertura_catalogo'] == artista['cobertura_catalogo']
    assert grupo['patrones'] == artista['patrones']
    for campo in ('totales', 'tiempos_ms', 'patrones'):
        assert periodo['cancion_periodo'][campo] == pista[campo]
    assert periodo['totales']['reproducciones'] == 7
    for datos in (pista, periodo, periodo['cancion_periodo'], obtener_estadisticas_album(1)):
        assert datos['patrones']['finalizadas'] == 4
    for datos in (artista, grupo):
        assert datos['patrones']['finalizaciones_totales'] == 4
    # Dos repeticiones del historial base y otra con pausa exacta de 60 s.
    # No cuentan 60,001 s ni los pares donde falta una duración.
    for datos in (pista, periodo['cancion_periodo']):
        assert datos['totales']['veces_en_bucle'] == 3
    for datos in (artista, grupo):
        assert datos['tops']['ranking_canciones'][0][3] == 3
    dia = date(2026, 1, 1)
    acotado = obtener_estadisticas_temporales(dia, dia, id_cancion=1)
    assert acotado['cancion_periodo']['totales']['veces_en_bucle'] == 3
