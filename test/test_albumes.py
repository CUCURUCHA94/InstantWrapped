"""Verifica álbumes confirmados y agregados históricos sintéticos."""
from datetime import datetime
from unittest.mock import MagicMock, patch

from src.backend.analisis.albumes import obtener_estadisticas_album
from src.backend.analisis.catalogos import listar_albumes
from src.backend.analisis.temporal import _filtro_reproducciones
from test.helpers import crear_conexion_mock


@patch('src.backend.analisis.catalogos.gestionar_conexion')
def test_listar_albumes_paginados_y_confirmados(mock_conexion: MagicMock) -> None:
    """Devuelve etiquetas para homónimos mediante dos consultas de catálogo."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(2,)],
        fetchall_resultados=[[(8, 'Álbum A', 'album', '2020-01-02', ['Artista A'])]],
    )
    resultado = listar_albumes(busqueda='Álbum', limite=1, desplazamiento=1)
    assert resultado == {
        'items': [{'id': 8, 'nombre': 'Álbum A', 'tipo': 'album',
                   'fecha_lanzamiento': '2020-01-02', 'artistas': ['Artista A'],
                   'desambiguacion': 'Artista A · album · 2020-01-02'}],
        'total': 2, 'limite': 1, 'desplazamiento': 1,
    }
    cursor = mock_conexion.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    assert cursor.execute.call_count == 2
    assert 'ps_album.aplicada IS TRUE' in cursor.execute.call_args_list[0].args[0]
    assert cursor.execute.call_args_list[0].args[1] == ('%Álbum%',)


def test_filtro_album_usa_relacion_spotify_confirmada() -> None:
    """El filtro temporal del álbum no usa los nombres históricos ambiguos."""
    sql, parametros = _filtro_reproducciones((None, None, 42))
    assert 'al.id_album = %s' in sql
    assert 'ps_album.aplicada IS TRUE' in sql
    assert parametros == (42,)


@patch('src.backend.analisis.albumes.gestionar_conexion')
def test_estadisticas_album_agregan_historial_sin_creditos_duplicados(
        mock_conexion: MagicMock) -> None:
    """Calcula totales, mes, patrones y canciones de un álbum sintético."""
    primera = datetime(2020, 1, 2, 10, 0)
    ultima = datetime(2025, 1, 2, 10, 0)
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[
            (42, 'Álbum A', 'album', '2020-01-01'),
            (9, 3, 5, 900000, 100000, 200000, 50000, primera, ultima, 4),
            ('2024-12', 3, 500000),
            (2, 5, 1),
        ],
        fetchall_resultados=[
            [('Artista A',), ('Artista B',)],
            [('Canción A', 5, 500000), ('Canción B', 4, 400000)],
        ],
    )
    resultado = obtener_estadisticas_album(42)
    assert resultado['album'] == {
        'id': 42, 'nombre': 'Álbum A', 'tipo': 'album',
        'fecha_lanzamiento': '2020-01-01', 'artistas': ['Artista A', 'Artista B'],
    }
    assert resultado['totales']['reproducciones'] == 9
    assert resultado['totales']['artistas_distintos'] == 4
    assert resultado['tiempos_ms']['total'] == 900000
    assert resultado['mes_mas_escuchado']['periodo'] == '2024-12'
    assert resultado['tops']['canciones'][0] == ('Canción A', 5, 500000)
    cursor = mock_conexion.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    assert cursor.execute.call_count == 6
    assert all(42 in call.args[1] for call in cursor.execute.call_args_list)
