"""Verifica v1.6 en una base PostgreSQL vacía y desechable"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from contextlib import closing
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re

import psycopg2
from psycopg2.extensions import parse_dsn
import pytest
from fastapi.testclient import TestClient

from src.backend import api, conexdb, portabilidad, procesamiento, seguridad_api
from src.backend import contratos_api

pytestmark = pytest.mark.ejecucion_real
RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(name='base_v16')
def _base_v16(monkeypatch):
    """Exige una base local vacía creada para esta prueba."""
    dsn = os.environ.get('INSTANTWRAPPED_TEST_PG_DSN')
    if not dsn:
        pytest.skip('Falta una base local desechable')
    opciones = parse_dsn(dsn)
    if (set(opciones) - {'host', 'port', 'dbname', 'user', 'password'}
            or opciones.get('host') != '127.0.0.1' or not opciones.get('port')
            or not re.fullmatch(r'instantwrapped_test_[a-z0-9_]+', opciones.get('dbname', ''))):
        pytest.fail('El DSN debe identificar una base local de pruebas explícita')
    with closing(psycopg2.connect(dsn, connect_timeout=3)) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT nspname FROM pg_namespace
                WHERE nspname IN ('raw', 'analisis', 'catalogo', 'procesamiento')
            """)
            if cursor.fetchall():
                pytest.fail('La base de pruebas ya contiene esquemas del proyecto')
            for archivo in ('1_raw.sql', '2_analisis.sql', '4_spotify_cache.sql',
                            '8_procesamiento_local.sql', '9_identidad_grabacion.sql',
                            '10_creditos_artista.sql'):
                cursor.execute((RAIZ / 'sql' / archivo).read_text(encoding='utf-8'))
        conexion.commit()
    monkeypatch.setattr(conexdb, 'crear_conexion', lambda: psycopg2.connect(dsn, connect_timeout=3))
    return dsn


def _evento(instante, letra='A', privado=False):
    """Crea una escucha con datos exclusivamente sintéticos."""
    return {'ts': instante, 'ms_played': 60000, 'platform': 'web',
            'spotify_track_uri': 'spotify:track:' + letra * 22,
            'master_metadata_track_name': 'Pista ' + letra,
            'master_metadata_album_artist_name': 'Artista ' + letra,
            'master_metadata_album_album_name': 'Álbum A', 'incognito_mode': privado}


def _guardar(ruta, eventos):
    """Escribe un archivo ficticio de entrada."""
    ruta.write_text(json.dumps(eventos), encoding='utf-8')


def _contrastar_carga(entrada, ejecutar):
    """Compara días incrementales con una referencia independiente."""
    inicio = datetime(2026, 3, 26, tzinfo=timezone.utc)
    instantes = [inicio + timedelta(minutes=i * 3 + (i // 3) * 11) for i in range(1500)]
    eventos = [_evento(t.isoformat(), chr(65 + i % 26)) for i, t in enumerate(instantes)]
    _guardar(entrada / 'carga_impar.json', eventos[1::2])
    ejecutar()
    _guardar(entrada / 'carga_par_tardia.json', eventos[::2])
    ejecutar()
    referencia = defaultdict(lambda: [0, 0, 0])
    anterior = None
    for instante in instantes:
        dia = referencia[instante.date()]
        dia[0] += 1
        dia[1] += 60000
        if anterior is None or (instante - anterior).total_seconds() * 1000 - 60000 > 300000:
            dia[2] += 1
        anterior = instante
    publicados = procesamiento.resumen_publicado(desde=inicio.date())['dias']
    assert {d['fecha']: [d['reproducciones'], d['tiempo_ms'], d['sesiones_iniciadas']]
            for d in publicados} == dict(referencia)


def _contrastar_api(monkeypatch):
    """Valida las siete rutas contra las consultas SQL reales."""
    token = 'token-sintetico-v16'
    permisos = {hashlib.sha256(token.encode()).hexdigest(): seguridad_api.PERMISOS_API}
    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', permisos)
    cliente = TestClient(api.app)
    cabecera = {'Authorization': 'Bearer ' + token}
    assert cliente.get('/api/v1/analisis/general').status_code == 401
    rutas = [
        ('/health', None),
        ('/analisis/general', contratos_api.ResumenGeneral),
        ('/analisis/temporal', contratos_api.ResumenTemporal),
        ('/artistas', contratos_api.PaginaArtistas),
        ('/canciones', contratos_api.PaginaCanciones),
        ('/artistas/1/estadisticas', contratos_api.EstadisticasArtista),
        ('/canciones/1/estadisticas', contratos_api.EstadisticasCancion),
    ]
    for ruta, modelo in rutas:
        respuesta = cliente.get('/api/v1' + ruta, headers=cabecera)
        assert respuesta.status_code == 200, ruta
        if modelo:
            modelo.model_validate(respuesta.json())


def test_publicacion_incremental_y_exportacion(base_v16, tmp_path, monkeypatch) -> None:
    """Contrasta reintentos, sesiones adyacentes y exportación con una reconstrucción."""
    entrada = tmp_path / 'entrada'
    entrada.mkdir()
    _guardar(entrada / 'primero.json', [_evento('2026-01-01T23:59:00Z'),
                                       _evento('2026-01-02T00:07:00Z', 'B')])
    (entrada / 'parcial.json').write_text('[', encoding='utf-8')

    def ejecutar(**opciones):
        """Ejecuta una pasada con zona y estabilidad controladas."""
        return procesamiento.ejecutar_procesamiento(entrada, zona='UTC', estabilidad=0, **opciones)

    inicial = ejecutar()
    assert inicial['version'] == 1 and inicial['archivos_invalidos'] == 1
    assert inicial['eventos_insertados'] == 2
    with monkeypatch.context() as cambios:
        cambios.setattr(procesamiento, '_crear_fuente',
                        lambda *_: pytest.fail('Una pasada vacía no debe reconstruir la fuente'))
        assert ejecutar()['dias_actualizados'] == 0
    dias = procesamiento.resumen_publicado()['dias']
    assert [d['sesiones_iniciadas'] for d in dias] == [1, 1]
    assert [d['fecha'] for d in dias] == [date(2026, 1, 1), date(2026, 1, 2)]

    _guardar(entrada / 'tardio.json', [_evento('2026-01-02T00:03:00Z', 'C')])
    with monkeypatch.context() as cambios:
        cambios.setattr(procesamiento, 'publicar', lambda *_: (_ for _ in ()).throw(RuntimeError()))
        with pytest.raises(RuntimeError):
            ejecutar()
    assert procesamiento.resumen_publicado()['dias'] == dias
    assert procesamiento.estado_procesamiento()['archivos']['error'] >= 1
    reanudado = ejecutar()
    assert reanudado['version'] == 2 and reanudado['eventos_insertados'] == 0
    assert reanudado['dias_actualizados'] == 1
    nuevos = procesamiento.resumen_publicado()['dias']
    assert [d['sesiones_iniciadas'] for d in nuevos] == [1, 0]
    assert sum(d['reproducciones'] for d in nuevos) == 3

    _guardar(entrada / 'parcial.json', [_evento('2026-01-03T10:00:00Z', privado=True)])
    assert ejecutar()['version'] == 3
    vista = portabilidad.exportar_portatil(vista_previa=True)
    assert vista['contenido']['resumen']['reproducciones'] == 3
    assert 'eventos' not in vista['contenido']
    salida = tmp_path / 'completo.json'
    portabilidad.exportar_portatil('completo', incluir_incognito=True,
                                  incluir_plataformas=True, salida=salida)
    datos = json.loads(salida.read_text(encoding='utf-8'))
    assert len(datos['eventos']) == 4 and datos['eventos'][-1]['incognito'] is True
    assert set(datos['eventos'][0]) == {
        'instante', 'cancion', 'artista', 'ms', 'plataforma', 'incognito',
    }
    assert 'spotify:track:' not in salida.read_text(encoding='utf-8')
    with pytest.raises(FileExistsError):
        portabilidad.exportar_portatil('completo', salida=salida)
    corregido = _evento('2026-01-01T23:59:00Z', privado=True)
    corregido['master_metadata_track_name'] = 'Pista corregida'
    _guardar(entrada / 'correccion.json', [corregido])
    with monkeypatch.context() as cambios:
        cambios.setattr(procesamiento, 'publicar', lambda *_: (_ for _ in ()).throw(RuntimeError()))
        with pytest.raises(RuntimeError):
            ejecutar()
    with pytest.raises(ValueError, match='correcciones'):
        portabilidad.exportar_portatil(vista_previa=True)
    correccion = ejecutar()
    assert correccion['version'] == 4 and correccion['eventos_insertados'] == 0
    vista = portabilidad.exportar_portatil(vista_previa=True)
    assert vista['contenido']['resumen']['reproducciones'] == 2
    _guardar(entrada / 'antiguo.json', [_evento('2026-01-01T23:59:00Z')])
    ejecutar()
    vista = portabilidad.exportar_portatil(vista_previa=True)
    assert vista['contenido']['resumen']['reproducciones'] == 2
    antes = procesamiento.resumen_publicado()['dias']
    assert ejecutar(reconstruir=True)['version'] == 5
    assert procesamiento.resumen_publicado()['dias'] == antes
    with pytest.raises(ValueError):
        procesamiento.ejecutar_procesamiento(entrada, zona='Europe/Madrid', estabilidad=0)
    assert procesamiento.resumen_publicado()['dias'] == antes
    assert len(list(entrada.glob('*.json'))) == 5
    _contrastar_carga(entrada, ejecutar)
    _contrastar_api(monkeypatch)

    with closing(psycopg2.connect(base_v16)) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_lock(184721, 160)')
        with pytest.raises(ValueError, match='activo'):
            procesamiento.ejecutar_procesamiento(tmp_path, estabilidad=0)
    with conexdb.consulta_api_solo_lectura(1234):
        with conexdb.gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute('SHOW transaction_read_only')
                assert cursor.fetchone()[0] == 'on'
                cursor.execute('SHOW statement_timeout')
                assert cursor.fetchone()[0] == '1234ms'


def test_ejecutar_mueve_archivo_publicado(base_v16, tmp_path) -> None:
    entrada = tmp_path / 'entrada'
    destino = tmp_path / 'procesado'
    entrada.mkdir()
    origen = entrada / 'historial.json'
    _guardar(origen, [_evento('2026-04-01T10:00:00Z')])

    resultado = procesamiento.ejecutar_procesamiento(
        entrada, zona='UTC', estabilidad=0, mover_procesados=True,
        carpeta_procesado=destino,
    )

    assert resultado['eventos_insertados'] == 1
    assert not origen.exists()
    assert (destino / origen.name).is_file()
    repetido = procesamiento.ejecutar_procesamiento(
        entrada, zona='UTC', estabilidad=0, mover_procesados=True,
        carpeta_procesado=destino,
    )
    assert repetido['eventos_insertados'] == 0
