"""Verifica las respuestas de la API con consultas y filas simuladas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime
from unittest.mock import patch
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock, cursor_mock
#--| Terceros
from fastapi.testclient import TestClient
#--| Mis imports
from src.backend.api import app
from src.backend.contratos_api import (
    EstadisticasAlbum, EstadisticasArtista, EstadisticasCancion, PaginaAlbumes,
    PaginaArtistas, PaginaCanciones,
    ResumenGeneral, ResumenTemporal,
)

cliente = TestClient(app)


#----| Disponibilidad
def test_contrato_health() -> None:
    """Conserva el estado de salud y el error de disponibilidad."""
    with patch('src.backend.api.verificar_conexion', side_effect=[True, False]):
        assert cliente.get('/api/v1/health').json() == {'status': 'ok'}
        respuesta = cliente.get('/api/v1/health')
    assert respuesta.status_code == 503
    assert respuesta.json() == {'detail': 'La base de datos no esta disponible.'}


#----| Resumen general
def test_contrato_general() -> None:
    """Conserva unidades, orden de rankings y parámetros del resumen."""
    conexion = crear_conexion_mock(
        [(4, 2, 400000, 100000.0, 100000, 100000), (2,), (1,),
         (10, 'lunes', 'enero', 1, 3)],
        [[(1, 'B', 3, 300000, 1, 1), (2, 'A', 1, 100000, 2, 2)],
         [(1, 'X', 4, 400000)], [('web', 4, 2, 0, 4, 0)]])
    with patch('src.backend.analisis.general.gestionar_conexion',
               return_value=conexion):
        respuesta = cliente.get('/api/v1/analisis/general?limite_top=2')
    datos = respuesta.json()
    ResumenGeneral.model_validate(datos)
    assert respuesta.status_code == 200
    assert datos['totales']['porcentaje_bucle'] == 50.0
    assert datos['tiempos_ms']['total'] == 400000
    assert datos['tops']['canciones_tiempo'] == [['B', 300000], ['A', 100000]]
    cursor = cursor_mock(conexion)
    assert (2,) in [llamada.args[1] for llamada in cursor.execute.call_args_list
                    if len(llamada.args) > 1]


#----| Intervalo sin datos
def test_contrato_temporal_vacio() -> None:
    """Conserva rangos nulos, colecciones y filtros opcionales."""
    conexion = crear_conexion_mock([(None, None)], [])
    with patch('src.backend.analisis.temporal.gestionar_conexion',
               return_value=conexion):
        respuesta = cliente.get('/api/v1/analisis/temporal', params={
            'desde': '2025-01-01', 'hasta': '2025-01-31',
            'granularidad': 'dia', 'id_cancion': 4, 'limite_top': 3,
        })
    datos = respuesta.json()
    ResumenTemporal.model_validate(datos)
    assert respuesta.status_code == 200
    assert datos['rango'] == {'desde': None, 'hasta': None, 'granularidad': 'dia'}
    assert datos['serie_temporal'] == datos['mapa_calor'] == []
    assert datos['artista'] is datos['cancion_periodo'] is None


#----| Catálogos paginados
def test_contrato_catalogos() -> None:
    """Conserva el orden, los campos opcionales y la paginación."""
    artistas = crear_conexion_mock([(2,)], [[(2, 'A'), (1, 'B')]])
    canciones = crear_conexion_mock([(1,)], [[(3, 'C', None)]])
    with patch('src.backend.analisis.catalogos.gestionar_conexion',
               side_effect=[artistas, canciones]):
        respuesta_artistas = cliente.get('/api/v1/artistas?buscar=A&limite=2')
        respuesta_canciones = cliente.get('/api/v1/canciones?desplazamiento=1')
    assert respuesta_artistas.json() == {
        'items': [{'id': 2, 'nombre': 'A'}, {'id': 1, 'nombre': 'B'}],
        'total': 2, 'limite': 2, 'desplazamiento': 0,
    }
    assert respuesta_canciones.json() == {
        'items': [{'id': 3, 'nombre': 'C', 'artista_principal': None}],
        'total': 1, 'limite': 50, 'desplazamiento': 1,
    }
    PaginaArtistas.model_validate(respuesta_artistas.json())
    PaginaCanciones.model_validate(respuesta_canciones.json())
    assert respuesta_artistas.status_code == respuesta_canciones.status_code == 200


def test_contrato_albumes_confirmados() -> None:
    """El catálogo y la ficha de álbum exponen sus modelos sin cambiar el API v1."""
    pagina = {'items': [{'id': 42, 'nombre': 'Álbum A', 'tipo': 'album',
        'fecha_lanzamiento': '2020-01-02', 'artistas': ['Artista A'],
        'desambiguacion': 'Artista A · album · 2020-01-02'}],
        'total': 1, 'limite': 50, 'desplazamiento': 0}
    detalle = {'album': {'id': 42, 'nombre': 'Álbum A', 'tipo': 'album',
        'fecha_lanzamiento': '2020-01-02', 'artistas': ['Artista A']},
        'totales': {}, 'tiempos_ms': {}, 'mes_mas_escuchado': {}, 'tops': {}, 'patrones': {}}
    with patch('src.backend.api.listar_albumes', return_value=pagina), \
            patch('src.backend.api.obtener_estadisticas_album', return_value=detalle):
        respuesta = cliente.get('/api/v1/albumes')
        estadisticas = cliente.get('/api/v1/albumes/42/estadisticas')
    assert respuesta.status_code == estadisticas.status_code == 200
    PaginaAlbumes.model_validate(respuesta.json())
    EstadisticasAlbum.model_validate(estadisticas.json())


#----| Estadísticas individuales
def test_contrato_artista() -> None:
    """Conserva los datos de artista, sus rankings y la respuesta inexistente."""
    conexion = crear_conexion_mock(
        [(1, 'A'), (2, 200000, 100000.0, 100000, 100000, 1, 0, 2, 0),
         (4, 'D', 2, 200000), (10, 1000000), (1, 1, 0), (4, 4, 1, 1)],
        [[(3, 'C', 2, 200000, 1, 0)]])
    with patch('src.backend.analisis.artistas.gestionar_conexion',
               side_effect=[conexion, crear_conexion_mock([None], [])]):
        respuesta = cliente.get('/api/v1/artistas/1/estadisticas?limite_top=2')
        ausente = cliente.get('/api/v1/artistas/9/estadisticas')
    datos = respuesta.json()
    EstadisticasArtista.model_validate(datos)
    assert respuesta.status_code == 200
    assert datos['artista'] == {'id': 1, 'nombre': 'A'}
    assert datos['tops']['cancion_mas_escuchada']['id'] == 3
    assert datos['tops']['ranking_canciones'] == [['C', 2, 200000, 1, 0]]
    assert datos['cobertura_catalogo']['porcentaje_cobertura_total'] == 25.0
    assert ausente.status_code == 404


def test_contrato_cancion() -> None:
    """Conserva fechas, álbum opcional y el error de canción inexistente."""
    conexion = crear_conexion_mock(
        [(1, 'C', 100000, None, None, 'A', None, 1, False),
         (2, 200000, 100000.0, 100000, 100000, 1,
          datetime(2025, 1, 1, 12), datetime(2025, 1, 1, 13), 0, 2, 0),
         (2025, 1, 'enero', 2, 200000), (1,), (1,)],
        [[(1, 'A', 0)], []])
    with patch('src.backend.analisis.canciones.gestionar_conexion',
               side_effect=[conexion, crear_conexion_mock([None], [])]):
        respuesta = cliente.get('/api/v1/canciones/1/estadisticas')
        ausente = cliente.get('/api/v1/canciones/9/estadisticas')
    datos = respuesta.json()
    EstadisticasCancion.model_validate(datos)
    assert respuesta.status_code == 200
    assert datos['totales']['primera_escucha'] == '2025-01-01T12:00:00'
    assert datos['album']['albumes'] == []
    assert datos['cancion']['explicita'] is None
    assert ausente.status_code == 404
