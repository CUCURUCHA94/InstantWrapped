"""Pruebas sintéticas del ranking de afinidad por intervalo."""
from datetime import date
from unittest.mock import MagicMock

from src.backend.analisis import tendencias
from src.backend.analisis import datos_personales


def test_afinidad_periodo_reutiliza_el_ranking_y_devuelve_nombre_y_puntuacion(
        monkeypatch):
    """Cuenta ambos extremos del intervalo y devuelve solo el nombre y la afinidad."""
    eventos = [object()]
    fichas = {1: {'nombre': 'Canción'}}
    llamadas = {}
    monkeypatch.setattr(tendencias, 'obtener_datos_personales',
                        lambda hasta, zona, origen, desde: (eventos, fichas))
    monkeypatch.setattr(tendencias, 'preparar', lambda recibidos, catalogo: None)
    monkeypatch.setattr(tendencias, 'describir_canciones',
                        lambda catalogo: {'descripciones': catalogo})
    monkeypatch.setattr(tendencias, 'seleccionar',
                        lambda recibidos, desde, zona: recibidos)

    def fake_rankings(seleccion, descripciones, _zona, dias, limite):
        llamadas.update(seleccion=seleccion, dias=dias, limite=limite,
                        categoria='artistas' if descripciones else '')
        return {'rankings': {'artistas': {'favoritos_estimados': [
            {'nombre': 'Artista A', 'estimacion': 87.5},
            {'nombre': 'Artista B', 'estimacion': 72.0},
        ]}}}

    monkeypatch.setattr(tendencias, 'obtener_rankings', fake_rankings)
    salida = tendencias.obtener_afinidad_periodo(
        'artistas', date(2025, 1, 1), date(2025, 1, 7), 15)

    assert salida == [['Artista A', 87.5], ['Artista B', 72.0]]
    assert llamadas == {'seleccion': eventos, 'dias': 7, 'limite': 15,
                        'categoria': 'artistas'}


def test_comparacion_no_confunde_salir_del_top_con_desaparecer(monkeypatch):
    """El valor fuera del top cuenta y dos homónimos conservan su identidad."""
    anterior = [(1, 'A', 100), (2, 'A', 90)]
    actual = [(2, 'A', 110), (1, 'A', 80)]
    monkeypatch.setattr(tendencias, 'gestionar_conexion', MagicMock())
    monkeypatch.setattr(tendencias, '_rango_valido',
                        lambda _: (date(2025, 1, 1), date(2025, 2, 1)))
    def periodo(_conexion, _categoria, _desde, hasta):
        return {'escuchas': actual if hasta.day == 14 else anterior}
    monkeypatch.setattr(tendencias, '_periodo', periodo)
    datos = tendencias.obtener_comparacion('artistas', 7, date(2025, 1, 14), 1)
    assert datos['actual']['escuchas'] == [['A', 110]]
    assert datos['subidas'][0]['antes'] == 90
    assert datos['bajadas'][0]['despues'] == 80
    assert datos['periodo_anterior']['hasta'] == date(2025, 1, 7)


def test_lectura_por_intervalo_limita_consulta_y_ajusta_zona():
    cursor = MagicMock()
    cursor.__iter__.return_value = iter(())
    conexion = MagicMock()
    conexion.cursor.return_value.__enter__.return_value = cursor
    desde, hasta = date(2025, 1, 1), date(2025, 1, 7)

    eventos = datos_personales._leer_eventos(
        conexion, hasta, 'Europe/Madrid', 'UTC', desde)
    assert isinstance(eventos, list) and not eventos

    consulta, parametros = cursor.execute.call_args.args
    assert "r.ts >= %s::date - INTERVAL '1 day'" in consulta
    assert "instante >=" in consulta
    assert 'raw.' not in consulta and 'r.instante_original' in consulta
    assert parametros == (desde, desde, hasta, hasta, 'UTC',
                          hasta, hasta, 'Europe/Madrid', desde, desde, 'Europe/Madrid')
