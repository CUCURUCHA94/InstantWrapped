"""Mide diversidad y procedencia musical con reparto proporcional"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import Counter, defaultdict
from math import exp, log
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.sesiones_personales import fecha_local


def _medidas(pesos: Counter, desconocidos: int, total: int,
              limite: int) -> dict:
    """Calcula Shannon, concentración y cobertura sobre valores conocidos."""
    suma = sum(pesos.values())
    proporciones = [p / suma for p in pesos.values()] if suma else []
    shannon = -sum(p * log(p) for p in proporciones)
    orden = sorted(pesos.items(), key=lambda x: (-x[1], str(x[0])))
    return {'conocidos': total - desconocidos, 'desconocidos': desconocidos,
            'cobertura': round((total - desconocidos) / total, 4) if total else 0,
            'categorias': len(pesos), 'shannon': round(shannon, 4),
            'numero_efectivo': round(exp(shannon), 4) if suma else 0,
            'concentracion': round(sum(p * p for p in proporciones), 4),
            'peso_cinco_primeros': round(sum(p for _, p in orden[:5]) / suma, 4)
                                 if suma else 0,
            'distribucion': [{'valor': k, 'peso': round(v, 4),
                'cuota': round(v / suma, 4)} for k, v in orden[:limite]]}


#----| Atlas y pasaporte de origen de artistas
def obtener_diversidad(eventos: list[Escucha], descripciones: dict,
                       zona: ZoneInfo, limite: int) -> dict:
    """Distribuye cada escucha entre sus valores y conserva la procedencia."""
    campos = ('artistas', 'canciones', 'generos', 'decadas', 'paises_origen',
              'areas_inicio', 'idiomas_obra')
    pesos = {c: Counter() for c in campos}
    faltan = Counter()
    evidencia = defaultdict(Counter)
    pasaporte = {}
    total = 0
    for e in eventos:
        if not e.valido:
            continue
        total += 1
        d = descripciones[e.cancion]
        anio = d['anio_primera_publicacion']
        if anio and anio > fecha_local(e, zona).year:
            anio = None
        valores = {'artistas': [a['id'] for a in d['artistas']],
            'canciones': [d['cancion']['id']], 'generos': d['generos'],
            'decadas': [str(anio // 10 * 10)] if anio else [],
            'paises_origen': d['paises'], 'areas_inicio': d['areas_inicio'],
            'idiomas_obra': d['idiomas_obra']}
        for campo, lista in valores.items():
            unicos = set(lista)
            if not unicos:
                faltan[campo] += 1
                continue
            for valor in unicos:
                pesos[campo][valor] += 1 / len(unicos)
        evidencia['generos'][d['origen_genero']] += 1
        for origen in d['origen_pais']:
            evidencia['paises_origen'][origen] += 1
        for pais in set(d['paises']):
            g = pasaporte.setdefault(pais, {'artistas': set(), 'escuchas': 0})
            g['escuchas'] += 1
            g['artistas'].update(d['origenes_artistas'][pais])
    resumen = {c: _medidas(pesos[c], faltan[c], total, limite) for c in campos}
    atlas = [{'origen': p, 'escuchas': g['escuchas'], 'artistas': len(g['artistas'])}
             for p, g in pasaporte.items()]
    return {'escuchas_validas': total, 'diversidad': resumen,
            'evidencia': {k: dict(v) for k, v in evidencia.items()},
            'pasaporte': sorted(atlas, key=lambda a: (-a['escuchas'], a['origen']))[:limite],
            'nota': 'La procedencia corresponde a artistas; los idiomas son de obras.'}
