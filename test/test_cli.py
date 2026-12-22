"""Prueba la CLI real con operaciones simuladas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import patch
from datetime import date
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli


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
