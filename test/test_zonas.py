"""Comprueba las zonas configurables y las opciones de la CLI."""
import pytest

import config.settings as ajustes
from src.backend import cli


def test_zonas_predeterminadas_y_validacion(monkeypatch) -> None:
    """Acepta nombres IANA y rechaza valores inválidos."""
    assert ajustes._zona_configurada('IW_ZONA', 'Europe/Madrid') == 'Europe/Madrid'
    assert ajustes._zona_configurada('IW_ZONA_ORIGEN', 'UTC') == 'UTC'
    monkeypatch.setattr(ajustes, '_obtener_variable', lambda *_: 'America/Bogota')
    assert ajustes._zona_configurada('IW_ZONA', 'Europe/Madrid') == 'America/Bogota'
    monkeypatch.setattr(ajustes, '_obtener_variable', lambda *_: 'zona-inexistente')
    with pytest.raises(ValueError, match='IW_ZONA'):
        ajustes._zona_configurada('IW_ZONA', 'Europe/Madrid')


@pytest.mark.parametrize('comando', [
    ['procesar', 'ejecutar'], ['personales', 'sesiones'], ['identidad', 'perfil'],
])
def test_cli_respeta_zonas_y_sobrescrituras(monkeypatch, comando) -> None:
    """Las opciones explícitas prevalecen sobre los valores del entorno."""
    monkeypatch.setattr(cli.settings, 'ZONA_HORARIA', 'America/Bogota')
    monkeypatch.setattr(cli.settings, 'ZONA_ORIGEN', 'UTC')
    parser = cli.construir_parser()
    predeterminado = parser.parse_args(comando)
    assert (predeterminado.zona, predeterminado.zona_origen) == ('America/Bogota', 'UTC')
    explicito = parser.parse_args(comando + ['--zona', 'Europe/Madrid', '--zona-origen', 'UTC'])
    assert (explicito.zona, explicito.zona_origen) == ('Europe/Madrid', 'UTC')
