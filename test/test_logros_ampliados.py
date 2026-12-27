"""Comprueba los hitos nuevos y sus límites de evidencia."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.identidad_catalogo_logros import (
    CATALOGO, METAS, REGLAS, SECRETOS, ULTRASECRETOS,
)
from src.backend.analisis.identidad_logros import evaluar_logros, mostrar_logros

UTC = ZoneInfo('UTC')


def _descripcion(numero):
    """Construye identidades independientes con metadatos conocidos."""
    return {'cancion': {'id': f'mb:{numero}', 'nombre': f'Pista {numero}',
                        'duracion_ms': 60000, 'primera_publicacion': None},
            'artistas': [{'id': f'a:{numero}', 'nombre': f'Artista {numero}'},
                         {'id': 'a:invitado', 'nombre': 'Invitado'}],
            'album': {'id': f'al:{numero}', 'nombre': f'Álbum {numero}', 'edicion': None},
            'generos': {f'g:{numero}'}, 'paises': [f'p:{numero}'],
            'anio_primera_publicacion': 1980 + numero % 4 * 10}


def _escucha(numero, instante, cancion, sesion=1, ms=60000, valido=True):
    """Crea una escucha con sesión y validez explícitas."""
    return Escucha(numero, instante, cancion, ms, 'web', False, 'playbtn',
                   'trackdone', False, valido=valido, sesion=sesion)


def test_catalogo_consistente_y_extras():
    """Cada familia tiene ocho niveles y los extras se clasifican por visibilidad."""
    filas = [fila for grupo in METAS.values() for fila in grupo]
    assert len(filas) == 192 and all(len(grupo) == 8 for grupo in METAS.values())
    assert len(REGLAS) == len(CATALOGO) == 200 and REGLAS.keys() == CATALOGO.keys()
    assert set(SECRETOS).isdisjoint(ULTRASECRETOS)
    assert ULTRASECRETOS == {'cambio_de_anio', 'ultimo_minuto', 'dia_bisiesto'}
    assert all(not fila[3] for fila in CATALOGO.values())
    assert CATALOGO['hora_espejo'][0] == 'secreto'
    assert all(fila[2] > 0 for fila in CATALOGO.values())


def test_hitos_distintos_y_orden_cronologico():
    """Los hitos se fechan al cruzar el umbral aunque la entrada esté desordenada."""
    inicio = datetime(2024, 1, 1, tzinfo=timezone.utc)
    descripciones = {i: _descripcion(i) for i in range(1, 3001)}
    eventos = [_escucha(i, inicio + timedelta(minutes=i), i) for i in descripciones]
    salida = evaluar_logros(list(reversed(eventos)), descripciones, UTC, {})
    logros = salida['encontrados']
    for clave, indice in (('cancion_01', 100), ('cancion_04', 2000),
                          ('album_01', 15), ('genero_03', 5), ('colaboracion_02', 25)):
        assert logros[clave]['fecha'] == eventos[indice - 1].instante.date().isoformat()
    assert logros['decada_04']['contexto']['anio'] == 1980
    assert salida['progreso']['artista_01'] == 10
    assert salida['progreso']['cancion_05'] == 3000 and 'cancion_05' not in logros
    assert logros['cancion_sesion_01']['clase'] == 'normal'


def test_dias_racha_repeticiones_y_zona():
    """Varias escuchas en un día solo suman un día para cada identidad."""
    inicio = datetime(2024, 1, 1, 0, 30, tzinfo=timezone.utc)
    eventos = []
    for i in range(50):
        instante = inicio + timedelta(days=i)
        eventos.extend([_escucha(i * 2, instante, 1),
                        _escucha(i * 2 + 1, instante + timedelta(minutes=5), 1)])
    salida = evaluar_logros(eventos, {1: _descripcion(1)}, UTC, {})
    logros = salida['encontrados']
    assert logros['dia_por_cancion_01']['fecha'] == '2024-01-01'
    assert logros['dia_por_cancion_02']['fecha'] == '2024-01-07'
    assert logros['dia_por_artista_02']['fecha'] == '2024-01-07'
    assert logros['racha_03']['fecha'] == '2024-01-30'
    assert logros['noche_01']['fecha'] == '2024-01-01'
    assert salida['progreso']['minuto_02'] == 100
    assert salida['progreso']['cancion_01'] == 1
    assert 'manana_01' not in logros
    local = evaluar_logros(eventos, {1: _descripcion(1)}, ZoneInfo('America/New_York'), {})
    assert local['encontrados']['dia_por_cancion_02']['fecha'] == '2024-01-06'
    assert 'noche_01' not in local['encontrados']


def test_racha_se_interrumpe_y_sesiones_no_se_mezclan():
    """Las pausas de días y las sesiones distintas no suman una racha o sesión."""
    inicio = datetime.combine(date(2024, 1, 1), time(12), timezone.utc)
    descripciones = {i: _descripcion(i) for i in range(1, 16)}
    eventos = [_escucha(i, inicio + timedelta(minutes=i), i, sesion=1 if i < 15 else 2)
               for i in descripciones]
    eventos += [_escucha(16, inicio + timedelta(days=2), 1),
                _escucha(17, inicio + timedelta(days=3), 1),
                _escucha(18, inicio + timedelta(days=4), 1)]
    salida = evaluar_logros(eventos, descripciones, UTC, {})
    assert salida['progreso']['cancion_sesion_02'] == 14
    assert 'cancion_sesion_02' not in salida['encontrados']
    assert salida['encontrados']['artista_dia_02']['fecha'] == '2024-01-01'
    assert 'racha_02' not in salida['encontrados']
    assert salida['progreso']['racha_02'] == 3


def test_meses_anios_y_reencuentros_distintos():
    """Los retornos y periodos se cuentan una vez por identidad o periodo."""
    descripciones = {i: _descripcion(i) for i in range(1, 27)}
    eventos = []
    for mes in range(60):
        instante = datetime(2020 + mes // 12, mes % 12 + 1, 1, 6, tzinfo=timezone.utc)
        pistas = range(1, 26) if mes in (0, 6) else (26,)
        for i in pistas:
            eventos.append(_escucha(len(eventos), instante + timedelta(minutes=i), i))
    salida = evaluar_logros(eventos, descripciones, UTC, {})
    logros = salida['encontrados']
    assert logros['retorno_02']['fecha'] == '2020-07-01'
    assert logros['mes_04']['fecha'] == '2020-12-01'
    assert logros['anio_02']['fecha'] == '2021-01-01'
    assert logros['manana_02']['fecha'] == '2020-05-01'
    assert salida['progreso']['racha_02'] == 1


def test_tiempo_no_se_infla_y_escuchas_invalidas_no_cuentan():
    """Una duración anómala no concede horas que no se pueden justificar."""
    instante = datetime(2024, 1, 1, tzinfo=timezone.utc)
    descripciones = {1: _descripcion(1), 2: _descripcion(2)}
    descripciones[2]['cancion']['duracion_ms'] = None
    eventos = [_escucha(1, instante, 1, ms=86400000),
               _escucha(2, instante, 2, ms=86400000),
               _escucha(3, instante, 2, ms=86400000, valido=False)]
    salida = evaluar_logros(eventos, descripciones, UTC, {})
    assert salida['progreso']['minuto_02'] == 31
    assert 'minuto_01' not in salida['encontrados']
    assert salida['progreso']['dia_01'] == 1


def test_album_completo_no_mezcla_ediciones():
    """Dos ediciones asociadas al mismo álbum no completan una sola lista."""
    inicio = datetime(2024, 1, 1, tzinfo=timezone.utc)
    descripciones = {i: _descripcion(i) for i in (1, 2)}
    descripciones[1]['album'] = {'id': 'album', 'nombre': 'Álbum', 'edicion': 'e1'}
    descripciones[2]['album'] = {'id': 'album', 'nombre': 'Álbum', 'edicion': 'e2'}
    ediciones = {e: {'lista_completa': True, 'pistas': ['1', '2']} for e in ('e1', 'e2')}
    eventos = [_escucha(i, inicio + timedelta(minutes=i), i) for i in (1, 2)]
    salida = evaluar_logros(eventos, descripciones, UTC, ediciones)
    assert salida['progreso']['album_completo_01'] == 0
    descripciones[2]['album']['edicion'] = 'e1'
    salida = evaluar_logros(eventos, descripciones, UTC, ediciones)
    assert salida['progreso']['album_completo_01'] == 1
    assert 'album_completo_01' not in salida['encontrados']
    descripciones[3] = _descripcion(3)
    descripciones[3]['album']['edicion'] = 'e3'
    ediciones['e3'] = {'lista_completa': True, 'pistas': ['3']}
    eventos.append(_escucha(3, inicio + timedelta(days=1), 3))
    encontrados = evaluar_logros(eventos, descripciones, UTC, ediciones)['encontrados']
    assert encontrados['album_completo_01']['fecha'] == '2024-01-02'


def test_coleccion_oculta_ultrasecretos_y_no_cuenta_dos_veces():
    """Los secretos conservan sus pistas y los ultrasecretos no alteran el total."""
    salida = evaluar_logros([], {}, UTC, {})
    vista = mostrar_logros({}, salida['progreso'], date(2024, 1, 1))
    filas = {fila['id']: fila for fila in vista['logros']}
    assert vista['coleccion'] == {'obtenidos': 0, 'total': 197}
    assert 'dia_bisiesto' not in filas
    assert filas['hora_espejo']['pista'] and 'progreso' not in filas['hora_espejo']
    assert filas['ocultos_pendientes']['titulo'] == 'Por descubrir'
