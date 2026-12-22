"""Prueba la CLI real con operaciones simuladas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import patch
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli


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
