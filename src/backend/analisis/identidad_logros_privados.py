"""Lee y valida un catálogo local opcional de logros."""
import json
from pathlib import Path
import re

from src.backend.analisis.identidad_catalogo_logros import CATALOGO
from src.backend.analisis.identidad_estado import RANURAS
from src.backend.analisis.identidad_logros_avanzados import (
    HISTORICAS, METRICAS, PERIODOS,
)

RUTA_PRIVADA = Path(__file__).resolve().parents[3] / 'config' / 'logros_privados.json'
LIMITE_CATALOGO = 1024 * 1024


def _texto(valor):
    """Acepta textos breves y no vacíos."""
    return isinstance(valor, str) and 0 < len(valor.strip()) <= 160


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
