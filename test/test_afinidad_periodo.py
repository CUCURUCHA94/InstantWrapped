"""Pruebas sintéticas del ranking de afinidad por intervalo."""
from datetime import date
from unittest.mock import MagicMock

from src.backend.analisis import afinidad_periodo
from src.backend.analisis import datos_personales


def test_afinidad_periodo_reutiliza_el_ranking_y_devuelve_nombre_y_puntuacion(
        monkeypatch):
    eventos = [object()]
    fichas = {1: {'nombre': 'Canción'}}
    llamadas = {}
    monkeypatch.setattr(afinidad_periodo, 'obtener_datos_personales',
                        lambda hasta, zona, origen, desde: (eventos, fichas))
    monkeypatch.setattr(afinidad_periodo, 'preparar', lambda recibidos, catalogo: None)
    monkeypatch.setattr(afinidad_periodo, 'describir_canciones',
                        lambda catalogo: {'descripciones': catalogo})
    monkeypatch.setattr(afinidad_periodo, 'seleccionar',
                        lambda recibidos, desde, zona: recibidos)

    def fake_rankings(seleccion, descripciones, zona, dias, limite):
        llamadas.update(seleccion=seleccion, dias=dias, limite=limite,
                        categoria='artistas' if descripciones else '')
        return {'rankings': {'artistas': {'favoritos_estimados': [
            {'nombre': 'Artista A', 'estimacion': 87.5},
            {'nombre': 'Artista B', 'estimacion': 72.0},
        ]}}}

    monkeypatch.setattr(afinidad_periodo, 'obtener_rankings', fake_rankings)
    salida = afinidad_periodo.obtener_afinidad_periodo(
        'artistas', date(2025, 1, 1), date(2025, 1, 7), 15)

    assert salida == [['Artista A', 87.5], ['Artista B', 72.0]]
    assert llamadas == {'seleccion': eventos, 'dias': 7, 'limite': 15,
                        'categoria': 'artistas'}


def test_lectura_por_intervalo_limita_consulta_y_ajusta_zona():
    cursor = MagicMock()
    cursor.__iter__.return_value = iter(())
    conexion = MagicMock()
    conexion.cursor.return_value.__enter__.return_value = cursor
    desde, hasta = date(2025, 1, 1), date(2025, 1, 7)

    assert datos_personales._leer_eventos(
        conexion, hasta, 'Europe/Madrid', 'UTC', desde) == []

    consulta, parametros = cursor.execute.call_args.args
    assert "r.ts >= %s::date - INTERVAL '1 day'" in consulta
    assert "instante >=" in consulta
    assert parametros == (desde, desde, hasta, hasta, 'UTC', 'UTC',
                          hasta, hasta, 'Europe/Madrid', desde, desde, 'Europe/Madrid')
