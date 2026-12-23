"""Comprueba las consultas personales en una base PostgreSQL vacía de pruebas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import re

import psycopg2
from psycopg2.extensions import parse_dsn
import pytest

from src.backend import conexdb
from src.backend.analisis.personales import BLOQUES, obtener_estadisticas_personales
from src.backend.analisis.perfil_personal import OpcionesIdentidad, ejecutar_identidad

pytestmark = pytest.mark.ejecucion_real
RAIZ = Path(__file__).resolve().parents[1]
GRABACION = '20000000-0000-4000-8000-000000000001'
ARTISTA = '30000000-0000-4000-8000-000000000001'
EDICION = '10000000-0000-4000-8000-000000000001'


@pytest.fixture
def postgres_personal(monkeypatch):
    """Exige una base local vacía creada expresamente para esta prueba."""
    dsn = os.environ.get('INSTANTWRAPPED_TEST_PG_DSN')
    if not dsn:
        pytest.skip('Falta una base local desechable de pruebas')
    opciones = parse_dsn(dsn)
    if (set(opciones) - {'host', 'port', 'dbname', 'user', 'password'}
            or opciones.get('host') != '127.0.0.1' or not opciones.get('port')
            or not re.fullmatch(r'instantwrapped_test_[a-z0-9_]+',
                                opciones.get('dbname', ''))):
        pytest.fail('El DSN debe identificar una base local de pruebas explícita')
    with closing(psycopg2.connect(dsn, connect_timeout=3)) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT nspname FROM pg_namespace
                WHERE nspname IN ('raw', 'analisis', 'catalogo')
            """)
            if cursor.fetchall():
                pytest.fail('La base de pruebas ya contiene esquemas del proyecto')
            for nombre in ('1_raw.sql', '2_analisis.sql',
                           '6_catalogo_abierto.sql', '7_catalogo_trabajos.sql'):
                cursor.execute((RAIZ / 'sql' / nombre).read_text(encoding='utf-8'))
            cursor.execute("""
                INSERT INTO analisis.dim_cancion (uri_original, nombre, artista_principal)
                VALUES ('spotify:track:AAAAAAAAAAAAAAAAAAAAAA', 'Pista A', 'Artista A')
                RETURNING id_cancion
            """)
            cancion = cursor.fetchone()[0]
            cursor.execute("""
                INSERT INTO analisis.dim_artista (nombre) VALUES ('Artista A')
                RETURNING id_artista
            """)
            artista = cursor.fetchone()[0]
            cursor.execute('INSERT INTO analisis.artista_cancion VALUES (%s, %s)',
                           (cancion, artista))
            cursor.execute("""
                INSERT INTO analisis.dim_contexto (platform, skipped, reason_end)
                VALUES ('web', FALSE, 'trackdone') RETURNING id_contexto
            """)
            contexto = cursor.fetchone()[0]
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
            paquete = cursor.fetchone()[0]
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
                huella = cursor.fetchone()[0]
                cursor.execute("""
                    INSERT INTO analisis.reproduccion
                        (ts, hash_evento, id_cancion, id_contexto, ms_played)
                    VALUES (%s::timestamptz AT TIME ZONE 'UTC', %s, %s, %s, %s)
                """, (instante, huella, cancion, contexto, ms))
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
