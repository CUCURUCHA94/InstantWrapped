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


def test_catalogo_consistente_y_premios_anteriores():
    """Cada identificador tiene una regla y un premio válido."""
    filas = [fila for grupo in METAS.values() for fila in grupo]
    assert len(filas) == 184
    assert len(REGLAS) == len(CATALOGO) == 186
    assert set(SECRETOS).isdisjoint(ULTRASECRETOS)
    assert set(SECRETOS) | ULTRASECRETOS <= set(CATALOGO)
    assert CATALOGO['primera_cancion'][3] == {'avatar': 'corchea'}
    assert CATALOGO['album_completo'][3] == {'marco': 'disco'}
    assert CATALOGO['redescubrimiento'][0] == 'secreto'
    assert all(fila[2] > 0 for fila in CATALOGO.values())


def test_hitos_distintos_y_orden_cronologico():
    """Los hitos se fechan al cruzar el umbral aunque la entrada esté desordenada."""
    inicio = datetime(2024, 1, 1, tzinfo=timezone.utc)
    descripciones = {i: _descripcion(i) for i in range(1, 3001)}
    eventos = [_escucha(i, inicio + timedelta(minutes=i), i) for i in descripciones]
    salida = evaluar_logros(list(reversed(eventos)), descripciones, UTC, {})
    logros = salida['encontrados']
    for clave, indice in (('diez_canciones', 10), ('cien_canciones', 3000),
                          ('diez_albumes', 15), ('diez_generos', 5),
                          ('veinticinco_colaboraciones', 20)):
        assert logros[clave]['fecha'] == eventos[indice - 1].instante.date().isoformat()
    assert logros['decadas_nivel_04']['contexto']['anio'] == 1980
    assert salida['progreso']['diez_artistas'] == 5
    assert logros['quince_canciones_sesion']['clase'] == 'secreto'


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
    assert logros['cancion_diez_dias']['fecha'] == '2024-01-01'
    assert logros['cancion_cincuenta_dias']['fecha'] == '2024-01-07'
    assert logros['artista_treinta_dias']['fecha'] == '2024-01-07'
    assert logros['racha_treinta']['fecha'] == '2024-01-30'
    assert logros['diez_noches']['fecha'] == '2024-01-01'
    assert salida['progreso']['diez_horas'] == 100
    assert salida['progreso']['diez_canciones'] == 1
    assert 'diez_mananas' not in logros
    local = evaluar_logros(eventos, {1: _descripcion(1)}, ZoneInfo('America/New_York'), {})
    assert local['encontrados']['cancion_cincuenta_dias']['fecha'] == '2024-01-06'
    assert 'diez_noches' not in local['encontrados']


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
    assert salida['progreso']['canciones_sesion_nivel_04'] == 14
    assert 'canciones_sesion_nivel_04' not in salida['encontrados']
    assert salida['encontrados']['quince_artistas_dia']['fecha'] == '2024-01-01'
    assert 'racha_siete' not in salida['encontrados']
    assert salida['progreso']['racha_siete'] == 3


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
    assert logros['veinticinco_retornos']['fecha'] == '2020-07-01'
    assert logros['meses_nivel_04']['fecha'] == '2020-12-01'
    assert logros['dos_anios']['fecha'] == '2021-01-01'
    assert logros['mananas_nivel_02']['fecha'] == '2020-05-01'
    assert salida['progreso']['racha_siete'] == 1


def test_tiempo_no_se_infla_y_escuchas_invalidas_no_cuentan():
    """Una duración anómala no concede horas que no se pueden justificar."""
    instante = datetime(2024, 1, 1, tzinfo=timezone.utc)
    descripciones = {1: _descripcion(1), 2: _descripcion(2)}
    descripciones[2]['cancion']['duracion_ms'] = None
    eventos = [_escucha(1, instante, 1, ms=86400000),
               _escucha(2, instante, 2, ms=86400000),
               _escucha(3, instante, 2, ms=86400000, valido=False)]
    salida = evaluar_logros(eventos, descripciones, UTC, {})
    assert salida['progreso']['diez_horas'] == 31
    assert 'una_hora' not in salida['encontrados']
    assert salida['progreso']['siete_dias'] == 1


def test_album_completo_no_mezcla_ediciones():
    """Dos ediciones asociadas al mismo álbum no completan una sola lista."""
    inicio = datetime(2024, 1, 1, tzinfo=timezone.utc)
    descripciones = {i: _descripcion(i) for i in (1, 2)}
    descripciones[1]['album'] = {'id': 'album', 'nombre': 'Álbum', 'edicion': 'e1'}
    descripciones[2]['album'] = {'id': 'album', 'nombre': 'Álbum', 'edicion': 'e2'}
    ediciones = {e: {'lista_completa': True, 'pistas': ['1', '2']} for e in ('e1', 'e2')}
    eventos = [_escucha(i, inicio + timedelta(minutes=i), i) for i in (1, 2)]
    assert 'album_completo' not in evaluar_logros(eventos, descripciones, UTC, ediciones)['encontrados']
    descripciones[2]['album']['edicion'] = 'e1'
    encontrados = evaluar_logros(eventos, descripciones, UTC, ediciones)['encontrados']
    assert 'album_completo' in encontrados


def test_coleccion_oculta_ultrasecretos_y_no_cuenta_dos_veces():
    """Los secretos conservan sus pistas y los ultrasecretos no alteran el total."""
    salida = evaluar_logros([], {}, UTC, {})
    vista = mostrar_logros({}, salida['progreso'], date(2024, 1, 1))
    filas = {fila['id']: fila for fila in vista['logros']}
    assert vista['coleccion'] == {'obtenidos': 0, 'total': 182}
    assert 'dia_bisiesto' not in filas
    assert 'pista' in filas['diez_noches'] and 'progreso' not in filas['diez_noches']
