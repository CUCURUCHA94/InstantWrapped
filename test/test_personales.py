"""Comprueba los bloques personales con historiales sintéticos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
import json
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from src.backend import cli
from src.backend.analisis.datos_personales import Escucha, describir_canciones, leer_ediciones
from src.backend.analisis.estado_personal import leer_estado
from src.backend.analisis.perfil_personal import construir_perfiles_anuales_web
from src.backend.analisis import personales
from src.backend.analisis.resumen_personal import (
    obtener_rankings, obtener_records, obtener_tendencias, resumir_calendario, resumir_meses,
)
from src.backend.analisis.sesiones_personales import obtener_sesiones, preparar

UTC = timezone.utc
ZONA = ZoneInfo('Europe/Madrid')
GRABACION_A = '20000000-0000-4000-8000-000000000001'
GRABACION_B = '20000000-0000-4000-8000-000000000002'
EDICION = '10000000-0000-4000-8000-000000000001'
ARTISTA = '30000000-0000-4000-8000-000000000001'


def _canciones() -> dict:
    """Construye dos pistas enlazadas a una edición de ejemplo."""
    base = {'artista_principal': 'A', 'artistas_locales': [], 'enriquecida_api': True,
            'albumes_locales': [{'id': 1, 'nombre': 'Álbum', 'tipo_album': 'album',
                'spotify_uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA'}],
            'edicion': EDICION, 'estado': 'manual',
            'entidades': {('wikidata', 'artista', ARTISTA): {
                'generos': ['Q1', 'Q2'], 'paises_origen': ['Q3']}}}
    return {i: {**deepcopy(base), 'nombre': nombre, 'grabacion': grabacion,
                'datos': {'mbid': grabacion, 'duracion_ms': duracion,
                    'primera_publicacion': '1995',
                    'creditos': [{'mbid': ARTISTA, 'nombre': 'A'}],
                    'ediciones': [{'mbid': EDICION, 'titulo': 'Álbum'}]}}
            for i, nombre, grabacion, duracion in (
                (1, 'A', GRABACION_A, 120000), (2, 'B', GRABACION_B, 15000))}


def _evento(ident: int, instante: str, cancion: int = 1,
            ms: int | None = 120000, fin: str = 'trackdone',
            salto: bool | None = False) -> Escucha:
    """Crea un evento con una marca que conserva su desplazamiento."""
    return Escucha(ident, datetime.fromisoformat(instante), cancion, ms, 'web',
                   salto, 'playbtn', fin, True)


def test_secuencia_filtra_sin_unir_pistas_intermedias():
    """Una pista breve rompe el bucle y el cambio de día conserva la sesión."""
    eventos = [
        _evento(1, '2025-12-31T23:59:00+00:00'),
        _evento(2, '2026-01-01T00:01:00+00:00'),
        _evento(3, '2026-01-01T00:01:05+00:00', 2, 5000, 'fwdbtn'),
        _evento(4, '2026-01-01T00:03:05+00:00'),
        _evento(5, '2026-01-01T00:03:20+00:00', 2, 15000),
        _evento(6, '2026-01-01T00:04:00+00:00', 1, None),
        _evento(7, '2026-01-01T00:05:00+00:00', 2, -1),
        _evento(8, '2026-01-01T00:06:00+00:00', 2, 0),
    ]
    calidad = preparar(eventos, _canciones())
    assert [e.valido for e in eventos[:5]] == [True, True, False, True, True]
    assert [e.bucle for e in eventos[:5]] == [False, True, False, False, False]
    assert len({e.sesion for e in eventos[:5]}) == 1
    assert calidad['breves'] == 1
    assert (calidad['nulos'], calidad['negativos'], calidad['ceros']) == (1, 1, 1)
    assert eventos[4].completo is True


def test_bucle_conserva_limite_de_pausa_y_solapamiento():
    """Sesenta segundos y el solapamiento cuentan; sesenta y uno no."""
    eventos = [
        _evento(1, '2025-01-01T10:00:00+00:00', ms=30000),
        _evento(2, '2025-01-01T10:01:30+00:00', ms=30000),
        _evento(3, '2025-01-01T10:03:01+00:00', ms=30000),
        _evento(4, '2025-01-01T10:03:31+00:00', ms=30000),
    ]
    preparar(eventos, _canciones())
    assert [e.pausa_ms for e in eventos] == [None, 60000, 61000, 0]
    assert [e.bucle for e in eventos] == [False, True, False, True]


def test_bucle_exige_misma_grabacion_consecutiva():
    """A-B-A no es un bucle; después una repetición contigua de A sí lo es."""
    eventos = [
        _evento(1, '2025-01-01T10:00:00+00:00', 1, 30000),
        _evento(2, '2025-01-01T10:01:00+00:00', 2, 15000),
        _evento(3, '2025-01-01T10:02:00+00:00', 1, 30000),
        _evento(4, '2025-01-01T10:03:00+00:00', 1, 30000),
    ]
    preparar(eventos, _canciones())
    assert [e.bucle for e in eventos] == [False, False, False, True]


def test_record_diario_separa_medianoche_y_une_solapes_sin_perder_escuchas():
    eventos = [
        _evento(1, '2025-01-01T23:59:30+01:00', ms=30000),
        _evento(2, '2025-01-02T00:01:00+01:00'),
        _evento(3, '2025-01-02T00:01:00+01:00'),
        _evento(4, '2025-01-02T00:02:00+01:00'),
        _evento(5, '2025-01-02T00:02:05+01:00', ms=5000)]
    preparar(eventos, _canciones())
    fichas = describir_canciones(_canciones())
    records = obtener_records(eventos, eventos, fichas, ZONA, 5)
    assert records['dias_por_tiempo'] == [
        {'fecha': date(2025, 1, 2), 'tiempo_ms': 125000, 'reproducciones': 3},
        {'fecha': date(2025, 1, 1), 'tiempo_ms': 60000, 'reproducciones': 1}]
    assert records['sesiones_por_tiempo'][0]['tiempo_ms'] == 395000
    dias = resumir_calendario(eventos, fichas, ZONA, date(2025, 1, 2))
    assert [d['tiempo_ms'] for d in dias] == [60000, 125000]
    assert resumir_meses(dias)[0]['tiempo_ms'] == 185000
    assert resumir_calendario(eventos, fichas, ZONA, date(2025, 1, 1))[0]['tiempo_ms'] == 30000
    limitados = obtener_records(eventos, eventos[1:], fichas, ZONA, 5, desde=date(2025, 1, 2))
    assert limitados['dias_por_tiempo'] == records['dias_por_tiempo'][:1]


@pytest.mark.parametrize('medianoche,horas', [
    ('2025-03-31T00:00:00+02:00', 23), ('2025-10-27T00:00:00+01:00', 25)])
def test_record_diario_respeta_el_cambio_de_hora(medianoche, horas):
    dia = datetime.fromisoformat(medianoche).date() - timedelta(days=1)
    eventos = [_evento(1, medianoche, ms=horas * 3600000)]
    preparar(eventos, _canciones())
    records = obtener_records(eventos, eventos, describir_canciones(_canciones()), ZONA, 5, desde=dia)
    assert records['dias_por_tiempo'] == [
        {'fecha': dia, 'tiempo_ms': horas * 3600000, 'reproducciones': 0}]
    assert records['dias_por_reproducciones'][0]['fecha'] == dia + timedelta(days=1)


def test_record_de_sesiones_ordena_todo_el_historial_por_tiempo_musical():
    """El Top 5 puede incluir una sesión antigua y suma música, no las pausas."""
    inicio = datetime.fromisoformat('2025-01-01T00:00:00+00:00')
    eventos = [_evento(i, (inicio + timedelta(minutes=4 * (i - 1))).isoformat(), ms=60000)
               for i in range(1, 5)]
    siguiente = inicio + timedelta(minutes=22)
    eventos.extend(_evento(i, (siguiente + timedelta(minutes=10 * (i - 5))).isoformat(), ms=30000)
                   for i in range(5, 23))
    preparar(eventos, _canciones())
    salida = obtener_records(eventos, eventos, describir_canciones(_canciones()), ZONA, 5)
    sesiones = salida['sesiones_por_tiempo']
    assert len(sesiones) == 5
    assert sesiones[0]['tiempo_ms'] == 240000
    assert sesiones[0]['escuchas'] == 4
    assert sesiones[0]['inicio'].date() == date(2025, 1, 1)


def test_perfil_anual_exige_cobertura_previa_y_conserva_muestra_pequena():
    """Exploración usa su mínimo de historial y los indicadores parciales siguen visibles."""
    canciones = _canciones()
    eventos = [
        *[_evento(i, f'2024-10-0{day}T10:00:00+00:00', ms=30000)
          for i, day in enumerate((3, 4, 5, 5, 5), 1)],
        _evento(6, '2025-01-02T10:00:00+00:00', ms=30000),
        _evento(7, '2025-01-03T10:00:00+00:00', ms=30000),
        _evento(8, '2025-01-04T10:00:00+00:00', ms=30000),
    ]
    preparar(eventos, canciones)
    perfiles = construir_perfiles_anuales_web(
        eventos, describir_canciones(canciones), ZONA, date(2025, 1, 4))
    perfil = perfiles[-1]
    assert perfil['evidencia']['escuchas_previas'] == 5
    assert perfil['evidencia']['dias_previos'] == 3
    assert 'exploracion' in perfil['disponibles']
    assert perfil['perfil'] == 'Perfil en formación'
    assert perfil['indicadores']['fidelidad'] is not None

    pocos_previos = eventos[3:]
    preparar(pocos_previos, canciones)
    parcial = construir_perfiles_anuales_web(
        pocos_previos, describir_canciones(canciones), ZONA, date(2025, 1, 4))[-1]
    assert 'exploracion' not in parcial['disponibles']
    assert parcial['indicadores']['exploracion'] is None
    assert 'nostalgia' not in parcial['disponibles']
    assert any('90 días previos' in aviso for aviso in parcial['avisos'])


def test_reparto_no_borra_la_validez_ni_desplaza_el_inicio():
    eventos = [replace(_evento(i, '2025-01-02T10:00:00+00:00', ms=20000),
                       ms_original=80000, ms_tramo=40000) for i in [1, 2]]
    preparar(eventos, _canciones())
    assert all(e.valido for e in eventos)
    assert sum(e.ms for e in eventos) == 40000
    assert eventos[1].bucle
    dias = resumir_calendario(eventos, describir_canciones(_canciones()), ZONA, date(2025, 1, 2))
    assert dias[0]['tiempo_ms'] == 40000


def test_constancia_separa_dias_activos_de_intensidad():
    """Treinta segundos son un día activo y aportan 1/240 del máximo diario."""
    eventos = [_evento(i, f'2025-01-0{i}T12:00:00+00:00', ms=ms)
               for i, ms in enumerate((30000, 900000, 1800000, 3600000, 30000), 1)]
    canciones = _canciones()
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    anual = construir_perfiles_anuales_web(eventos, descripciones, ZONA, date(2025, 1, 5))[0]
    assert anual['indicadores']['constancia'] == 1
    assert anual['constancia_ponderada'] == round((.875 + 2 / 240) / 5, 4)
    assert anual['intensidades']['constancia'] == anual['constancia_ponderada']
    assert anual['perfil'] == anual['personalidades'][0]['nombre']
    assert anual['secundario'] == anual['personalidades'][1]['nombre']
    assert anual['indicadores']['exploracion'] is None
    assert anual['indicadores']['nostalgia'] is None
    assert 'Viajero temporal' not in {p['nombre'] for p in anual['personalidades']}


def test_perfil_sin_creditos_no_inventa_fidelidad_ni_diversidad():
    """Sin artistas, constancia y repeticiones no bastan para dar una identidad."""
    eventos = [_evento(i, f'2025-01-0{i}T10:00:00+00:00') for i in range(1, 6)]
    canciones = _canciones()
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    descripciones[1]['artistas'] = []
    anual = construir_perfiles_anuales_web(eventos, descripciones, ZONA, date(2025, 1, 5))[0]
    assert anual['perfil'] == 'Perfil en formación'
    assert anual['personalidades'] == []
    assert anual['indicadores']['fidelidad'] is anual['indicadores']['diversidad'] is None


def test_pausas_y_horario_de_verano():
    """Calcula pausas sobre instantes reales en el cambio de hora."""
    eventos = [_evento(1, '2025-03-30T01:59:00+01:00', ms=30000),
               _evento(2, '2025-03-30T03:01:00+02:00', ms=30000),
               _evento(3, '2025-03-30T03:08:00+02:00', ms=30000)]
    preparar(eventos, _canciones())
    assert eventos[1].pausa_ms == 90000
    assert eventos[0].sesion == eventos[1].sesion
    assert eventos[2].sesion != eventos[1].sesion
    salida = obtener_sesiones(eventos, eventos[1:], ZONA, date(2025, 3, 30))
    assert salida['horas'] == {3: 2}
    assert salida['grupos']['sesion'][0]['pausas_ms'] == 90000
    assert salida['ventanas']['7']['actual']['sesiones_iniciadas'] == 2
    limitada = obtener_sesiones(eventos, eventos[1:], ZONA, date(2025, 3, 30), limite=1)
    assert limitada['totales_grupos']['sesion'] == 2
    assert len(limitada['grupos']['sesion']) == 1
    assert limitada['grupos']['sesion'][0]['id'] == eventos[2].sesion


def test_duos_por_canciones_antes_del_limite():
    """Repetir una grabación no aumenta el número de canciones distintas."""
    fichas = {i: {'album': None, 'cancion': {'id': i},
                  'artistas': [{'id': a, 'nombre': a, 'rol': 'artista'} for a in par]}
              for i, par in enumerate(('AB', 'AC', 'AC'), 1)}
    eventos = [replace(_evento(i, f'2025-01-01T00:{i:02d}:00+00:00', pista), valido=True)
               for i, pista in enumerate((1, 1, 1, 1, 2, 2, 3), 1)]
    datos = personales.obtener_albumes(eventos, eventos, fichas, {}, ZONA, 1)
    assert [p['artistas'] for p in datos['duos']] == [['A', 'B']]
    assert [(p['artistas'], p['canciones']) for p in datos['duos_por_canciones']] == [
        (['A', 'C'], 2)]


def test_albumes_no_reutiliza_escuchas_y_exige_lista_completa():
    """Distingue cobertura, orden y sesiones con una lista explícita."""
    canciones = _canciones()
    eventos = [_evento(i, f'2025-01-01T00:{i:02d}:00+00:00', c,
                       120000 if c == 1 else 15000)
               for i, c in enumerate((1, 2, 1, 2), 1)]
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    lista = {EDICION: {'pistas': [GRABACION_A, GRABACION_B],
                       'lista_completa': True, 'tipo': 'estandar', 'version': '1'}}
    def primer_album():
        resultado = personales.obtener_albumes(eventos, eventos, descripciones, lista, ZONA, 10)
        return resultado['albumes'][0]

    album = primer_album()
    assert album['cobertura']['proporcion'] == 1
    assert album['ciclos']['cobertura'] == 2
    assert album['ciclos']['orden_original'] == 2
    assert album['ciclos']['escucha_integra'] == 2
    assert album['escucha_integra'] is True
    lista[EDICION]['lista_completa'] = False
    parcial = primer_album()
    assert parcial['cobertura'] is None and parcial['ciclos'] is None


def test_orden_de_album_se_rompe_con_evento_invalido():
    """Una escucha omitida no crea un orden original aparente."""
    canciones = _canciones()
    eventos = [_evento(1, '2025-01-01T00:01:00+00:00'),
               _evento(2, '2025-01-01T00:02:00+00:00', 2, 0),
               _evento(3, '2025-01-01T00:03:00+00:00', 2, 15000)]
    preparar(eventos, canciones)
    lista = {EDICION: {'pistas': [GRABACION_A, GRABACION_B],
                       'lista_completa': True, 'tipo': 'estandar', 'version': '1'}}
    album = personales.obtener_albumes(eventos, [e for e in eventos if e.ms],
                            describir_canciones(canciones), lista, ZONA, 10)['albumes'][0]
    assert album['ciclos']['cobertura'] == 1
    assert album['ciclos']['orden_original'] == 0


def test_rankings_diversidad_y_datos_ausentes():
    """Expone cobertura, pesos y reparto de atributos múltiples."""
    canciones = _canciones()
    eventos = [_evento(1, '2025-01-01T10:00:00+00:00'),
               _evento(2, '2025-01-02T10:00:00+00:00', 2, 15000)]
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    rankings = obtener_rankings(eventos, descripciones, ZONA, 2, 10)
    assert sum(rankings['pesos_provisionales'].values()) == 100
    assert rankings['rankings']['canciones']['diagnostico_pesos']['muestras_pequenas'] == 2
    diversidad = personales.obtener_diversidad(eventos, descripciones, ZONA, 10)
    assert diversidad['diversidad']['generos']['numero_efectivo'] == pytest.approx(2)
    assert diversidad['diversidad']['paises_origen']['cobertura'] == 1
    assert diversidad['pasaporte'][0]['artistas'] == 1
    assert diversidad['diversidad']['idiomas_obra']['desconocidos'] == 2


def test_las_tres_clasificaciones_de_favoritos_admiten_cien_resultados():
    """El límite de la web cubre Escuchas, Tiempo y Afinidad sin cambiar el top común."""
    descripciones = {
        i: {
            'cancion': {'id': i, 'nombre': f'Canción {i}', 'duracion_ms': 120000},
            'artistas': [{'id': i, 'nombre': f'Artista {i}'}],
            'album': {'id': i, 'nombre': f'Álbum {i}'},
        }
        for i in range(1, 106)
    }
    eventos = [replace(_evento(i, f'2025-01-{(i - 1) % 28 + 1:02d}T10:00:00+00:00', i,
                              30000 + i), valido=True, completo=True)
               for i in range(1, 106)]
    rankings = obtener_rankings(eventos, descripciones, ZONA, 28, 5,
                                limite_favoritos=100)['rankings']
    for categoria in ('artistas', 'canciones', 'albumes'):
        assert len(rankings[categoria]['favoritos_estimados']) == 100
        assert len(rankings[categoria]['por_reproducciones']) == 100
        assert len(rankings[categoria]['por_tiempo']) == 100
        assert rankings[categoria]['diagnostico_pesos']['candidatos'] == 105


def test_tendencias_no_usan_futuro_y_distinguen_desde_cero():
    """Compara ventanas equivalentes sin incluir fechas posteriores al corte."""
    canciones = _canciones()
    eventos = [_evento(1, '2025-01-01T10:00:00+00:00'),
               _evento(2, '2025-01-09T10:00:00+00:00', 2, 15000)]
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    salida = obtener_tendencias(eventos, eventos[:1], descripciones, ZONA,
                                date(2025, 1, 7), 10)
    ventana = salida['ventanas']['7']
    assert ventana['desde_anterior'] == date(2024, 12, 25)
    assert ventana['tipos']['canciones']['subidas'][0]['desde_cero'] is True
    assert ventana['tipos']['canciones']['subidas'][0]['crecimiento_porcentaje'] is None
    assert len(salida['etapas_historicas']) == 3
    records = obtener_records(eventos[:1], eventos[:1], descripciones, ZONA, 10)
    assert records['cobertura_completa_del_historial'] is None


@pytest.mark.parametrize('bloque', personales.BLOQUES)
def test_estado_incremental_equivale_a_recalculo_tras_insercion_tardia(
        bloque, tmp_path, monkeypatch):
    """Una importación tardía invalida el sufijo y conserva el resultado completo."""
    canciones = _canciones()
    origen = [_evento(1, '2025-01-01T10:00:00+00:00'),
              _evento(3, '2025-01-01T10:04:00+00:00')]
    monkeypatch.setattr(personales, 'obtener_datos_personales',
                        lambda *_: (deepcopy(origen), deepcopy(canciones)))
    estado = tmp_path / (bloque + '.json')
    personales.obtener_estadisticas_personales(bloque, estado=estado)
    origen.insert(1, _evento(2, '2025-01-01T10:02:00+00:00', 2, 15000))
    incremental = personales.obtener_estadisticas_personales(bloque, estado=estado)
    completo = personales.obtener_estadisticas_personales(bloque, estado=estado, recalcular=True)
    assert incremental['secuencia'] == {'reutilizados': 1, 'recalculados': 2}
    assert incremental['resultado'] == completo['resultado']
    assert personales.ultimo_resultado(bloque, estado)['estado'] == 'ultimo_coherente'
    guardado, _ = leer_estado(estado)
    assert guardado is not None and guardado['resultado']['bloque'] == bloque


def test_estado_conserva_ultimo_resultado_si_falla(tmp_path, monkeypatch):
    """Un fallo de lectura mantiene el estado coherente anterior."""
    monkeypatch.setattr(personales, 'obtener_datos_personales',
                        lambda *_: ([_evento(1, '2025-01-01T10:00:00+00:00')], _canciones()))
    estado = tmp_path / 'sesiones.json'
    personales.obtener_estadisticas_personales('sesiones', estado=estado)
    anterior = estado.read_bytes()
    def fallar(*_):
        raise RuntimeError('fallo simulado')
    monkeypatch.setattr(personales, 'obtener_datos_personales', fallar)
    with pytest.raises(RuntimeError):
        personales.obtener_estadisticas_personales('sesiones', estado=estado)
    assert estado.read_bytes() == anterior


def test_cli_personales_y_zona_invalida(monkeypatch, capsys):
    """La CLI transmite opciones y rechaza zonas desconocidas."""
    monkeypatch.setattr(cli, 'obtener_estadisticas_personales', lambda *a, **k: {'ok': True})
    assert cli.main(['personales', 'sesiones']) == 0
    assert '"ok": true' in capsys.readouterr().out
    with pytest.raises(SystemExit) as error:
        cli.main(['personales', 'sesiones', '--zona', 'Zona/Inexistente'])
    assert error.value.code == 2


def test_manifiesto_rechaza_posiciones_duplicadas(tmp_path):
    """Evita contar dos veces una posición de edición."""
    pista = {'disco': 1, 'numero': 1, 'grabacion': GRABACION_A}
    datos = {'formato': 1, 'fuente': 'musicbrainz', 'licencia': 'CC0-1.0', 'version': '1',
             'ediciones': [{'mbid': EDICION, 'titulo': 'A', 'tipo': 'estandar',
                           'lista_completa': True, 'pistas': [pista, pista]}]}
    ruta = tmp_path / 'ediciones.json'
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    with pytest.raises(ValueError):
        leer_ediciones(ruta)


def test_jerarquia_generos_reparte_y_rechaza_ciclos(tmp_path):
    """Conserva el peso de géneros compartidos y rechaza ciclos."""
    ruta = tmp_path / 'generos.json'
    datos = {'formato': 1, 'fuente': 'wikidata', 'licencia': 'CC0-1.0',
             'version': '1', 'padres': {'Q1': ['Q4'], 'Q2': ['Q4'], 'Q4': ['Q5']}}
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    jerarquia = personales.leer_jerarquia_generos(ruta)
    eventos = [_evento(1, '2025-01-01T10:00:00+00:00')]
    canciones = _canciones()
    preparar(eventos, canciones)
    salida = personales.obtener_diversidad(
        eventos, describir_canciones(canciones), ZONA, 10, jerarquia)
    niveles = salida['jerarquia_generos']['niveles']
    assert niveles['1']['distribucion'][0]['valor'] == 'Q4'
    assert niveles['1']['cobertura'] == pytest.approx(1)
    assert niveles['2']['distribucion'][0]['valor'] == 'Q5'
    datos['padres']['Q5'] = ['Q1']
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    with pytest.raises(ValueError):
        personales.leer_jerarquia_generos(ruta)
