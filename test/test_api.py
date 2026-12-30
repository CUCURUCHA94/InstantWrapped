"""Se encarga de los test de la API HTTP de InstantWrapped"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Terceros
from datetime import date, datetime
import hashlib
from unittest.mock import MagicMock, patch
import psycopg2
from fastapi.testclient import TestClient
import pytest
#--| Mis imports
from config.settings import settings
from src.backend import api as modulo_api
from src.backend import seguridad_api
from src.backend.api import app

cliente = TestClient(app)


#----| Devuelve el resumen global existente con una peticion GET
def test_api_analisis_general(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reutiliza la funcion general y respeta el limite solicitado."""
    llamadas = []

    def fake_estadisticas_generales(limite_top: int) -> dict[str, object]:
        llamadas.append(limite_top)
        return {'totales': {'reproducciones': 12}}

    monkeypatch.setattr(modulo_api, 'obtener_estadisticas_generales',
                        fake_estadisticas_generales)

    respuesta = cliente.get('/api/v1/analisis/general?limite_top=8')

    assert respuesta.status_code == 200
    assert respuesta.json() == {'totales': {'reproducciones': 12}}
    assert llamadas == [8]


def test_api_general_informa_estado_seguro_de_panel_ausente(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """La web recibe una causa breve y segura para ofrecer reintento."""
    token = 'token-sintetico-panel-ausente'
    digest = hashlib.sha256(token.encode()).hexdigest()
    clientes = {digest: frozenset({'analisis:general'})}
    monkeypatch.setattr(modulo_api.settings, 'IW_PANEL_WEB', True)
    monkeypatch.setattr(modulo_api, 'CLIENTES_API', clientes)
    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', clientes)
    monkeypatch.setattr(modulo_api, 'obtener_estadisticas_generales', lambda **_: {
        'totales': {'reproducciones': 12},
    })
    headers = {'Authorization': 'Bearer ' + token}
    respuesta = cliente.get('/api/v1/analisis/general', headers=headers)
    assert respuesta.status_code == 200
    assert respuesta.json()['panel_estado'] == {
        'estado': 'ausente', 'motivo': 'No existe un informe preparado.',
    }
    assert 'origen_hash' not in respuesta.text and 'catalogo_hash' not in respuesta.text


#----| Comprueba el origen de desarrollo permitido por CORS
def test_api_cors_local() -> None:
    """Permite peticiones web desde el servidor local de Astro."""
    respuesta = cliente.options(
        '/api/v1/analisis/general',
        headers={
            'Origin': 'http://localhost:4321',
            'Access-Control-Request-Method': 'GET',
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.headers['access-control-allow-origin'] == 'http://localhost:4321'


#----| Rechaza limites fuera del rango que soporta la API
def test_api_rechaza_limite_top_invalido() -> None:
    """No ejecuta analisis con limites arbitrarios."""
    respuesta = cliente.get('/api/v1/analisis/general?limite_top=100')

    assert respuesta.status_code == 422


#----| Rechaza identificadores de cancion no validos
def test_api_rechaza_id_cancion_invalido() -> None:
    """No consulta la base de datos con un ID menor que uno."""
    respuesta = cliente.get('/api/v1/canciones/0/estadisticas')

    assert respuesta.status_code == 422


#----| Usa el analisis temporal con el intervalo y artista indicados
@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_analisis_temporal(mock_estadisticas: MagicMock) -> None:
    """Expone el filtro de fechas y artista como parametros validados."""
    mock_estadisticas.return_value = {
        'rango': {'desde': date(2025, 1, 1), 'hasta': date(2025, 3, 31)},
        'serie_temporal': [],
    }

    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2025-01-01&hasta=2025-03-31&granularidad=mes&id_artista=7'
    )

    assert respuesta.status_code == 200
    assert respuesta.json()['rango']['desde'] == '2025-01-01'
    mock_estadisticas.assert_called_once_with(
        desde=date(2025, 1, 1),
        hasta=date(2025, 3, 31),
        granularidad='mes',
        id_artista=7,
        id_cancion=None,
        limite_top=10,
    )


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_analisis_temporal_filtra_por_cancion(
        mock_estadisticas: MagicMock) -> None:
    """Permite filtrar el análisis temporal por una canción."""
    mock_estadisticas.return_value = {'cancion_periodo': {}}

    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2025-01-01&hasta=2025-01-31&id_cancion=8'
    )

    assert respuesta.status_code == 200
    mock_estadisticas.assert_called_once_with(
        desde=date(2025, 1, 1),
        hasta=date(2025, 1, 31),
        granularidad='mes',
        id_artista=None,
        id_cancion=8,
        limite_top=10,
    )


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_analisis_temporal_filtra_por_album(
        mock_estadisticas: MagicMock) -> None:
    """Pasa el identificador de álbum como único filtro temporal."""
    mock_estadisticas.return_value = {'rango': {'desde': date(2025, 1, 1)}}
    respuesta = cliente.get(
        '/api/v1/analisis/temporal?desde=2025-01-01&hasta=2025-01-31&id_album=42')
    assert respuesta.status_code == 200
    mock_estadisticas.assert_called_once_with(
        desde=date(2025, 1, 1), hasta=date(2025, 1, 31), granularidad='mes',
        id_artista=None, id_cancion=None, limite_top=10, id_album=42)


@patch('src.backend.api.obtener_afinidad_periodo')
def test_api_afinidad_periodo_devuelve_rankings_agregados(
        mock_afinidad: MagicMock) -> None:
    """Publica nombre y puntuación para categoría e intervalo elegidos."""
    mock_afinidad.return_value = [['Álbum A', 81.5], ['Álbum B', 70.0]]
    respuesta = cliente.get(
        '/api/v1/analisis/afinidad?categoria=albumes&desde=2025-01-01'
        '&hasta=2025-01-31&limite=15')
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        'categoria': 'albumes',
        'rango': {'desde': '2025-01-01', 'hasta': '2025-01-31'},
        'tops': {'albumes_afinidad': [['Álbum A', 81.5], ['Álbum B', 70.0]]},
    }
    mock_afinidad.assert_called_once_with(
        'albumes', date(2025, 1, 1), date(2025, 1, 31), 15)


@patch('src.backend.api.obtener_afinidad_periodo')
def test_api_afinidad_rechaza_intervalo_invertido(
        mock_afinidad: MagicMock) -> None:
    """No calcula rankings con fechas invertidas."""
    respuesta = cliente.get(
        '/api/v1/analisis/afinidad?categoria=artistas&desde=2025-02-01'
        '&hasta=2025-01-31')
    assert respuesta.status_code == 422
    mock_afinidad.assert_not_called()


def test_tendencias_historicas_exigen_panel_y_cliente_privado(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """El endpoint privado no responde cuando Mi Wrapped o la autenticación están desactivados."""
    monkeypatch.setattr(modulo_api.settings, 'IW_PANEL_WEB', False)
    monkeypatch.setattr(modulo_api, 'CLIENTES_API', {})
    respuesta = cliente.get(
        '/api/v1/analisis/tendencias?categoria=artistas&dias=7&hasta=2026-01-08')
    assert respuesta.status_code == 404


def test_tendencias_historicas_validan_query_y_proyectan_datos_sinteticos(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Solo proyecta comparaciones agregadas con parámetros únicos y autorizados."""
    token = 'token-sintetico-tendencias'
    digest = hashlib.sha256(token.encode()).hexdigest()
    clientes = {digest: frozenset({'analisis:general'})}
    monkeypatch.setattr(settings, 'IW_PANEL_WEB', True)
    monkeypatch.setattr(modulo_api, 'CLIENTES_API', clientes)
    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', clientes)
    monkeypatch.setattr(modulo_api, 'resumen_para_validar_panel', lambda: {
        'totales': {'reproducciones': 20}, 'tiempos_ms': {'total': 120000},
        'rango_disponible': {'desde': date(2025, 1, 1), 'hasta': date(2026, 1, 8)},
    })
    monkeypatch.setattr(modulo_api, 'leer_panel', lambda _: {'version': 1})
    esperado = {
        'categoria': 'artistas', 'dias': 7, 'hasta': date(2026, 1, 8),
        'periodo_actual': {'desde': date(2026, 1, 2), 'hasta': date(2026, 1, 8)},
        'periodo_anterior': {'desde': date(2025, 12, 26), 'hasta': date(2026, 1, 1)},
        'cobertura': {'completa': True, 'desde_disponible': date(2025, 1, 1),
                      'hasta_disponible': date(2026, 1, 8)},
        'subidas': [{'nombre': 'Artista', 'antes': 0, 'despues': 4, 'variacion': 4}],
        'bajadas': [],
    }
    monkeypatch.setattr(
        modulo_api, 'obtener_tendencias_historicas', lambda *args, **kwargs: esperado)
    headers = {'Authorization': 'Bearer ' + token}
    base = '/api/v1/analisis/tendencias?categoria=artistas&dias=7&hasta=2026-01-08'
    respuesta = cliente.get(base, headers=headers)
    assert respuesta.status_code == 200
    assert respuesta.json()['subidas'][0]['variacion'] == 4
    assert cliente.get(base + '&metrica=tiempo', headers=headers).status_code == 200
    assert cliente.get(base + '&metrica=duracion', headers=headers).status_code == 422
    assert cliente.get(base + '&categoria=canciones', headers=headers).status_code == 422
    assert cliente.get(base + '&privado=1', headers=headers).status_code == 422


def _configurar_cliente_comparacion(monkeypatch: pytest.MonkeyPatch,
                                    permisos: frozenset[str]) -> dict[str, str]:
    token = 'token-sintetico-comparacion'
    digest = hashlib.sha256(token.encode()).hexdigest()
    clientes = {digest: permisos}
    monkeypatch.setattr(settings, 'IW_PANEL_WEB', True)
    monkeypatch.setattr(modulo_api, 'CLIENTES_API', clientes)
    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', clientes)
    return {'Authorization': 'Bearer ' + token}


def test_comparacion_api_usa_una_revision_y_proyecta_datos_sinteticos(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Exige ambos permisos y entrega comparación ligada a un solo informe."""
    revision = 'a' * 64
    headers = _configurar_cliente_comparacion(
        monkeypatch, frozenset({'analisis:general', 'analisis:temporal'}))
    panel = object()
    comprobaciones = []
    llamadas = []

    def vigente(_resumen: dict, solicitada: str | None):
        comprobaciones.append(solicitada)
        return panel if solicitada == revision else None

    resultado = {
        'categoria': 'artistas', 'dias': 30, 'hasta': date(2026, 11, 20),
        'periodo_actual': {'desde': date(2026, 10, 22), 'hasta': date(2026, 11, 20)},
        'periodo_anterior': {'desde': date(2026, 9, 22), 'hasta': date(2026, 10, 21)},
        'actual': {'escuchas': [['Artista', 10]], 'tiempo': [], 'afinidad': []},
        'anterior': {'escuchas': [['Artista', 8]], 'tiempo': [], 'afinidad': []},
        'cambios': {'escuchas': {'subidas': [], 'bajadas': []},
                    'tiempo': {'subidas': [], 'bajadas': []},
                    'afinidad': {'subidas': [], 'bajadas': []}},
    }
    monkeypatch.setattr(modulo_api, 'resumen_para_validar_panel', lambda: {})
    monkeypatch.setattr(modulo_api, 'panel_vigente', vigente)
    monkeypatch.setattr(modulo_api, 'revision_panel', lambda _panel: revision)

    def comparar(*args):
        llamadas.append(args)
        return resultado

    monkeypatch.setattr(modulo_api, 'obtener_comparacion', comparar)
    respuesta = cliente.get(
        '/api/v1/analisis/comparacion?categoria=artistas&dias=30&hasta=2026-11-20'
        '&limite=4&revision=' + revision, headers=headers)

    assert respuesta.status_code == 200
    assert respuesta.json()['revision'] == revision
    assert respuesta.json()['actual']['escuchas'] == [['Artista', 10]]
    assert comprobaciones == [revision, revision]
    assert llamadas == [('artistas', 30, date(2026, 11, 20), 4)]


def test_comparacion_api_rechaza_permisos_y_publicacion_cambiada(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """No responde sin los dos permisos y descarta publicación concurrente."""
    solo_general = _configurar_cliente_comparacion(
        monkeypatch, frozenset({'analisis:general'}))
    base = '/api/v1/analisis/comparacion?categoria=artistas&dias=7&hasta=2026-11-20'
    assert cliente.get(base, headers=solo_general).status_code == 403

    headers = _configurar_cliente_comparacion(
        monkeypatch, frozenset({'analisis:general', 'analisis:temporal'}))
    panel = object()
    comprobaciones = []
    revision = 'b' * 64
    monkeypatch.setattr(modulo_api, 'resumen_para_validar_panel', lambda: {})

    def vigente(_resumen: dict, solicitada: str | None):
        comprobaciones.append(solicitada)
        return panel if solicitada is None else None

    monkeypatch.setattr(modulo_api, 'panel_vigente', vigente)
    monkeypatch.setattr(modulo_api, 'revision_panel', lambda _panel: revision)
    monkeypatch.setattr(modulo_api, 'obtener_comparacion', lambda *_: {'categoria': 'artistas'})
    respuesta = cliente.get(base, headers=headers)
    assert respuesta.status_code == 409
    assert comprobaciones == [None, revision]
    assert cliente.get(base.replace('dias=7', 'dias=14'), headers=headers).status_code == 422


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_mas_de_un_filtro_temporal(
        mock_estadisticas: MagicMock) -> None:
    """No combina filtros de álbum con artista o canción."""
    respuesta = cliente.get('/api/v1/analisis/temporal?id_album=42&id_cancion=7')
    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_filtros_de_artista_y_cancion_simultaneos(
        mock_estadisticas: MagicMock) -> None:
    """No mezcla los filtros de artista y canción en un mismo análisis."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal?id_artista=7&id_cancion=8'
    )

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_id_cancion_temporal_invalido(
        mock_estadisticas: MagicMock) -> None:
    """Valida que el filtro de canción sea un identificador positivo."""
    respuesta = cliente.get('/api/v1/analisis/temporal?id_cancion=0')

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


#----| Rechaza intervalos invertidos o demasiado extensos para agrupar por dia
@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_intervalo_diario_extenso(
        mock_estadisticas: MagicMock) -> None:
    """Limita a un ano las series diarias y no consulta la base de datos."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2024-01-01&hasta=2025-01-02&granularidad=dia'
    )

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_intervalo_mensual_extenso(
        mock_estadisticas: MagicMock) -> None:
    """Limita a veinte anos las series mensuales."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=1900-01-01&hasta=2025-01-01&granularidad=mes'
    )

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


def test_api_rechaza_fechas_invertidas() -> None:
    """Valida que la fecha inicial no supere la fecha final."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal?desde=2025-02-01&hasta=2025-01-01'
    )

    assert respuesta.status_code == 422


#----| Serializa las fechas devueltas por el analisis de cancion
@patch('src.backend.api.obtener_estadisticas_cancion')
def test_api_serializa_estadisticas_cancion(mock_estadisticas: MagicMock) -> None:
    """Las fechas existentes se representan como ISO-8601 en JSON."""
    mock_estadisticas.return_value = {
        'totales': {'primera_escucha': datetime(2026, 1, 2, 10, 30)}
    }

    respuesta = cliente.get('/api/v1/canciones/3/estadisticas')

    assert respuesta.status_code == 200
    assert respuesta.json()['totales']['primera_escucha'] == '2026-01-02T10:30:00'


#----| Informa cuando un artista solicitado no existe
@patch('src.backend.api.obtener_estadisticas_artistas')
def test_api_artista_no_encontrado(mock_estadisticas: MagicMock) -> None:
    """Traduce el resultado vacio del analisis a un 404."""
    mock_estadisticas.return_value = {}

    respuesta = cliente.get('/api/v1/artistas/99/estadisticas')

    assert respuesta.status_code == 404


#----| No filtra errores de base de datos al cliente web
@patch('src.backend.api.obtener_estadisticas_generales')
def test_api_base_datos_no_disponible(
        mock_estadisticas: MagicMock,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Devuelve un error controlado si PostgreSQL no esta disponible."""
    mock_estadisticas.side_effect = psycopg2.OperationalError('credencial secreta')

    def fake_registro_error(mensaje: str) -> None:
        assert 'credencial secreta' not in mensaje

    monkeypatch.setattr(modulo_api.api_logger, 'error', fake_registro_error)

    respuesta = cliente.get('/api/v1/analisis/general')

    assert respuesta.status_code == 503
    assert 'credencial secreta' not in respuesta.text


#----| Comprueba la salud de la API sin conectar con PostgreSQL
def test_api_health_disponible(monkeypatch: pytest.MonkeyPatch) -> None:
    """Devuelve el estado correcto cuando la conexión está disponible."""
    def fake_verificar_conexion() -> bool:
        return True

    monkeypatch.setattr(modulo_api, 'verificar_conexion',
                        fake_verificar_conexion)

    respuesta = cliente.get('/api/v1/health')

    assert respuesta.status_code == 200
    assert respuesta.json() == {'status': 'ok'}


def test_api_health_no_disponible(monkeypatch: pytest.MonkeyPatch) -> None:
    """Devuelve 503 cuando la conexión no está disponible."""
    def fake_verificar_conexion() -> bool:
        return False

    monkeypatch.setattr(modulo_api, 'verificar_conexion',
                        fake_verificar_conexion)

    respuesta = cliente.get('/api/v1/health')

    assert respuesta.status_code == 503


#----| Rechaza parámetros temporales inválidos sin consultar la base de datos
@pytest.mark.parametrize('parametros', [
    {'desde': '2025-02-01', 'hasta': '2025-01-01'},
    {'desde': '2025-01-01'},
    {'id_artista': '7', 'id_cancion': '8'},
    {'granularidad': 'dia'},
    {
        'desde': '2024-01-01',
        'hasta': '2025-01-02',
        'granularidad': 'dia',
    },
])
def test_api_analisis_temporal_rechaza_parametros_invalidos(
        monkeypatch: pytest.MonkeyPatch,
        parametros: dict[str, str]) -> None:
    """Valida las combinaciones de fechas, filtros y granularidad diaria."""
    llamadas = []

    def fake_estadisticas_temporales(**kwargs: object) -> dict[str, object]:
        llamadas.append(kwargs)
        return {}

    monkeypatch.setattr(modulo_api, 'obtener_estadisticas_temporales',
                        fake_estadisticas_temporales)

    respuesta = cliente.get('/api/v1/analisis/temporal', params=parametros)

    assert respuesta.status_code == 422
    assert not llamadas


#----| Devuelve un analisis temporal valido con parametros aislados
def test_api_analisis_temporal_valido(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sirve un intervalo válido sin acceder a PostgreSQL."""
    llamadas = []

    def fake_estadisticas_temporales(**kwargs: object) -> dict[str, str]:
        llamadas.append(kwargs)
        return {'resultado': 'ok'}

    monkeypatch.setattr(modulo_api, 'obtener_estadisticas_temporales',
                        fake_estadisticas_temporales)

    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2025-01-01&hasta=2025-01-31&granularidad=dia'
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {'resultado': 'ok'}
    assert llamadas == [{
        'desde': date(2025, 1, 1),
        'hasta': date(2025, 1, 31),
        'granularidad': 'dia',
        'id_artista': None,
        'id_cancion': None,
        'limite_top': 10,
    }]


#----| Informa cuando las estadisticas individuales estan vacias
def test_api_artista_vacio_no_encontrado(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Devuelve 404 si el análisis del artista no encuentra resultados."""
    def fake_estadisticas_artistas(
            id_artista: int, limite_top: int) -> dict[str, object]:
        assert id_artista == 99 and limite_top > 0
        return {}

    monkeypatch.setattr(modulo_api, 'obtener_estadisticas_artistas',
                        fake_estadisticas_artistas)

    respuesta = cliente.get('/api/v1/artistas/99/estadisticas')

    assert respuesta.status_code == 404


def test_api_cancion_vacia_no_encontrada(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Devuelve 404 si el análisis de la canción no encuentra resultados."""
    def fake_estadisticas_cancion(id_cancion: int) -> dict[str, object]:
        assert id_cancion == 99
        return {}

    monkeypatch.setattr(modulo_api, 'obtener_estadisticas_cancion',
                        fake_estadisticas_cancion)

    respuesta = cliente.get('/api/v1/canciones/99/estadisticas')

    assert respuesta.status_code == 404


#----| Sanitización de errores inesperados
@patch('src.backend.api.obtener_estadisticas_generales')
def test_api_error_inesperado_sin_detalles(consulta: MagicMock,
                                          caplog: pytest.LogCaptureFixture) -> None:
    """Oculta detalles internos en la respuesta y en el registro."""
    consulta.side_effect = ValueError('detalle privado simulado')
    respuesta = cliente.get('/api/v1/analisis/general')
    assert respuesta.status_code == 500
    assert respuesta.json() == {'detail': 'No se pudo completar la consulta.'}
    assert 'detalle privado simulado' not in caplog.text
