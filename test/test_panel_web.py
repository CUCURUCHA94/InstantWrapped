"""Pruebas del informe agregado y de sus límites de publicación."""
import json
from datetime import datetime, timezone

import pytest

from config.settings import settings
from src.backend import api, generar_panel, panel_web
from src.backend.analisis.datos_personales import Escucha


@pytest.fixture(name='informe')
def _informe(tmp_path, monkeypatch):
    """Genera con los cálculos reales y una sola pista, sin tocar el historial local."""
    monkeypatch.setattr(settings, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(settings, 'IW_PANEL_WEB', True)
    eventos = [
        Escucha(i, datetime(2026, 1, 6, 15, i, tzinfo=timezone.utc), 1, 60000,
                'plataforma_privada', False, 'playbtn', 'trackdone', True)
        for i in [1, 2]
    ]
    fichas = {1: {'artista_principal': 'Artista', 'nombre': 'Pista',
                  'artistas_locales': [], 'albumes_locales': [], 'enriquecida_api': False,
                  'estado': None, 'grabacion': None, 'edicion': None, 'datos': {},
                  'entidades': {}}}
    monkeypatch.setattr(generar_panel, 'obtener_datos_personales', lambda _: (eventos, fichas))
    monkeypatch.setattr(generar_panel, 'obtener_diagnostico_calidad',
                        lambda: {'conteos': {'total': 2, 'sin_cancion': 0}})
    generar_panel.publicar()
    return panel_web.ruta_panel()


def test_publicacion_agregada(informe):
    """Los tiempos, los totales y el calendario coinciden. No hay eventos en la salida."""
    datos = panel_web.leer_panel(2)
    assert datos['version'] == 1
    assert len(datos['secciones']) == 9
    assert datos['calendario'][0]['tiempo_ms'] == 120000
    assert datos['calendario'][0]['escuchas_validas'] == 2
    assert datos['destacados'][0]['valor'] == 1
    cobertura = datos['secciones'][0]['series'][2]
    assert cobertura['titulo'] == 'Cobertura del catálogo'
    assert [dato['valor'] for dato in cobertura['resumen']] == [1, 2]
    assert cobertura['filas'][0]['valor'] == 0
    assert b'plataforma_privada' not in informe.read_bytes()
    assert panel_web.leer_panel(3) is None


def test_opcional_por_cliente(informe, monkeypatch):
    """Solo se añade a la respuesta general al activar publicación y autenticación."""
    monkeypatch.setattr(api, 'obtener_estadisticas_generales',
                        lambda **_: {'totales': {'reproducciones': 2}})
    monkeypatch.setattr(api, 'CLIENTES_API', {})
    assert 'panel' not in api.analisis_general(5)
    monkeypatch.setattr(api, 'CLIENTES_API', {'web': {}})
    assert api.analisis_general(5)['panel']['total'] == 2
    monkeypatch.setattr(settings, 'IW_PANEL_WEB', False)
    assert 'panel' not in api.analisis_general(5)
    assert informe.is_file()


def test_rechazar_informes_incompatibles(informe, monkeypatch):
    """Los fallos de versión, campos o tamaño dejan disponible el resumen original."""
    original = json.loads(informe.read_text(encoding='utf-8'))
    for cambio in [{'version': 2}, {'eventos': []}, {'calendario': [None]}]:
        informe.write_text(json.dumps({**original, **cambio}), encoding='utf-8')
        assert panel_web.leer_panel(2) is None
    informe.write_text(json.dumps(original), encoding='utf-8')
    monkeypatch.setattr(panel_web, 'MAX_BYTES', 10)
    assert panel_web.leer_panel(2) is None
    informe.write_bytes(b'{')
    assert panel_web.leer_panel(2) is None
    monkeypatch.setattr(settings, 'DATA_DIR', informe.parent / 'ausente')
    assert panel_web.leer_panel(2) is None
