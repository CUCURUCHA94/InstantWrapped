"""Prueba ventanas inclusivas, cambios desde cero y cobertura histórica."""
from datetime import date
from unittest.mock import MagicMock, patch

from src.backend.analisis.tendencias import obtener_tendencias_historicas
from test.helpers import crear_conexion_mock


@patch('src.backend.analisis.tendencias.gestionar_conexion')
def test_compara_ventanas_inclusivas_y_conserva_cambios_desde_cero(
        mock_conexion: MagicMock) -> None:
    """Ordena subidas y bajadas por magnitud con desempate estable por ID."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(date(2024, 12, 22), date(2026, 11, 20))],
        fetchall_resultados=[[
            ('artistas', 8, 'Subida', 50, 0),
            ('artistas', 4, 'Bajada', 1, 21),
            ('artistas', 2, 'Empate', 20, 0),
            ('artistas', 3, 'Cero', 0, 7),
            ('canciones', 1, 'Otro tipo', 40, 0),
        ]],
    )
    resultado = obtener_tendencias_historicas('artistas', 7, date(2026, 3, 1))
    assert resultado['periodo_actual'] == {
        'desde': date(2026, 2, 23), 'hasta': date(2026, 3, 1)}
    assert resultado['periodo_anterior'] == {
        'desde': date(2026, 2, 16), 'hasta': date(2026, 2, 22)}
    assert resultado['subidas'] == [
        {'nombre': 'Subida', 'antes': 0, 'despues': 50, 'variacion': 50},
        {'nombre': 'Empate', 'antes': 0, 'despues': 20, 'variacion': 20},
    ]
    assert resultado['bajadas'] == [
        {'nombre': 'Bajada', 'antes': 21, 'despues': 1, 'variacion': -20},
        {'nombre': 'Cero', 'antes': 7, 'despues': 0, 'variacion': -7},
    ]
    cursor = mock_conexion.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    assert cursor.execute.call_count == 2
    sql = cursor.execute.call_args_list[1].args[0]
    assert 'ps_album.aplicada IS TRUE' in sql and 'COUNT(*) FILTER' in sql


@patch('src.backend.analisis.tendencias.gestionar_conexion')
def test_historial_insuficiente_no_devuelve_cambios(
        mock_conexion: MagicMock) -> None:
    """No muestra una comparación parcial cuando falta el inicio anterior."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(date(2026, 1, 5), date(2026, 2, 1))],
        fetchall_resultados=[],
    )
    resultado = obtener_tendencias_historicas('albumes', 30, date(2026, 2, 1))
    assert resultado['cobertura']['completa'] is False
    assert resultado['subidas'] == resultado['bajadas'] == []
    cursor = mock_conexion.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    assert cursor.execute.call_count == 1


@patch('src.backend.analisis.tendencias.gestionar_conexion')
def test_compara_tiempo_sumando_ms_played(
        mock_conexion: MagicMock) -> None:
    """La medida de tiempo compara la duración agregada de cada entidad."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(date(2024, 12, 22), date(2026, 11, 20))],
        fetchall_resultados=[[
            ('artistas', 8, 'Subida', 3_600_000, 900_000),
            ('artistas', 4, 'Bajada', 600_000, 1_800_000),
        ]],
    )
    resultado = obtener_tendencias_historicas(
        'artistas', 7, date(2026, 3, 1), metrica='tiempo')
    assert resultado['subidas'] == [
        {'nombre': 'Subida', 'antes': 900_000, 'despues': 3_600_000,
         'variacion': 2_700_000},
    ]
    assert resultado['bajadas'] == [
        {'nombre': 'Bajada', 'antes': 1_800_000, 'despues': 600_000,
         'variacion': -1_200_000},
    ]
    cursor = mock_conexion.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    assert 'SUM(ms_played)' in cursor.execute.call_args_list[1].args[0]


def test_rechaza_categoria_duracion_y_limite_invalidos() -> None:
    """La consulta solo admite las tres categorías y cuatro ventanas aprobadas."""
    for categoria, dias, limite, metrica in (
            ('generos', 7, 5, 'reproducciones'), ('artistas', 14, 5, 'reproducciones'),
            ('albumes', 30, 0, 'reproducciones'), ('artistas', 7, 5, 'duracion')):
        try:
            obtener_tendencias_historicas(
                categoria, dias, date(2026, 2, 1), limite, metrica)
        except ValueError:
            continue
        raise AssertionError('Se aceptó un filtro inválido.')
