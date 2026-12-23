"""Mide diversidad y procedencia musical con reparto proporcional"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import Counter, defaultdict
import json
from math import exp, log
from pathlib import Path
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.sesiones_personales import fecha_local
from src.backend.catalogo.fuentes import validar_id


def leer_jerarquia_generos(ruta: Path | None) -> dict:
    """Lee relaciones de género CC0 y rechaza ciclos o cadenas excesivas."""
    if ruta is None:
        return {}
    if ruta.stat().st_size > 2 * 1024 * 1024:
        raise ValueError('La jerarquía supera 2 MiB')
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    if (not isinstance(datos, dict) or datos.get('formato') != 1
            or datos.get('fuente') != 'wikidata' or datos.get('licencia') != 'CC0-1.0'
            or not isinstance(datos.get('version'), str) or not datos['version'].strip()
            or not isinstance(datos.get('padres'), dict)):
        raise ValueError('Jerarquía de géneros inválida')
    padres = {}
    for genero, superiores in datos['padres'].items():
        validar_id('wikidata', genero)
        if not isinstance(superiores, list):
            raise ValueError('Lista de géneros superiores inválida')
        padres[genero] = sorted({validar_id('wikidata', p) for p in superiores})

    pendientes, profundidades = set(), {}

    def profundidad(genero: str) -> int:
        if genero in pendientes or len(pendientes) > 16:
            raise ValueError('La jerarquía contiene un ciclo o supera 16 niveles')
        if genero not in profundidades:
            pendientes.add(genero)
            nivel = max((1 + profundidad(p) for p in padres.get(genero, [])), default=0)
            pendientes.remove(genero)
            if nivel > 16:
                raise ValueError('La jerarquía supera 16 niveles')
            profundidades[genero] = nivel
        return profundidades[genero]

    for genero in padres:
        profundidad(genero)
    return {'version': datos['version'], 'fuente': datos['fuente'], 'padres': padres}


def _ascendientes(generos: tuple, padres: dict) -> dict:
    """Reparte el peso entre padres de cada nivel sin duplicar la escucha."""
    actuales = Counter({g: 1 / len(generos) for g in generos}) if generos else Counter()
    niveles = {}
    for nivel in range(1, 18):
        superiores = Counter()
        for genero, peso in actuales.items():
            lista = padres.get(genero, [])
            for padre in lista:
                superiores[padre] += peso / len(lista)
        if not superiores:
            break
        niveles[nivel] = superiores
        actuales = superiores
    return niveles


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
                       zona: ZoneInfo, limite: int, jerarquia: dict | None = None) -> dict:
    """Distribuye cada escucha entre sus valores y conserva la procedencia."""
    campos = ('artistas', 'canciones', 'generos', 'decadas', 'paises_origen',
              'areas_inicio', 'idiomas_obra')
    pesos = {c: Counter() for c in campos}
    faltan = Counter()
    evidencia = defaultdict(Counter)
    pasaporte = {}
    niveles = defaultdict(Counter)
    cache_ascendientes = {}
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
        if jerarquia and d['generos']:
            clave = tuple(d['generos'])
            if clave not in cache_ascendientes:
                cache_ascendientes[clave] = _ascendientes(clave, jerarquia['padres'])
            for nivel, valores_nivel in cache_ascendientes[clave].items():
                niveles[nivel].update(valores_nivel)
        for origen in d['origen_pais']:
            evidencia['paises_origen'][origen] += 1
        for pais in set(d['paises']):
            g = pasaporte.setdefault(pais, {'artistas': set(), 'escuchas': 0})
            g['escuchas'] += 1
            g['artistas'].update(d['origenes_artistas'][pais])
    resumen = {c: _medidas(pesos[c], faltan[c], total, limite) for c in campos}
    atlas = [{'origen': p, 'escuchas': g['escuchas'], 'artistas': len(g['artistas'])}
             for p, g in pasaporte.items()]
    jerarquia_salida = None
    if jerarquia:
        jerarquia_salida = {'fuente': jerarquia['fuente'], 'version': jerarquia['version'],
            'niveles': {str(n): _medidas(p, max(0, total - sum(p.values())), total, limite)
                        for n, p in sorted(niveles.items())}}
    return {'escuchas_validas': total, 'diversidad': resumen,
            'jerarquia_generos': jerarquia_salida,
            'evidencia': {k: dict(v) for k, v in evidencia.items()},
            'pasaporte': sorted(atlas, key=lambda a: (-a['escuchas'], a['origen']))[:limite],
            'nota': 'La procedencia corresponde a artistas; los idiomas son de obras.'}
