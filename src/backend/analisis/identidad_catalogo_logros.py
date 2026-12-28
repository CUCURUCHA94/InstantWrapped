"""Define los logros incluidos y valida el catálogo privado opcional."""
import json
from pathlib import Path
import re

from src.backend.analisis.estado_personal import RANURAS, _texto
from src.backend.analisis.identidad_logros_avanzados import (
    HISTORICAS, METRICAS, PERIODOS,
)

RUTA_PRIVADA = Path(__file__).resolve().parents[3] / 'config' / 'logros_privados.json'
LIMITE_CATALOGO = 1024 * 1024


def _niveles(prefijo: str, metas: tuple[int, ...], plural: str, singular: str = '') -> list:
    """Conserva las cinco columnas y los IDs de cada nivel del catálogo."""
    filas = []
    for nivel, meta in enumerate(metas, 1):
        cantidad = f'{meta:,}'.replace(',', '.')
        titulo = f'{cantidad} {singular if meta == 1 else plural}'
        filas.append((f'{prefijo}_{nivel:02d}', titulo, meta, None, None))
    return filas


METAS = {
    'canciones': _niveles('cancion', (100, 500, 1000, 2000, 4000, 6000, 8000, 10000),
                          'canciones distintas'),
    'artistas': _niveles('artista', (10, 50, 100, 250, 500, 1000, 1500, 2000),
                         'artistas distintos'),
    'albumes': _niveles('album', (15, 30, 45, 60, 80, 100, 125, 150),
                        'álbumes distintos'),
    'generos': _niveles('genero', (1, 3, 5, 8, 18, 30, 45, 60),
                        'géneros musicales', 'género musical'),
    'decadas': _niveles('decada', (1, 2, 3, 4, 5, 6, 7, 8),
                        'décadas musicales', 'década musical'),
    'origenes': _niveles('origen', (1, 2, 4, 8, 10, 12, 14, 15),
                         'orígenes musicales', 'origen musical'),
    'colaboraciones': _niveles('colaboracion', (10, 25, 50, 100, 250, 500, 750, 1000),
                               'colaboraciones distintas'),
    'completos': _niveles('album_completo', (2, 5, 10, 20, 35, 50, 75, 100),
                          'álbumes completos'),
    'retornos': _niveles('retorno', (5, 15, 30, 60, 125, 250, 500, 1000),
                         'reencuentros musicales'),
    'estrenos': _niveles('estreno', (1, 3, 5, 10, 25, 50, 75, 100),
                         'canciones escuchadas en su estreno', 'canción escuchada en su estreno'),
    'dias': _niveles('dia', (7, 30, 90, 180, 365, 550, 800, 1095),
                     'días de escucha'),
    'meses': _niveles('mes', (1, 3, 6, 12, 18, 30, 42, 54),
                      'meses de escucha', 'mes de escucha'),
    'anios': _niveles('anio', (1, 2, 3, 4, 5, 6, 7, 8),
                      'años de escucha', 'año de escucha'),
    'racha': _niveles('racha', (1, 7, 30, 90, 180, 365, 550, 730),
                      'días seguidos', 'día seguido'),
    'minutos': _niveles('minuto', (60, 600, 3000, 15000, 60000, 150000, 300000, 600000),
                        'minutos de escucha'),
    'dias_por_cancion': _niveles('dia_por_cancion', (1, 7, 30, 90, 180, 365, 730, 1095),
                                 'días con una canción', 'día con una canción'),
    'dias_por_artista': _niveles('dia_por_artista', (1, 7, 30, 90, 180, 365, 730, 1095),
                                 'días con un artista', 'día con un artista'),
    'artistas_dia': _niveles('artista_dia', (5, 10, 20, 40, 75, 100, 125, 150),
                             'artistas en un día'),
    'canciones_sesion': _niveles('cancion_sesion', (10, 20, 35, 50, 75, 100, 150, 200),
                                 'canciones distintas en una sesión'),
    'sesiones': _niveles('sesion', (10, 50, 200, 500, 1500, 3000, 5000, 8000),
                         'sesiones distintas'),
    'reproducciones': _niveles('reproduccion', (100, 1000, 5000, 15000, 30000, 60000, 100000, 150000),
                               'reproducciones'),
    'noches': _niveles('noche', (1, 5, 15, 40, 90, 200, 350, 500),
                       'noches de escucha', 'noche de escucha'),
    'mananas': _niveles('manana', (1, 5, 15, 40, 120, 300, 550, 800),
                        'madrugadas de escucha', 'madrugada de escucha'),
    'fines_semana': _niveles('fin_semana', (1, 5, 15, 40, 120, 210, 300, 400),
                             'días de fin de semana con música', 'día de fin de semana con música'),
}

SECRETOS = {}
ESPECIALES = {
    'cambio_de_anio': ('ultrasecreto', 'Primer compás', 1, {}, None),
    'hora_espejo': ('secreto', 'Hora espejo', 1, {}, 'Una coincidencia aparece en el reloj.'),
    'hora_2222': ('secreto', 'Doble veintidós', 1, {}, 'Unos números poco habituales coinciden.'),
    'hora_1234': ('secreto', 'En orden', 1, {}, 'El reloj marca una secuencia inesperada.'),
    'fecha_espejo': ('secreto', 'Día duplicado', 1, {}, 'La fecha tiene una pequeña simetría.'),
    'viernes_trece': ('secreto', 'Viernes 13', 1, {}, 'Una fecha popular para las casualidades.'),
    'ultimo_minuto': ('ultrasecreto', 'Último minuto', 1, {}, None),
    'dia_bisiesto': ('ultrasecreto', 'Año intercalado', 1, {}, None),
}
ULTRASECRETOS = {
    clave for clave, (clase, *_resto) in ESPECIALES.items() if clase == 'ultrasecreto'
}
EXPLICACIONES_ESPECIALES = {
    'cambio_de_anio': 'La escucha se registró el 1 de enero durante la hora 00.',
    'hora_espejo': 'La escucha se registró a las 11:11.',
    'hora_2222': 'La escucha se registró a las 22:22.',
    'hora_1234': 'La escucha se registró a las 12:34.',
    'fecha_espejo': 'El día y el mes coincidían en la fecha de escucha.',
    'viernes_trece': 'La fecha de escucha cayó en viernes 13.',
    'ultimo_minuto': 'La escucha se registró el 31 de diciembre a las 23:59.',
    'dia_bisiesto': 'La escucha se registró el 29 de febrero.',
}

REGLAS = {clave: campo for campo, filas in METAS.items()
          for clave, *_ in filas}
REGLAS.update({
    'cambio_de_anio': 'momento_anio_nuevo',
    'hora_espejo': 'momento_espejo',
    'hora_2222': 'momento_2222',
    'hora_1234': 'momento_1234',
    'fecha_espejo': 'momento_fecha_espejo',
    'viernes_trece': 'momento_viernes_trece',
    'ultimo_minuto': 'momento_ultimo_minuto',
    'dia_bisiesto': 'momento_bisiesto',
})
CATALOGO = {
    clave: ('ultrasecreto' if clave in ULTRASECRETOS else
            'secreto' if clave in SECRETOS else 'normal',
            titulo, meta, ({ranura: premio} if ranura and premio else {}), SECRETOS.get(clave))
    for filas in METAS.values()
    for clave, titulo, meta, ranura, premio in filas
}
CATALOGO.update(ESPECIALES)


def _entero(valor):
    """Acepta metas enteras positivas dentro de un límite razonable."""
    return type(valor) is int and 0 < valor <= 10000000


def _validar_regla(regla):
    """Comprueba una regla declarativa sin ejecutar contenido del archivo."""
    campos = {'id', 'clase', 'titulo', 'metrica', 'periodo', 'unidad', 'meta',
              'umbral', 'recompensas', 'pista', 'oculto', 'explicacion'}
    if not isinstance(regla, dict) or set(regla) - campos:
        raise ValueError
    clave = regla.get('id')
    if (not isinstance(clave, str) or not re.fullmatch(r'[a-z][a-z0-9_]{2,63}', clave)
            or clave in CATALOGO or not _texto(regla.get('titulo'))
            or regla.get('clase') not in ('normal', 'secreto', 'ultrasecreto')
            or not _texto(regla.get('explicacion'))
            or regla.get('metrica') not in METRICAS or regla.get('periodo') not in PERIODOS
            or regla.get('unidad') not in ('maximo', 'periodos', 'exactos')
            or not _entero(regla.get('meta'))):
        raise ValueError
    if regla['metrica'] in HISTORICAS and regla['periodo'] != 'historial':
        raise ValueError
    if not isinstance(regla.get('oculto', True), bool):
        raise ValueError
    if regla['unidad'] in ('periodos', 'exactos'):
        if regla['periodo'] == 'historial' or not _entero(regla.get('umbral')):
            raise ValueError
    elif regla.get('umbral') is not None:
        raise ValueError
    premios = regla.get('recompensas')
    if (not isinstance(premios, dict) or set(premios) - set(RANURAS)
            or not all(_texto(v) for v in premios.values())):
        raise ValueError
    if regla['clase'] == 'secreto':
        if not _texto(regla.get('pista')):
            raise ValueError
    elif regla.get('pista') is not None:
        raise ValueError
    return clave


def leer_logros_privados(ruta: Path | None = None) -> dict:
    """Lee el catálogo local si existe y rechaza reglas inválidas o repetidas."""
    ruta = ruta or RUTA_PRIVADA
    if not ruta.exists():
        return {}
    try:
        if ruta.is_symlink() or not ruta.is_file() or ruta.stat().st_size > LIMITE_CATALOGO:
            raise ValueError
        datos = json.loads(ruta.read_text(encoding='utf-8'))
        if (not isinstance(datos, dict) or datos.get('formato') != 1
                or not isinstance(datos.get('logros'), list) or len(datos['logros']) > 1000):
            raise ValueError
        resultado = {}
        for regla in datos['logros']:
            clave = _validar_regla(regla)
            if clave in resultado:
                raise ValueError
            resultado[clave] = regla
        return resultado
    except (OSError, UnicodeError, ValueError, TypeError) as error:
        raise ValueError('El catálogo local de logros no es válido') from error


def catalogo_con_privados(privados: dict | None) -> dict:
    """Añade las definiciones locales al catálogo público."""
    catalogo = dict(CATALOGO)
    for clave, regla in (privados or {}).items():
        catalogo[clave] = (regla['clase'], regla['titulo'], regla['meta'],
                           regla['recompensas'], regla.get('pista'))
    return catalogo
