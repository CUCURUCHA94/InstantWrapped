"""Prueba la CLI real con operaciones simuladas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import patch
from datetime import date
import json
from pathlib import Path
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli
from src.backend.catalogo import almacen, identidades
from src.backend.catalogo.paquetes import verificar_paquete
from test.helpers import crear_conexion_mock


def test_cli_calidad_y_tiempos(capsys):
    """Presenta el máximo exacto y los tiempos de escucha."""
    with patch.object(cli, 'obtener_diagnostico_calidad', return_value={
            'conteos': {'nulos': 1},
            'maximo': {'tiempo_ms': 888000, 'nombre': 'A', 'uri': 'pista',
                       'album': 'Álbum', 'uri_album_catalogo': None,
                       'duracion_catalogo_ms': None, 'motivo_fin': 'trackdone',
                       'saltada': False, 'similares_mismo_motivo': 2,
                       'revisar': None}}):
        assert cli.main(['calidad']) == 0
    salida = capsys.readouterr().out
    assert '888000 ms' in salida
    assert '0d 0h 14m 48s' in salida


@pytest.mark.parametrize('argumentos', [
    ['temporal', '--desde', '2025-02-02', '--hasta', '2025-02-01'],
    ['temporal', '--granularidad', 'dia'],
    ['temporal', '--id-artista', '1', '--id-cancion', '2'],
])
def test_cli_rechaza_intervalos_invalidos(argumentos):
    """Valida el intervalo antes de consultar."""
    with pytest.raises(SystemExit) as error:
        cli.main(argumentos)
    assert error.value.code == 2


def test_cli_temporal_y_busqueda(capsys):
    """Transmite fechas y paginación a los análisis locales."""
    with patch.object(cli, 'obtener_estadisticas_temporales', return_value={
            'totales': {'reproducciones': 2}, 'tiempos_ms': {'total': 1000},
            'serie_temporal': []}) as temporal:
        assert cli.main(['temporal', '--desde', '2025-01-01',
                         '--id-artista', '3']) == 0
    temporal.assert_called_once_with(desde=date(2025, 1, 1), hasta=None,
                                     granularidad='mes', id_artista=3,
                                     id_cancion=None, limite_top=10)
    with patch.object(cli, 'listar_canciones', return_value={
            'items': [{'id': 1, 'nombre': 'A'}], 'total': 1}) as buscar:
        assert cli.main(['buscar', 'canciones', 'A']) == 0
    buscar.assert_called_once_with('A', 50, 0)
    assert 'Total: 1' in capsys.readouterr().out


@pytest.mark.parametrize('argumentos', [
    ['artista', '--id', '0'], ['cancion', '--id', '-1'],
    ['importar', '--lote', '0'], ['general', '--top', '0'],
    ['buscar', 'artistas', 'A', '--desplazamiento', '-1'],
])
def test_cli_rechaza_limites_invalidos(argumentos):
    """Rechaza identificadores y límites inválidos antes de consultar."""
    with pytest.raises(SystemExit) as error:
        cli.main(argumentos)
    assert error.value.code == 2


#----| Importación con y sin movimiento
@pytest.mark.parametrize('sin_mover', [False, True])
def test_cli_importar(sin_mover: bool, capsys: pytest.CaptureFixture) -> None:
    """Transmite las opciones a la importación real de la CLI."""
    argumentos = ['importar', '--lote', '25']
    if sin_mover:
        argumentos.append('--sin-mover')
    with patch('src.backend.cli.importar_json_entrante', return_value=3) as importar:
        assert cli.main(argumentos) == 0
    importar.assert_called_once_with(mover_procesados=not sin_mover,
                                    tamano_lote=25)
    assert '3' in capsys.readouterr().out


#----| Consulta general
def test_cli_general() -> None:
    """Respeta el límite solicitado al presentar el resumen."""
    with patch('src.backend.cli.imprimir_estadisticas_generales') as imprimir:
        assert cli.main(['general', '--top', '7']) == 0
    imprimir.assert_called_once_with(limite_top=7)


#----| Transformación y orden del proceso
def test_cli_pipeline() -> None:
    """Ejecuta la importación antes de la transformación."""
    with patch('src.backend.cli.importar_json_entrante', return_value=0) as importar:
        with patch('src.backend.cli.ejecutar_archivo_sql') as transformar:
            assert cli.main(['pipeline', '--sin-mover']) == 0
    importar.assert_called_once()
    transformar.assert_called_once_with(cli.settings.SQL_DIR / '3_transformacion.sql')


#----| Error controlado
def test_cli_error(capsys: pytest.CaptureFixture) -> None:
    """Devuelve un código de error cuando falla la operación."""
    with patch('src.backend.cli.imprimir_estadisticas_generales',
               side_effect=ValueError('fallo simulado')):
        assert cli.main(['general']) == 1
    assert 'Error en CLI' in capsys.readouterr().err


#----| Catálogo sin credenciales ni llamadas reales
@pytest.mark.parametrize('fuente, modulo', [
    ('musicbrainz', 'grabaciones'), ('wikidata', 'artistas'),
])
def test_cli_crear_instalar(fuente: str, modulo: str, tmp_path: Path,
                           capsys: pytest.CaptureFixture) -> None:
    origen = cli.settings.BASE_DIR / 'ejemplos/catalogo' / f'{modulo}.jsonl'
    destino = tmp_path / 'prueba.json'
    assert cli.main(['catalogo', 'crear', fuente, str(origen), str(destino),
                     '--modulo', modulo, '--version', '2']) == 0
    assert 'sha256_archivo' in json.loads(capsys.readouterr().out)
    datos = verificar_paquete(destino.read_bytes())
    assert datos['cantidad'] == 1 and datos['fuente'] == fuente
    with patch.object(cli, 'instalar_paquete', return_value={}) as instalar:
        assert cli.main(['catalogo', 'instalar', str(destino)]) == 0
        instalar.assert_called_once_with(destino)


def test_cli_catalogo_local() -> None:
    with patch.object(cli, 'enriquecer_automatico', return_value={}) as lote, \
            patch.object(cli.os, 'getenv', return_value=None):
        assert cli.main(['catalogo', 'enriquecer', '--id-artista', '5']) == 0
        lote.assert_called_once_with(100, None, None, False, 5, False,
                                     cli._progreso_catalogo)
    with patch.object(cli, 'consultar_cancion', return_value={}) as ficha:
        assert cli.main(['catalogo', 'ficha', '--id-cancion', '7']) == 0
        ficha.assert_called_once_with(7)
    with patch.object(cli, 'ejecutar_archivo_sql') as ejecutar:
        assert cli.main(['init-db']) == 0
        assert [llamada.args[0].name for llamada in ejecutar.call_args_list][-3:] == [
            '8_procesamiento_local.sql', '9_identidad_grabacion.sql',
            '10_creditos_artista.sql']


def test_cli_exportacion_de_enriquecimiento(capsys) -> None:
    with patch.object(cli, 'exportar_cache', return_value=Path('data/cache.jsonl')):
        assert cli.main(['spotify-cache', 'exportar']) == 0
    assert 'cache.jsonl' in capsys.readouterr().out
    with patch.object(cli, 'importar_cache', return_value=3) as importar, \
            patch.object(cli, 'aplicar_cache', return_value=2) as aplicar:
        assert cli.main(['spotify-cache', 'importar', 'data/cache.jsonl']) == 0
    importar.assert_called_once()
    aplicar.assert_called_once_with()
    assert '"respuestas_aplicadas": 2' in capsys.readouterr().out


def test_cli_catalogo_pausa_y_error(capsys: pytest.CaptureFixture) -> None:
    args = ['catalogo', 'obtener', 'wikidata', 'Q1', '--contacto',
            'https://example.org/contacto', '--supervisar']
    with patch.object(cli, 'obtener_entidad', return_value={'estado': 'pausa'}):
        assert cli.main(args) == 3
    with patch.object(cli, 'obtener_entidad', side_effect=ValueError('privado')):
        assert cli.main(args) == 1
    assert 'privado' not in capsys.readouterr().err


@pytest.mark.parametrize('args', [
    ['ficha'], ['ficha', '--id-cancion', '0'], ['enriquecer', '--limite', '-1'],
    ['obtener', 'musicbrainz', 'mbid'], ['descargar', 'https://example.org'],
])
def test_cli_catalogo_argumentos(args: list) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(['catalogo', *args])
    assert error.value.code == 2


def test_catalogo_de_archivo_a_ficha(tmp_path: Path,
                                     capsys: pytest.CaptureFixture) -> None:
    """Conecta las tres fases con filas sintéticas y sin sustituir la CLI."""
    origen = cli.settings.BASE_DIR / 'ejemplos/catalogo/grabaciones.jsonl'
    destino = tmp_path / 'musica.json'
    assert cli.main(['catalogo', 'crear', 'musicbrainz', str(origen),
                     str(destino), '--modulo', 'demo', '--version', '1']) == 0
    instalacion = crear_conexion_mock([(True,), None, (1,), (1,)], [])
    with patch.object(almacen, 'gestionar_conexion', return_value=instalacion), \
            patch.object(almacen, 'execute_values') as insertar:
        assert cli.main(['catalogo', 'instalar', str(destino)]) == 0
        registro = next(insertar.call_args.args[2])[3].adapted
    lote = [(7, 'Eco', 'Sol', 2, None, registro)]
    proceso = crear_conexion_mock([(True,), (1,)], [lote])
    with patch.object(identidades, 'gestionar_conexion', return_value=proceso), \
            patch.object(identidades, 'execute_values') as guardar, \
            patch.object(cli, 'enriquecer_automatico',
                         side_effect=lambda *args: identidades.enriquecer()):
        assert cli.main(['catalogo', 'enriquecer']) == 0
        fila = guardar.call_args.args[2][0]
    clave, revision, nivel, estado, confianza, candidatos, mbid, edicion = fila
    assert mbid == registro['mbid'] and clave == 7
    vinculo = (estado, confianza, nivel, candidatos, mbid, edicion,
               '2026-01-01', revision, True)
    campos = [(mbid, mbid, 'titulo', registro['titulo'], 'musicbrainz',
               'demo', 1, 'CC0-1.0', '2026-01-01', 1.0, 'observado')]
    consulta = crear_conexion_mock([vinculo], [campos])
    capsys.readouterr()
    with patch.object(identidades, 'gestionar_conexion', return_value=consulta):
        assert cli.main(['catalogo', 'ficha', '--id-cancion', '7']) == 0
    ficha = json.loads(capsys.readouterr().out)
    assert ficha['estado'] == 'probable'
    assert ficha['edicion'] == registro['ediciones'][0]['mbid']
    assert ficha['metadatos'][0]['valor'] == 'Luz'
    assert ficha['metadatos'][0]['licencia'] == 'CC0-1.0'


def test_fecha_invalida_muestra_error_claro(capsys):
    """Un 29 de febrero inválido se rechaza antes de consultar la base."""
    with pytest.raises(SystemExit) as error:
        cli.main(['identidad', 'capsula', '--fecha', '2026-02-29'])
    assert error.value.code == 2
    assert 'Fecha inválida' in capsys.readouterr().err
    assert cli._fecha_iso('2028-02-29').day == 29
