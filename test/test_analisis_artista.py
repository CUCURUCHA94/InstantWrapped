"""Se encarga de los test de analisis por artista"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from unittest.mock import MagicMock, patch
from src.backend.analisis.artistas import (
    _obtener_top_canciones_artista,
    obtener_estadisticas_artistas,
)


#----| Auxiliar para construir un cursor mockeado con secuencia de fetchone/fetchall
def _crear_conexion_mock(fetchone_resultados: list[object],
                            fetchall_resultados: list[object]) -> MagicMock:
    """Crea un mock de gestionar_conexion con respuestas predefinidas.

    Args:
        fetchone_resultados (list[object]): Valores que devolverá cursor.fetchone() en orden.
        fetchall_resultados (list[object]): Valores que devolverá cursor.fetchall() en orden.
    Returns:
        MagicMock: Context manager simulando gestionar_conexion().
    """
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = fetchone_resultados
    mock_cursor.fetchall.side_effect = fetchall_resultados

    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    return mock_ctx


#----| Test de estadísticas por artista con datos poblados
@patch('src.backend.analisis.artistas.gestionar_conexion')
def test_obtener_estadisticas_artistas_con_datos(
        mock_conexion: MagicMock) -> None:
    """Verifica la estructura del diccionario y los cálculos derivados para un artista."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[
            ('art_1', 'Artista Ejemplo'),
            (100, 10000000),             # Globales: 100 rep, 10.000.000 ms
            (10, 1000000, 100000.0, 200000, 50000, 4), # Artista: rep, ms total, avg, max, min
            (5, 4, 1),                   # Canciones: distintas, principales, colabs
            ('c_1', 'Cancion Top', 6, 600000), # Cancion top: id, nombre, rep, ms
            ('al_1', 'Album Top', 8, 800000),  # Album top: id, nombre, rep, ms
            (2, 7, 0),                   # Patrones: saltos, finalizadas, incognito
            (10, 8, 5, 4),               # Cobertura: cat_tot, cat_principal, esc_tot, esc_principal
        ],
        fetchall_resultados=[
            [('Cancion Top', 6, 600000, 2, 1),
             ('Cancion B', 4, 400000, 1, 0)],
        ],
    )

    resultado = obtener_estadisticas_artistas(1, limite_top=2)

    assert set(resultado.keys()) == {
        'artista', 'totales', 'tiempos_ms', 'tops', 'patrones', 'cobertura_catalogo', 'actividad'
    }
    assert resultado['artista'] == {'id': 1, 'nombre': 'Artista Ejemplo'}
    assert resultado['totales'] == {
        'reproducciones': 10,
        'porcentaje_escucha_reproducciones': 10.0,
        'porcentaje_escucha_tiempo': 10.0,
        'canciones_distintas': 5,
        'canciones_principales': 4,
        'colaboraciones': 1,
        'ratio_repeticion': 2.0
    }
    assert resultado['actividad'] == {'dias_activos': 4, 'media_diaria_ms': 250000.0}
    assert resultado['tiempos_ms']['total'] == 1000000
    assert resultado['tops']['cancion_mas_escuchada']['nombre'] == 'Cancion Top'
    assert resultado['tops']['cancion_mas_escuchada']['dominacion_porcentaje'] == 60.0
    assert resultado['patrones']['tasa_saltos'] == 20.0
    assert resultado['patrones']['tasa_finalizacion'] == 70.0
    assert resultado['cobertura_catalogo']['porcentaje_cobertura_total'] == 50.0
    assert resultado['cobertura_catalogo']['porcentaje_cobertura_principal'] == 50.0
    assert resultado['tops']['ranking_canciones'][0] == (
        'Cancion Top', 6, 600000, 2, 1)


#----| Test cuando el artista no existe en la base de datos
@patch('src.backend.analisis.artistas.gestionar_conexion')
def test_obtener_estadisticas_artistas_no_encontrado(
        mock_conexion: MagicMock) -> None:
    """Verifica que devuelve un diccionario vacío si el ID del artista no existe."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[None],
        fetchall_resultados=[],
    )

    resultado = obtener_estadisticas_artistas(1)
    assert not resultado


def test_ranking_artista_incluye_reproducciones_bucles_y_saltos() -> None:
    """Calcula conteos base de bucles y saltos por canción."""
    cursor = MagicMock()
    cursor.fetchall.return_value = [('Cancion Top', 6, 600000, 2, 1)]

    resultado = _obtener_top_canciones_artista(cursor, 4, 5)

    consulta, parametros = cursor.execute.call_args.args
    assert 'LAG(COALESCE(vi.id_cancion_identidad, r.id_cancion))' in consulta
    assert 'ra.skipped IS TRUE' in consulta
    assert parametros == (4, 5)
    assert resultado == [('Cancion Top', 6, 600000, 2, 1)]
