"""Comprobaciones del catálogo y los límites de las puntuaciones."""
import pytest

from src.backend.analisis.personalidades import CATALOGO, EJES, puntuar


@pytest.mark.parametrize('perfil', CATALOGO, ids=lambda p: p.nombre)
def test_cada_combinacion_tiene_su_propia_personalidad(perfil):
    """Cada patrón de referencia puede ganar con los seis rasgos disponibles."""
    valores = dict(zip(EJES, (v / 100 for v in perfil.objetivos), strict=True))
    resultado = puntuar(valores, set(EJES), valores['constancia'])
    assert len({p['nombre'] for p in resultado}) == len(CATALOGO) == 12
    assert resultado[0]['nombre'] == perfil.nombre
    assert resultado[0]['puntos'] == 100 > resultado[1]['puntos']
    assert all(0 <= p['puntos'] <= 100 for p in resultado)
    assert sum(peso for peso, _ in EJES.values()) == 100


@pytest.mark.parametrize('omitidos', [set(), {'exploracion'}, {'nostalgia', 'exploracion'}])
def test_constancia_acotada_con_cobertura_parcial(omitidos):
    """Un día breve no altera el resto y el historial ausente no equivale a cero."""
    disponibles = set(EJES) - omitidos
    valores = {eje: .40 for eje in disponibles}
    diario = puntuar(valores, disponibles, 1)
    minimo = {p['nombre']: p['puntos'] for p in puntuar(valores, disponibles, 0)}
    assert all(abs(p['puntos'] - minimo[p['nombre']]) <= 16.001 for p in diario)
    assert diario == puntuar({**valores, **dict.fromkeys(omitidos, 1)}, disponibles, 1)
    assert ('Viajero temporal' in minimo) == (not omitidos)
    assert not puntuar(valores, disponibles - {'fidelidad'}, 1)


def test_igual_frecuencia_distintos_gustos():
    """El mismo hábito diario admite personalidades diferentes."""
    resultados = set()
    for ejemplo in [(.83, .09, .98, .10, 1, .02), (.1, .85, .43, .2, 1, .95),
                    (.2, .14, .95, .7, 1, .06)]:
        resultados.add(puntuar(dict(zip(EJES, ejemplo)), set(EJES), 1)[0]['nombre'])
    assert resultados == {'Aventurero', 'En bucle', 'Archivista'}


@pytest.mark.parametrize('disponibles', [set(EJES), set(EJES) - {'exploracion'}])
def test_nostalgia_no_supera_dieciocho_puntos(disponibles):
    """La falta de exploración nunca aumenta el peso de nostalgia."""
    valores = dict.fromkeys(EJES, .4)
    base = puntuar({**valores, 'nostalgia': 0}, disponibles, .5)
    altas = puntuar({**valores, 'nostalgia': 1}, disponibles, .5)
    puntos = {p['nombre']: p['puntos'] for p in base}
    assert max(abs(p['puntos'] - puntos[p['nombre']]) for p in altas) <= 18.001
