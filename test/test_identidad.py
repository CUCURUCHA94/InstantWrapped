"""Verifica perfiles, logros y recuerdos con escuchas sintéticas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from src.backend import cli
from src.backend.analisis import perfil_personal, personales
from src.backend.analisis.datos_personales import Escucha, describir_canciones
from src.backend.analisis.estado_personal import (
    cambiar_preferencias, guardar_identidad, identidad_vacia, inventario,
    leer_identidad, preferencias_en,
)
from src.backend.analisis.identidad_logros import (
    CATALOGO, conservar_logros, evaluar_logros, mostrar_logros,
)
from src.backend.analisis.resumen_personal import (
    obtener_capsula, resumir_calendario, resumir_meses,
)
from src.backend.analisis.sesiones_personales import preparar

ZONA = ZoneInfo('UTC')


def _datos():
    """Genera identidades locales y metadatos de catálogo sintéticos."""
    canciones = {}
    for i in range(1, 13):
        mbid = f'20000000-0000-4000-8000-{i:012d}'
        artista = f'30000000-0000-4000-8000-{i:012d}'
        canciones[i] = {'nombre': f'Pista {i}', 'artista_principal': f'Artista {i}',
            'enriquecida_api': True,
            'artistas_locales': [], 'albumes_locales': [{'id': 1,
                'nombre': 'Álbum sintético', 'tipo_album': 'album',
                'spotify_uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA'}], 'grabacion': mbid,
            'edicion': '10000000-0000-4000-8000-000000000001', 'estado': 'manual',
            'datos': {'mbid': mbid, 'duracion_ms': 120000,
                'primera_publicacion': '2024-02-29',
                'creditos': [{'mbid': artista, 'nombre': f'Artista {i}'}],
                'ediciones': [{'mbid': '10000000-0000-4000-8000-000000000001',
                              'titulo': 'Álbum sintético'}]},
            'entidades': {('wikidata', 'artista', artista): {
                'generos': [f'Q{i}'], 'paises_origen': [f'Q{i + 20}']}}}
    return canciones


def _evento(numero, dia, cancion):
    """Crea una escucha de dos minutos en una fecha conocida."""
    instante = datetime.combine(dia, datetime.min.time(), timezone.utc)
    return Escucha(numero, instante, cancion, 120000, 'web', False,
                   'playbtn', 'trackdone', False)


def _preparados():
    """Prepara una historia con descubrimientos y un retorno."""
    canciones = _datos()
    eventos = [_evento(1, date(2023, 1, 1), 1)]
    eventos += [_evento(i + 1, date(2024, 2, 20) + timedelta(days=i - 1), i)
                for i in range(1, 13)]
    preparar(eventos, canciones)
    return eventos, describir_canciones(canciones), canciones


def test_logros_ocultan_secretos_y_conservan_evidencia():
    """Los ultrasecretos no aparecen ni cuentan hasta descubrirse."""
    eventos, descripciones, _ = _preparados()
    evaluacion = evaluar_logros(eventos, descripciones, ZONA, {})
    vista = mostrar_logros(evaluacion['encontrados'], evaluacion['progreso'], date(2024, 3, 31))
    filas = {f['id']: f for f in vista['logros']}
    assert filas['artista_01']['fecha'] == '2024-02-29'
    antes = evaluar_logros(eventos[:10], descripciones, ZONA, {})
    assert antes['progreso']['artista_01'] == 9
    assert 'artista_01' not in antes['encontrados']
    assert filas['retorno_01']['progreso'] == 1 and not filas['retorno_01']['desbloqueado']
    assert filas['dia_bisiesto']['desbloqueado'] and filas['estreno_01']['desbloqueado']
    total = sum(clase != 'ultrasecreto' for clase, *_ in CATALOGO.values())
    assert vista['coleccion']['total'] == total
    assert vista['coleccion']['obtenidos'] <= total
    vacia = evaluar_logros([], descripciones, ZONA, {})
    inicial = mostrar_logros({}, vacia['progreso'], date(2023, 1, 1))
    secretos = [f for f in inicial['logros']
                if f['clase'] == 'secreto' and f['id'] != 'ocultos_pendientes']
    assert secretos and all('pista' in f and 'progreso' not in f for f in secretos)
    assert all(f['clase'] != 'ultrasecreto' for f in inicial['logros'])


def test_nuevas_metas_y_equivalencias_de_paises():
    eventos, fichas, _ = _preparados()
    fichas[1]['paises'] = ['wikidata:Q29', 'musicbrainz:ES', 'iso:ES']
    fichas[1]['generos'] = ['Q' + str(i) for i in range(1, 76)]
    resultado = evaluar_logros(eventos[:1], fichas, ZONA, {})
    assert resultado['progreso']['origen_04'] == 1
    assert CATALOGO['origen_04'][2] == 20
    assert 'genero_04' in resultado['encontrados']
    assert 'genero_05' not in resultado['encontrados']
    antiguo = {'genero_08': {'titulo': '60 géneros musicales', 'fecha': '2024-01-01'}}
    assert 'genero_08' not in conservar_logros(antiguo, resultado['encontrados'])


def test_album_completo_exige_lista_y_grabaciones_distintas():
    """Una lista incompleta o repetida no desbloquea el álbum."""
    eventos, descripciones, canciones = _preparados()
    album = canciones[1]['edicion']
    pistas = [canciones[i]['grabacion'] for i in (1, 2)]
    lista = {album: {'lista_completa': False, 'pistas': pistas}}
    def progreso():
        return evaluar_logros(eventos, descripciones, ZONA, lista)['progreso']['album_completo_01']

    assert progreso() == 0
    lista[album]['lista_completa'] = True
    assert progreso() == 1
    lista[album]['pistas'] = [pistas[0], pistas[0]]
    assert progreso() == 0


def test_conservar_logros_adelanta_fecha_y_limpia_premios_antiguos():
    """La fecha más antigua conserva su evidencia sin reactivar recompensas retiradas."""
    anterior = {'genero_01': {'fecha': '2024-02-20', 'clase': 'normal',
        'titulo': 'Primera', 'recompensas': {'avatar': 'nota'}, 'contexto': {'id': 'a'}}}
    nuevo = deepcopy(anterior)
    nuevo['genero_01'].update(fecha='2023-01-01', recompensas={'avatar': 'otro'},
                                   contexto={'id': 'b'})
    resultado = conservar_logros(anterior, nuevo)
    assert resultado['genero_01']['fecha'] == '2023-01-01'
    assert resultado['genero_01']['contexto'] == {'id': 'b'}
    assert resultado['genero_01']['recompensas'] == {}
    assert conservar_logros({'primera_cancion': anterior['genero_01']}, {}) == {}
    assert conservar_logros(resultado, {}) == resultado


def test_preferencias_persisten_y_respetan_fecha_y_bloqueo(tmp_path):
    """Las preferencias históricas y recompensas sobreviven a la lectura."""
    ruta = tmp_path / 'identidad.json'
    datos, huella = leer_identidad(ruta)
    assert huella is None and not ruta.exists()
    datos['logros']['antiguo'] = {'fecha': '2024-02-29', 'clase': 'normal',
        'titulo': 'Antiguo', 'recompensas': {'avatar': 'globo'}, 'contexto': {}}
    cambiar_preferencias(datos, date(2024, 3, 1), ranura='avatar', opcion='globo')
    cambiar_preferencias(datos, date(2024, 3, 1), tipo='artistas', valores=['A', ' A ', 'B'])
    guardar_identidad(ruta, datos, huella)
    leidos, huella = leer_identidad(ruta)
    assert preferencias_en(leidos, date(2024, 2, 29))['equipado']['avatar'] == 'nota'
    assert preferencias_en(leidos, date(2024, 3, 1))['declarados']['artistas'] == ['A', 'B']
    assert 'globo' in inventario(leidos, date(2024, 3, 1))['avatar']
    with pytest.raises(ValueError):
        cambiar_preferencias(leidos, date(2024, 2, 28), ranura='avatar', opcion='globo')
    with pytest.raises(ValueError):
        cambiar_preferencias(leidos, date(2024, 3, 2), ranura='avatar', opcion='desconocido')
    with pytest.raises(ValueError):
        guardar_identidad(ruta, leidos, 'huella_antigua')
    assert leer_identidad(ruta)[1] == huella


def test_archivo_ajeno_o_corrupto_no_se_sobrescribe(tmp_path):
    """Un archivo ajeno no se reemplaza aunque se intente guardar."""
    ruta = tmp_path / 'identidad.json'
    ruta.write_text('{"datos": {}}', encoding='utf-8')
    with pytest.raises(ValueError):
        leer_identidad(ruta)
    with pytest.raises(ValueError):
        guardar_identidad(ruta, identidad_vacia(), None)
    assert ruta.read_text(encoding='utf-8') == '{"datos": {}}'
    assert not (tmp_path / 'identidad.json.lock').exists()


def test_bloqueo_existente_se_conserva(tmp_path):
    """Otro proceso conserva su bloqueo y el archivo original."""
    ruta = tmp_path / 'identidad.json'
    bloqueo = tmp_path / 'identidad.json.lock'
    bloqueo.write_text('ocupado', encoding='utf-8')
    with pytest.raises(FileExistsError):
        guardar_identidad(ruta, identidad_vacia(), None)
    assert bloqueo.read_text(encoding='utf-8') == 'ocupado'
    assert not ruta.exists()


def test_perfil_historico_y_compartir_no_exponen_futuro():
    """El perfil corta el historial y las cartas omiten datos privados."""
    eventos, descripciones, _ = _preparados()
    estado = identidad_vacia()
    cambiar_preferencias(estado, date(2025, 1, 1), tipo='artistas', valores=['Privado'])
    perfil = perfil_personal.construir_perfil(eventos, descripciones, ZONA,
                                             date(2024, 2, 24), 2024, estado)
    assert perfil['evidencia']['escuchas_validas'] == 5
    assert perfil['evidencia']['artistas'] == 5
    assert perfil['favoritos_declarados']['artistas'] == []
    carta = perfil_personal.preparar_compartir(perfil)
    assert carta['nivel'] == 'social' and 'favoritos_declarados' not in carta
    assert all('id' not in f for f in carta['favoritos']['canciones'])
    assert 'contexto' not in carta and 'historia' not in carta
    assert 'favoritos' not in perfil_personal.preparar_compartir(perfil, 'basico')
    completa = perfil_personal.preparar_compartir(perfil, 'completo', True)
    assert 'indicadores' in completa and 'favoritos_declarados' in completa
    assert perfil['arquetipo_principal'] and perfil['arquetipo_secundario']
    anual = perfil_personal.construir_perfiles_anuales_web(
        eventos, descripciones, ZONA, date(2024, 2, 24))[-1]
    assert anual['personalidades'] == perfil['personalidades']
    assert anual['perfil'] == carta['arquetipo']
    assert anual['secundario'] == completa['arquetipo_secundario']


def test_favoritos_del_perfil_solo_usan_tiempos_positivos():
    """Una escucha sin tiempo no impide generar favoritos ni cambia la afinidad."""
    eventos, descripciones, canciones = _preparados()
    corte = date(2024, 3, 5)

    def favoritos():
        perfil = perfil_personal.construir_perfil(eventos, descripciones, ZONA, corte,
                                                 2024, identidad_vacia())
        return perfil['favoritos_calculados']

    anteriores = favoritos()
    assert anteriores['canciones']
    for i, ms in enumerate((None, 0, -1), start=1):
        evento = _evento(100 + i, date(2024, 3, 2 + i), i)
        evento.ms, evento.salto = ms, True
        eventos.append(evento)
    calidad = preparar(eventos, canciones)
    assert [calidad[k] for k in ('nulos', 'ceros', 'negativos')] == [1, 1, 1]
    assert favoritos() == anteriores


def test_anio_sin_muestra_y_comparacion_bisiesta():
    """Los periodos escasos evitan arquetipos y ajustan el 29 de febrero."""
    eventos, descripciones, _ = _preparados()
    perfil = perfil_personal.construir_perfil(eventos, descripciones, ZONA,
        date(2024, 2, 29), 2024, identidad_vacia())
    assert perfil['comparacion']['hasta'] == date(2023, 2, 28)
    corto = perfil_personal.construir_perfil(eventos, descripciones, ZONA,
        date(2023, 1, 1), 2023, identidad_vacia())
    assert corto['arquetipo_principal'] is None
    assert corto['comparacion']['cambios'] is None


def test_nostalgia_cuenta_escuchas_desde_365_dias_con_o_sin_pausa():
    """Un tema habitual aporta cada escucha elegible y un único regreso aporta una."""
    inicio = date(2025, 1, 1)
    hoy = inicio + timedelta(days=365)
    eventos = [_evento(1, inicio, 1), _evento(2, inicio, 2),
               _evento(3, hoy - timedelta(days=1), 1)]
    eventos.extend(_evento(i, hoy, 1) for i in range(4, 9))
    eventos.extend([_evento(9, hoy, 2), _evento(10, hoy, 3)])
    canciones = _datos()
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    medidas = perfil_personal.calcular_indicadores(
        eventos, descripciones, ZONA, hoy - timedelta(days=1), hoy)
    assert medidas['evidencia']['escuchas_de_canciones_antiguas'] == 6
    # La escucha del día 364 cuenta una vez por el regreso tras más de 180 días.
    assert medidas['evidencia']['regresos_adicionales'] == 1
    assert medidas['indicadores']['nostalgia'] == 7 / 8
    assert len(resumir_calendario(eventos, descripciones, ZONA, hoy)[-1]['redescubrimientos']) == 1


def test_radar_separa_intensidades_de_mediciones():
    inicio = date(2024, 1, 1)
    hoy = date(2026, 1, 1)
    eventos = [_evento(i, inicio + timedelta(days=i), 1) for i in range(5)]
    # Cinco artistas recurrentes y un invitado con solo dos escuchas.
    for i, pista in enumerate([1, 2, 3, 4, 5] * 3 + [6, 6]):
        eventos.append(_evento(i+5, hoy + timedelta(days=i), pista))
    canciones = _datos()
    preparar(eventos, canciones)
    m = perfil_personal.calcular_indicadores(
        eventos, describir_canciones(canciones), ZONA, hoy, hoy + timedelta(days=16))
    assert m['indicadores']['exploracion'] == .8
    assert m['indicadores']['fidelidad'] == round(15/17, 4)
    assert m['intensidades']['fidelidad'] == 1
    assert m['intensidades']['diversidad'] < m['indicadores']['diversidad']
    assert m['evidencia']['regresos_adicionales'] == 0
    assert m['indicadores']['nostalgia'] == round(3/17, 4)
    assert m['intensidades']['nostalgia'] == m['indicadores']['nostalgia']


def test_calendario_y_capsula_aniversario_y_retorno():
    """El calendario conserva aniversarios y retornos sin datos futuros."""
    canciones = _datos()
    eventos = [_evento(1, date(2020, 2, 29), 1),
               _evento(2, date(2021, 2, 28), 1),
               _evento(3, date(2022, 1, 1), 2)]
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    dias = resumir_calendario(eventos, descripciones, ZONA, date(2021, 2, 28), 2021)
    # La escucha termina a medianoche. Su tiempo corresponde al día previo.
    assert [(d['fecha'], d['tiempo_ms']) for d in dias] == [
        (date(2021, 2, 27), 120000), (date(2021, 2, 28), 0)]
    assert dias[1]['redescubrimientos'][0]['ausencia_dias'] >= 180
    assert resumir_meses(dias)[0]['escuchas_validas'] == 1
    capsula = obtener_capsula(eventos, descripciones, ZONA, date(2021, 2, 28))
    assert capsula == obtener_capsula(eventos, descripciones, ZONA, date(2021, 2, 28))
    assert capsula['recuerdo']['tipo'] in ('aniversario', 'redescubrimiento')
    assert capsula['candidatos'] == 2
    assert obtener_capsula([], descripciones, ZONA, date(2021, 1, 1))['recuerdo'] is None


def test_capsula_detecta_evolucion_con_muestra_suficiente():
    """Compara dos ventanas sin utilizar escuchas futuras."""
    canciones = _datos()
    inicio = date(2024, 1, 1)
    eventos = [_evento(i + 1, inicio + timedelta(days=i), 1 if i < 30 else 2)
               for i in range(61)]
    preparar(eventos, canciones)
    descripciones = describir_canciones(canciones)
    fecha = inicio + timedelta(days=59)
    capsula = obtener_capsula(eventos, descripciones, ZONA, fecha)
    assert capsula['recuerdo']['tipo'] == 'evolucion'
    assert capsula['recuerdo']['antes'] == 'Artista 1'
    assert capsula['recuerdo']['ahora'] == 'Artista 2'
    dias = resumir_calendario(eventos, descripciones, ZONA, fecha, 2024)
    assert len(dias) == 60 and len(resumir_meses(dias)) == 2


def test_actualizar_es_idempotente_y_consultas_no_escriben(tmp_path, monkeypatch):
    """Actualizar guarda logros una sola vez y consultar no modifica el archivo."""
    eventos, _, canciones = _preparados()
    monkeypatch.setattr(perfil_personal, 'obtener_datos_personales',
                        lambda *_: (deepcopy(eventos), deepcopy(canciones)))
    ruta = tmp_path / 'identidad.json'
    opciones = perfil_personal.OpcionesIdentidad(fecha=date(2024, 3, 1))
    perfil_personal.ejecutar_identidad('logros', ruta, zona='UTC', opciones=opciones)
    assert not ruta.exists()
    primero = perfil_personal.ejecutar_identidad('actualizar', ruta, zona='UTC')
    segundo = perfil_personal.ejecutar_identidad('actualizar', ruta, zona='UTC')
    assert primero['logros_nuevos'] > 0 and segundo['logros_nuevos'] == 0
    opciones = perfil_personal.OpcionesIdentidad(ranura='avatar', opcion='corchea')
    with pytest.raises(ValueError, match='recompensa no está disponible'):
        perfil_personal.ejecutar_identidad('equipar', ruta, zona='UTC', opciones=opciones)
    opciones = perfil_personal.OpcionesIdentidad(ranura='avatar', opcion='nota')
    perfil_personal.ejecutar_identidad('equipar', ruta, zona='UTC', opciones=opciones)
    assert leer_identidad(ruta)[0]['preferencias'][-1]['equipado']['avatar'] == 'nota'
    opciones = perfil_personal.OpcionesIdentidad(fecha=date(2023, 1, 1))
    antiguos = perfil_personal.ejecutar_identidad('logros', ruta, zona='UTC', opciones=opciones)
    assert not next(f for f in antiguos['logros'] if f['id'] == 'artista_01')['desbloqueado']
    ocultos = {f['id'] for f in antiguos['logros'] if f['clase'] == 'ultrasecreto'}
    assert ocultos == {'cambio_de_anio'}
    personal = perfil_personal.ejecutar_identidad('personalizacion', ruta, zona='UTC',
                                                   opciones=opciones)
    assert personal['equipado']['avatar'] == 'nota'
    with pytest.raises(ValueError):
        opciones = perfil_personal.OpcionesIdentidad(fecha=date(9999, 1, 1))
        perfil_personal.ejecutar_identidad('perfil', ruta, zona='UTC', opciones=opciones)


def test_cli_identidad_transmite_opciones(monkeypatch, capsys):
    """La CLI separa las preferencias declaradas y los niveles de carta."""
    llamadas = []
    def ejecutar(*args, **kwargs):
        llamadas.append((args, kwargs))
        return {'ok': True}
    monkeypatch.setattr(cli, 'ejecutar_identidad', ejecutar)
    assert cli.main(['identidad', 'declarar', '--tipo', 'artistas', '--valor', 'A']) == 0
    assert llamadas[-1][0][-1].valores == ['A']
    assert cli.main(['identidad', 'compartir', '--nivel', 'basico']) == 0
    assert llamadas[-1][0][-1].nivel == 'basico'
    assert '"ok": true' in capsys.readouterr().out


def test_metas_albumes_y_colaboraciones_recalculan_premios_antiguos():
    for prefijo, metas in [('album', [15, 30, 60, 100, 150, 250, 350, 500]),
                           ('colaboracion', [10, 50, 100, 250, 500, 1000, 2500, 5000])]:
        assert [CATALOGO[f'{prefijo}_{n:02d}'][2] for n in range(1, 9)] == metas
    anteriores = {'album_08': {'titulo': '150 álbumes distintos'},
                  'colaboracion_08': {'titulo': '1.000 colaboraciones distintas'}}
    assert conservar_logros(anteriores, {}) == {}


def _albumes_spotify():
    eventos, _, canciones = _preparados()
    for i, cancion in canciones.items():
        cancion.update(grabacion=None, edicion=None)
        album = cancion['albumes_locales'][0]
        album.update(spotify_uri='spotify:album:' + ('A' if i <= 6 else 'B') * 22,
                     total_pistas=6, disco=1 + (i - 1) % 6 // 3, numero=1 + (i - 1) % 3)
    return eventos, describir_canciones(canciones)


def test_completos_sin_manifiesto_misma_regla_en_logros_e_informe():
    eventos, fichas = _albumes_spotify()
    for seleccion, total in [(eventos[:-1], 1), (eventos, 2)]:
        evaluacion = evaluar_logros(seleccion, fichas, ZONA, {})
        assert evaluacion['progreso']['album_completo_08'] == total
        informe = personales.obtener_albumes(seleccion, seleccion, fichas, {}, ZONA, 10)
        assert sum(a['cobertura']['nivel'] == 'completado' for a in informe['albumes']) == total
    assert evaluacion['encontrados']['album_completo_01']['fecha'] == eventos[-1].instante.date().isoformat()
    eventos[-1].valido = False
    assert evaluar_logros(eventos, fichas, ZONA, {})['progreso']['album_completo_08'] == 1


@pytest.mark.parametrize('cambio', [{'total_pistas': None}, {'total_pistas': 7}, {'disco': 3},
                                    {'numero': 2}, {'numero': 4}, {'numero': True}])
def test_completos_omite_posiciones_inciertas(cambio):
    eventos, fichas = _albumes_spotify()
    fichas[12]['album'].update(cambio)
    resultado = evaluar_logros(eventos, fichas, ZONA, {})
    assert resultado['progreso']['album_completo_08'] == 1
    assert resultado['progreso']['album_08'] == 2


def test_completos_no_mezcla_ediciones_o_grabaciones_repetidas():
    eventos, fichas = _albumes_spotify()
    fichas[1]['cancion']['id'] = fichas[2]['cancion']['id']
    fichas[12]['album']['edicion'] = 'otra'
    lista = {'otra': {'lista_completa': True, 'pistas': ['xyz']}}
    assert evaluar_logros(eventos, fichas, ZONA, lista)['progreso']['album_completo_08'] == 0
