"""Compara el patrón de escucha con doce perfiles de referencia."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Personalidad:
    """Los objetivos son porcentajes en el mismo orden que los ejes del radar."""
    nombre: str
    color: str
    objetivos: tuple[int, int, int, int, int, int]
    descripcion: str
    requiere: tuple[str, ...] = ()


# Peso y distancia en puntos porcentuales a la que se agota cada componente.
# Las diferencias habituales en repetición son menores que en exploración.
EJES = {
    'exploracion': (20, 80),
    'fidelidad': (20, 55),
    'diversidad': (20, 50),
    'nostalgia': (12, 65),
    'constancia': (8, 100),
    'repeticion': (20, 35),
}

CATALOGO = (
    # Exploración, fidelidad, diversidad, nostalgia, constancia y repetición.
    Personalidad('Aventurero', '#51D9E7', (82, 8, 98, 8, 75, 4),
                 'Saltas de un artista nuevo a otro y repartes tus escuchas entre muchas voces.',
                 ('exploracion',)),
    Personalidad('Coleccionista', '#C7A5FF', (45, 28, 90, 22, 65, 8),
                 'Un artista encabeza tu colección, pero dejas mucho espacio al resto.'),
    Personalidad('Viajero temporal', '#FFBD68', (58, 18, 94, 44, 80, 14),
                 'Descubres artistas nuevos y vuelves a canciones que ya conocías hace un año.',
                 ('exploracion', 'nostalgia')),
    Personalidad('En bucle', '#FF8875', (18, 68, 46, 15, 72, 48),
                 'Concentras la escucha en tu artista favorito y encadenas repeticiones del mismo tema.'),
    Personalidad('Guardián de recuerdos', '#FF9FCF', (12, 45, 72, 70, 85, 24),
                 'Vuelves a voces familiares y repites canciones que llevan tiempo contigo.',
                 ('nostalgia',)),
    Personalidad('Melómano', '#70E8A6', (46, 16, 95, 10, 95, 7),
                 'Escuchas música casi a diario y repartes tu tiempo entre muchos artistas.'),
    Personalidad('Espíritu libre', '#95D8FF', (76, 11, 96, 14, 28, 1),
                 'Exploras a tu ritmo, con muchos artistas nuevos y pocas repeticiones seguidas.',
                 ('exploracion',)),
    Personalidad('Primera fila', '#FFDA76', (25, 55, 62, 18, 82, 6),
                 'Sigues de cerca a tu artista principal y prefieres cambiar de canción a repetirla.'),
    Personalidad('Cazador de himnos', '#F49BFF', (72, 22, 92, 10, 62, 30),
                 'Pruebas muchos artistas y cuando un tema te atrapa, lo vuelves a poner.',
                 ('exploracion',)),
    Personalidad('Selector', '#91EDDF', (32, 34, 81, 14, 43, 3),
                 'Alternas un grupo de artistas habituales con otros nombres y apenas repites en cadena.'),
    Personalidad('Archivista', '#B4BAFF', (18, 12, 96, 65, 67, 5),
                 'Recorres canciones de otros años entre muchos artistas y rara vez te quedas en bucle.',
                 ('nostalgia',)),
    Personalidad('DJ de guardia', '#FFAA87', (35, 18, 94, 21, 86, 28),
                 'Combinas un repertorio variado con rachas de la misma canción.'),
)


def puntuar(indicadores: dict, disponibles: set[str], constancia_ponderada: float) -> list[dict]:
    """Devuelve similitudes independientes. La constancia nunca ocupa más de 8 puntos."""
    if not {'fidelidad', 'diversidad', 'repeticion', 'constancia'} <= disponibles:
        return []
    valores = {**indicadores, 'constancia': constancia_ponderada}
    fijos = {'constancia', 'nostalgia'}
    peso_fijo = sum(EJES[eje][0] for eje in fijos & disponibles)
    peso_resto = sum(peso for eje, (peso, _) in EJES.items()
                     if eje in disponibles and eje not in fijos)
    factor = (100 - peso_fijo) / peso_resto
    resultados = []
    for perfil in CATALOGO:
        if not disponibles.issuperset(perfil.requiere):
            continue
        puntos = 0.0
        for (eje, (peso, escala)), objetivo in zip(EJES.items(), perfil.objetivos, strict=True):
            if eje in disponibles:
                distancia = abs(100 * valores[eje] - objetivo)
                similitud = max(0, 1 - distancia / escala)
                puntos += similitud * peso * (1 if eje in fijos else factor)
        resultados.append({'nombre': perfil.nombre, 'puntos': round(puntos, 1),
                           'descripcion': perfil.descripcion, 'color': perfil.color})
    return sorted(resultados, key=lambda p: (-p['puntos'], p['nombre']))
