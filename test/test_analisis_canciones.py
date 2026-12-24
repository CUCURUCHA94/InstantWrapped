"""Se encarga de los test de analisis por cancion"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import MagicMock, patch
#--| Mis imports
from src.backend.analisis.canciones import obtener_estadisticas_cancion


#----| Auxiliar para construir un cursor mockeado con secuencia de fetchone/fetchall
def _crear_conexion_mock(fetchone_resultados: list[object],
                            fetchall_resultados: list[object]) -> MagicMock:
    """Crea un mock de gestionar_conexion con respuestas predefinidas.

    Args:
        fetchone_resultados: Valores que devolvera cursor.fetchone() en orden.
        fetchall_resultados: Valores que devolvera cursor.fetchall() en orden.

    Returns:
        Context manager simulando gestionar_conexion().
    """
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = fetchone_resultados
    mock_cursor.fetchall.side_effect = fetchall_resultados

    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    return mock_ctx


#----| Test de estadisticas por cancion con datos poblados
@patch('src.backend.analisis.canciones.gestionar_conexion')
def test_obtener_estadisticas_cancion_con_datos(
        mock_conexion: MagicMock) -> None:
    """Verifica estructura del diccionario y calculos derivados."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[
            (1, 'Cancion Ejemplo', 200000, False, 3, 'Artista Principal',
             'Album Ejemplo', 1, False),
            (10, 1800000, 180000.0, 200000, 30000, 4, '2026-01-01 10:00:00',
             '2026-01-05 20:00:00'),
            (2026, 1, 'Enero', 6, 1100000),
            (3, ),
            (2, ),
            (1, 8, 0),
        ],
        fetchall_resultados=[
            [(10, 'Artista Principal', 0), (11, 'Artista Colaborador', 1)],
            [(5, 'Album Ejemplo', 'album', '2025-11-01')],
        ],
    )

    resultado = obtener_estadisticas_cancion(1)

    assert set(resultado.keys()) == {
        'cancion', 'artistas', 'album', 'totales', 'tiempos_ms',
        'mes_mas_escuchado', 'patrones'
    }
    assert resultado['cancion']['id'] == 1
    assert resultado['cancion']['nombre'] == 'Cancion Ejemplo'
    assert resultado['cancion']['identidad']['publicaciones_equivalentes'] == 1
    assert resultado['artistas']['total_artistas'] == 2
    assert resultado['album']['pertenece_a_album'] is True
    assert resultado['totales']['reproducciones'] == 10
    assert resultado['totales']['dias_distintos'] == 4
    assert resultado['totales']['media_diaria_reproducciones'] == 2.5
    assert resultado['totales']['racha_maxima_dias'] == 3
    assert resultado['totales']['veces_en_bucle'] == 2
    assert resultado['tiempos_ms']['media_diaria'] == 450000.0
    assert resultado['mes_mas_escuchado']['nombre_mes'] == 'Enero'
    assert resultado['patrones']['tasa_saltos'] == 10.0
    assert resultado['patrones']['tasa_finalizacion'] == 80.0


#----| Test cuando la cancion no existe en la base de datos
@patch('src.backend.analisis.canciones.gestionar_conexion')
def test_obtener_estadisticas_cancion_no_encontrada(
        mock_conexion: MagicMock) -> None:
    """Verifica que devuelve un diccionario vacio si el ID no existe."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[None],
        fetchall_resultados=[],
    )

    resultado = obtener_estadisticas_cancion(999)
    assert not resultado
