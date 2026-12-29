"""Prueba la CLI real con operaciones simuladas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import patch
import json
from pathlib import Path
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli
from src.backend.catalogo import almacen, identidades
from src.backend.catalogo.paquetes import verificar_paquete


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


@pytest.mark.parametrize('args', [
    ['artista', '--id', '1'], ['cancion', '--id', '1'],
    ['temporal'], ['buscar', 'artistas', 'Sol'],
])
def test_consultas_trasladadas_a_takechi(args):
    """Las consultas de pantalla ya no son subcomandos ni aparecen en el uso."""
    parser = cli.construir_parser()
    with pytest.raises(SystemExit) as error:
        parser.parse_args(args)
    assert error.value.code == 2
    assert args[0] not in parser.format_usage()


@pytest.mark.parametrize('argumentos', [
    ['general', '--top', '0'],
    ['procesar', 'ejecutar', '--estabilidad', '-1'],
    ['personales', 'rankings', '--limite', '0'],
    ['catalogo', 'ficha', '--id-cancion', '0'],
])
def test_cli_rechaza_limites_invalidos(argumentos):
    """Rechaza identificadores y límites inválidos antes de consultar."""
    with pytest.raises(SystemExit) as error:
        cli.main(argumentos)
    assert error.value.code == 2


#----| Consulta general
def test_cli_general(capsys):
    """Mantiene el límite de la consulta y muestra un resumen breve."""
    datos = {
        'totales': {'reproducciones': 11, 'canciones_distintas': 4,
                    'artistas_distintos': 2, 'albumes_distintos': 3},
        'tiempos_ms': {'total': 65000},
        'tops': {'canciones_tiempo': [('Sol', 5000)], 'artistas_tiempo': [('Luz', 60000)]},
    }
    with patch.object(cli, 'obtener_estadisticas_generales', return_value=datos) as consultar:
        assert cli.main(['general', '--top', '7']) == 0
    consultar.assert_called_once_with(limite_top=7)
    assert capsys.readouterr().out.splitlines() == [
        'Reproducciones 11 · Tiempo 0d 0h 1m 5s', 'Canciones 4 · Artistas 2 · Álbumes 3',
        'Top canciones por tiempo', '  1. Sol · 0d 0h 0m 5s',
        'Top artistas por tiempo', '  1. Luz · 0d 0h 1m 0s',
    ]


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as salida:
        cli.main(['--version'])
    assert salida.value.code == 0
    assert capsys.readouterr().out.strip() == f'InstantWrapped {cli.__version__}'


#----| Transformación y orden del proceso
def test_cli_procesar_ejecutar_usa_ajustes_del_entorno(capsys) -> None:
    """Un solo comando procesa la carpeta y puede actualizar el panel."""
    salida = {'version': 1, 'eventos_insertados': 0, 'dias_actualizados': 0}
    with patch('src.backend.cli.ejecutar_procesamiento', return_value=salida) as procesar:
        with patch('src.backend.cli.obtener_estadisticas_generales',
                   return_value={}) as resumen:
            with patch('src.backend.panel_web.inspeccionar_panel',
                       return_value={'estado': 'listo', 'verificacion': 'comprobada'}):
                assert cli.main(['procesar', 'ejecutar', '--estabilidad', '0',
                                 '--panel']) == 0
    procesar.assert_called_once_with(
        cli.settings.ENTR_DIR, reconstruir=False, estabilidad=0,
        lote=cli.BATCH_DEF, mover_procesados=True,
        carpeta_procesado=cli.settings.PROC_DIR,
    )
    resumen.assert_called_once_with(limite_top=1)
    assert '"eventos_insertados": 0' in capsys.readouterr().out


@pytest.mark.parametrize('comando', [
    'pipeline', 'importar', 'transformar', 'panel generar',
    'procesar ejecutar --zona UTC',
    'procesar ejecutar --zona-origen Europe/Madrid',
])
def test_cli_ya_no_ofrece_flujos_o_zonas_redundantes(comando):
    with pytest.raises(SystemExit) as error:
        cli.main(comando.split())
    assert error.value.code == 2


def test_cli_ejecutar_actualiza_panel_obsoleto() -> None:
    """El atajo regenera el panel solo cuando la copia ya no está vigente."""
    salida = {'version': 1}
    with patch('src.backend.cli.ejecutar_procesamiento', return_value=salida) as procesar:
        with patch('src.backend.cli.obtener_estadisticas_generales',
                   return_value={}) as resumen:
            with patch('src.backend.panel_web.inspeccionar_panel',
                       return_value={'estado': 'obsoleto'}):
                with patch('src.backend.generar_panel.publicar') as publicar:
                    assert cli.main(['procesar', 'ejecutar', '--panel']) == 0
    procesar.assert_called_once()
    resumen.assert_called_once_with(limite_top=1)
    publicar.assert_called_once_with()


#----| Error controlado
def test_cli_error(capsys: pytest.CaptureFixture) -> None:
    """Devuelve un código de error cuando falla la operación."""
    with patch('src.backend.cli.obtener_estadisticas_generales',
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
        assert [llamada.args[0].name for llamada in ejecutar.call_args_list][-4:] == [
            '8_procesamiento_local.sql', '9_identidad_grabacion.sql',
            '10_creditos_artista.sql', '11_tiempo_efectivo.sql']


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


def test_cli_ejecutar_permita_conservar_archivos() -> None:
    with patch('src.backend.cli.ejecutar_procesamiento', return_value={'version': 1}) as procesar:
        assert cli.main(['procesar', 'ejecutar', '--sin-mover']) == 0
    procesar.assert_called_once_with(
        cli.settings.ENTR_DIR, reconstruir=False, estabilidad=10,
        lote=cli.BATCH_DEF, mover_procesados=False,
        carpeta_procesado=cli.settings.PROC_DIR,
    )


def test_cli_ejecutar_actualiza_panel_si_procesa_cambios() -> None:
    salida = {'version': 2, 'eventos_insertados': 1, 'dias_actualizados': 1}
    with patch('src.backend.cli.ejecutar_procesamiento', return_value=salida):
        with patch('src.backend.cli.obtener_estadisticas_generales', return_value={}):
            with patch('src.backend.panel_web.inspeccionar_panel',
                       return_value={'estado': 'listo', 'verificacion': 'comprobada'}):
                with patch('src.backend.generar_panel.publicar') as publicar:
                    assert cli.main(['procesar', 'ejecutar', '--sin-mover', '--panel']) == 0
    publicar.assert_called_once_with()
