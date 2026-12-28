"""Pruebas del montaje estático y de la ruta de lectura usada por la miniweb."""
from fastapi.testclient import TestClient
from starlette.routing import Mount

from src.backend import api


cliente = TestClient(api.app)


def test_miniweb_monta_archivos_estaticos(monkeypatch, tmp_path):
    """FastAPI entrega HTML estático bajo la ruta local esperada."""
    index = tmp_path / 'index.html'
    index.write_text('<!doctype html><title>InstantWrapped</title>', encoding='utf-8')
    montaje = next(
        ruta for ruta in api.app.routes
        if isinstance(ruta, Mount) and ruta.path == '/miniweb'
    )
    monkeypatch.setattr(montaje.app, 'directory', str(tmp_path))
    monkeypatch.setattr(montaje.app, 'all_directories', [str(tmp_path)])
    respuesta = cliente.get('/miniweb/')
    assert respuesta.status_code == 200
    assert 'text/html' in respuesta.headers['content-type']
    assert 'InstantWrapped' in respuesta.text


def test_modo_local_incluye_panel_y_estado_de_panel_ausente(monkeypatch):
    """El opt-in local permite cargar el panel y conserva los estados seguros."""
    monkeypatch.setattr(api.settings, 'IW_MINIWEB_LOCAL', True)
    monkeypatch.setattr(api.settings, 'IW_PANEL_WEB', True)
    monkeypatch.setattr(api, 'CLIENTES_API', {})
    monkeypatch.setattr(api, '_consultar_bd', lambda consulta, contar=True: consulta())
    monkeypatch.setattr(api, 'obtener_estadisticas_generales', lambda **_: {
        'totales': {'reproducciones': 12},
        'tiempos_ms': {'total': 300000},
    })
    monkeypatch.setattr(api, 'respuesta_panel', lambda _: {'panel': {'version': 1}})
    assert api.analisis_general(5)['panel'] == {'version': 1}

    estado = {'estado': 'ausente', 'motivo': 'No existe un informe preparado.'}
    monkeypatch.setattr(api, 'respuesta_panel', lambda _: {'panel_estado': estado})
    assert api.analisis_general(5)['panel_estado'] == estado
