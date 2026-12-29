"""Catálogo musical abierto e independiente del historial privado.

Las importaciones ``from catalogo import atributos, etiquetas`` conservan sus
alias de compatibilidad sin cargar los módulos remotos durante el inicio.
"""
from importlib import import_module
import sys


def __getattr__(nombre: str):
    """Redirige los dos nombres históricos a sus módulos consolidados."""
    destinos = {'atributos': 'remoto', 'etiquetas': 'fuentes'}
    if nombre not in destinos:
        raise AttributeError(f'module {__name__!r} has no attribute {nombre!r}')
    modulo = import_module(f'{__name__}.{destinos[nombre]}')
    globals()[nombre] = modulo
    sys.modules.setdefault(f'{__name__}.{nombre}', modulo)
    return modulo
