"""Comprueba reglas locales con definiciones sintéticas."""
from datetime import date, datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo

import pytest

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis import perfil_personal
from src.backend.analisis.estado_personal import leer_identidad
from src.backend.analisis.identidad_logros import (
    evaluar_logros, leer_logros_privados, mostrar_logros,
)

UTC = ZoneInfo('UTC')


def _regla(ident, metrica='canciones', periodo='dia', unidad='maximo', meta=3,
           clase='normal', umbral=None):
    """Crea reglas de prueba sin usar el catálogo del propietario."""
    return {'id': ident, 'clase': clase, 'titulo': 'Prueba ' + ident,
            'metrica': metrica, 'periodo': periodo, 'unidad': unidad, 'meta': meta,
            'explicacion': 'Meta local alcanzada', 'umbral': umbral,
            'recompensas': {'avatar': 'prueba'},
            'pista': 'Pista de prueba' if clase == 'secreto' else None}


def _escribir(ruta, reglas):
    """Escribe un catálogo sintético en una ruta temporal."""
    ruta.write_text(json.dumps({'formato': 1, 'logros': reglas}), encoding='utf-8')


def _datos(cantidad):
    """Construye escuchas consecutivas de un minuto."""
    inicio = datetime(2024, 1, 1, tzinfo=timezone.utc)
    eventos, descripciones = [], {}
    for i in range(cantidad):
        eventos.append(Escucha(i, inicio + timedelta(minutes=i + 1), i, 60000,
                               'web', False, 'playbtn', 'trackdone', False,
                               valido=True, completo=True, sesion=1))
        descripciones[i] = {'cancion': {'id': f'c:{i}', 'nombre': f'C {i}',
                                      'duracion_ms': 60000, 'primera_publicacion': None},
                           'artistas': [{'id': f'a:{i}', 'nombre': f'A {i}'}],
                           'album': None, 'generos': set(), 'paises': [],
                           'anio_primera_publicacion': None}
    return eventos, descripciones


def test_lectura_y_validacion_catalogo(tmp_path):
    """Los archivos ausentes son opcionales y los inválidos se rechazan."""
    ruta = tmp_path / 'privados.json'
    catalogo = leer_logros_privados(ruta)
    assert isinstance(catalogo, dict) and not catalogo
    regla = _regla('prueba_local')
    _escribir(ruta, [regla])
    assert leer_logros_privados(ruta)['prueba_local'] == regla
    for reglas in ([regla, regla], [{**regla, 'id': 'cancion_01'}],
                  [{**regla, 'explicacion': ''}],
                  [{**regla, 'meta': True}], [{**regla, 'metrica': 'desconocida'}],
                  [{**regla, 'unidad': 'periodos', 'umbral': 0}],
                  [{**regla, 'metrica': 'racha', 'periodo': 'dia'}],
                  [{**regla, 'clase': 'secreto', 'pista': None}],
                  [{**regla, 'recompensas': {'desconocida': 'x'}}]):
        _escribir(ruta, reglas)
        with pytest.raises(ValueError, match='catálogo local'):
            leer_logros_privados(ruta)
    ruta.write_text('{', encoding='utf-8')
    with pytest.raises(ValueError, match='catálogo local'):
        leer_logros_privados(ruta)


def test_metas_por_dia_y_ultrasecretos(tmp_path):
    """Los umbrales diarios se repiten por día y los ocultos no se muestran."""
    ruta = tmp_path / 'privados.json'
    reglas = [_regla('maximo_prueba', meta=4),
              _regla('periodos_prueba', unidad='periodos', meta=2, umbral=3),
              _regla('oculto_prueba', periodo='sesion', meta=5, clase='ultrasecreto')]
    _escribir(ruta, reglas)
    privados = leer_logros_privados(ruta)
    eventos, descripciones = _datos(6)
    for evento in eventos[3:]:
        evento.instante += timedelta(days=1)
        evento.sesion = 2
    salida = evaluar_logros(eventos, descripciones, UTC, {}, privados)
    assert salida['encontrados']['periodos_prueba']['fecha'] == '2024-01-02'
    assert salida['progreso']['maximo_prueba'] == 3
    vista = mostrar_logros(salida['encontrados'], salida['progreso'], date(2024, 1, 2), privados)
    assert 'oculto_prueba' not in {f['id'] for f in vista['logros']}
    assert 'maximo_prueba' not in {f['id'] for f in vista['logros']}
    assert next(f for f in vista['logros'] if f['id'] == 'periodos_prueba')['desbloqueado']


def test_intervalos_solapados_y_duracion_anomala_no_cuentan(tmp_path):
    """Las metas avanzadas excluyen intervalos solapados y duraciones imposibles."""
    ruta = tmp_path / 'privados.json'
    _escribir(ruta, [_regla('intervalos_prueba', metrica='escuchas', meta=4)])
    privados = leer_logros_privados(ruta)
    eventos, descripciones = _datos(4)
    eventos[1].instante -= timedelta(seconds=30)
    eventos[2].ms = 86400000
    salida = evaluar_logros(eventos, descripciones, UTC, {}, privados)
    assert salida['progreso']['intervalos_prueba'] == 2
    assert 'intervalos_prueba' not in salida['encontrados']


def test_grupos_y_metricas_historicas(tmp_path):
    """Los máximos y los periodos respetan sesiones, meses y días distintos."""
    ruta = tmp_path / 'privados.json'
    reglas = [_regla('racha_prueba', 'racha', 'historial', meta=3),
              _regla('sesion_prueba', 'minutos', 'sesion', meta=3),
              _regla('meses_prueba', 'canciones', 'mes', 'periodos', 2, umbral=2),
              _regla('ausencia_prueba', 'ausencia_dias', 'historial', meta=30)]
    _escribir(ruta, reglas)
    privados = leer_logros_privados(ruta)
    eventos, descripciones = _datos(6)
    for i, evento in enumerate(eventos):
        evento.instante += timedelta(days=(0, 0, 1, 2, 31, 31)[i])
        evento.sesion = 1 if i < 4 else 2
    eventos[-1].cancion = eventos[0].cancion
    salida = evaluar_logros(eventos, descripciones, UTC, {}, privados)
    assert salida['encontrados']['racha_prueba']['fecha'] == '2024-01-03'
    assert salida['encontrados']['sesion_prueba']['fecha'] == '2024-01-02'
    assert salida['encontrados']['meses_prueba']['fecha'] == '2024-02-01'
    assert salida['encontrados']['ausencia_prueba']['fecha'] == '2024-02-01'


def test_volumen_alto_es_posible_sin_solapamientos(tmp_path):
    """Una jornada extensa con pistas distintas puede alcanzar metas altas."""
    ruta = tmp_path / 'privados.json'
    _escribir(ruta, [_regla('volumen_prueba', meta=400)])
    eventos, descripciones = _datos(400)
    salida = evaluar_logros(eventos, descripciones, UTC, {}, leer_logros_privados(ruta))
    assert salida['encontrados']['volumen_prueba']['fecha'] == '2024-01-01'


def test_actualizar_con_catalogo_local_es_idempotente(tmp_path, monkeypatch):
    """El logro local guarda la explicación sin conceder una recompensa de inventario."""
    ruta = tmp_path / 'logros_privados.json'
    _escribir(ruta, [_regla('local_prueba', meta=2, clase='ultrasecreto')])
    eventos, descripciones = _datos(2)
    monkeypatch.setattr(perfil_personal, 'obtener_datos_personales',
                        lambda *_: (eventos, {}))
    monkeypatch.setattr(perfil_personal, 'preparar', lambda *_: {})
    monkeypatch.setattr(perfil_personal, 'describir_canciones', lambda _: descripciones)
    monkeypatch.setattr(perfil_personal, 'incorporar_primeras_escuchas', lambda *_: None)
    identidad = tmp_path / 'identidad.json'
    primero = perfil_personal.ejecutar_identidad('actualizar', identidad, zona='UTC')
    segundo = perfil_personal.ejecutar_identidad('actualizar', identidad, zona='UTC')
    assert primero['logros_nuevos'] > 0 and segundo['logros_nuevos'] == 0
    datos, _ = leer_identidad(identidad)
    assert datos['logros']['local_prueba']['recompensas'] == {}
    assert datos['logros']['local_prueba']['explicacion'] == 'Meta local alcanzada'
