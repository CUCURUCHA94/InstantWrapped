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
# Las seis intensidades se comparan en la misma escala.
EJES = {
    'exploracion': (18, 100),
    'fidelidad': (15, 100),
    'diversidad': (15, 100),
    'nostalgia': (18, 100),
    'constancia': (16, 100),
    'repeticion': (18, 100),
}

CATALOGO = (
    # Exploración, fidelidad, diversidad, nostalgia, constancia y repetición.
    Personalidad('Aventurero', '#51D9E7', (75, 25, 90, 10, 75, 15),
                 'Saltas de un artista nuevo a otro y repartes tus escuchas entre muchas voces.',
                 ('exploracion',)),
    Personalidad('Coleccionista', '#C7A5FF', (40, 75, 65, 20, 65, 25),
                 'Tienes varios artistas de cabecera y sigues ampliando tu colección.'),
    Personalidad('Viajero temporal', '#FFBD68', (55, 45, 75, 50, 80, 40),
                 'Descubres artistas nuevos y vuelves a canciones de otras etapas.',
                 ('exploracion', 'nostalgia')),
    Personalidad('En bucle', '#FF8875', (20, 85, 40, 15, 72, 100),
                 'Concentras la escucha en tus artistas favoritos y encadenas repeticiones del mismo tema.'),
    Personalidad('Guardián de recuerdos', '#FF9FCF', (12, 88, 52, 75, 85, 65),
                 'Vuelves a voces familiares y repites canciones que llevan tiempo contigo.',
                 ('nostalgia',)),
    Personalidad('Melómano', '#70E8A6', (45, 40, 85, 10, 95, 25),
                 'Escuchas música casi a diario y repartes tu tiempo entre muchos artistas.'),
    Personalidad('Espíritu libre', '#95D8FF', (70, 30, 85, 15, 28, 5),
                 'Exploras a tu ritmo, con muchos artistas nuevos y pocas repeticiones seguidas.',
                 ('exploracion',)),
    Personalidad('Primera fila', '#FFDA76', (20, 100, 35, 20, 82, 10),
                 'Sigues de cerca a tus artistas principales y prefieres cambiar de canción a repetirla.'),
    Personalidad('Cazador de himnos', '#F49BFF', (70, 55, 70, 10, 62, 90),
                 'Pruebas muchos artistas y cuando un tema te atrapa, lo vuelves a poner.',
                 ('exploracion',)),
    Personalidad('Selector', '#91EDDF', (32, 65, 60, 15, 43, 12),
                 'Alternas un grupo de artistas habituales con otros nombres y apenas repites en cadena.'),
    Personalidad('Archivista', '#B4BAFF', (18, 30, 85, 70, 67, 15),
                 'Recorres canciones de otros años entre muchos artistas y rara vez te quedas en bucle.',
                 ('nostalgia',)),
    Personalidad('DJ de guardia', '#FFAA87', (35, 55, 75, 20, 86, 80),
                 'Combinas un repertorio variado con rachas de la misma canción.'),
)


def puntuar(indicadores: dict, disponibles: set[str], constancia_ponderada: float) -> list[dict]:
    """Devuelve similitudes independientes. La constancia nunca ocupa más de 16 puntos."""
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
