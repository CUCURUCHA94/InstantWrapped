"""Estadísticas personales, escucha de álbumes y diversidad musical."""
from collections import Counter, defaultdict
from datetime import date
import json
from math import exp, log
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.catalogo.fuentes import nombre_genero, nombre_idioma, validar_id
from src.backend.analisis.datos_personales import (
    Escucha, describir_canciones, incorporar_primeras_escuchas, leer_ediciones,
    listas_albumes, obtener_datos_personales, origen_comun, pertenece_a_lista,
)
from src.backend.analisis.estado_personal import (
    FORMATO, anotaciones_eventos, guardar_estado, huellas_eventos, leer_estado, prefijo_comun,
)
from src.backend.analisis.resumen_personal import (
    obtener_rankings, obtener_records, obtener_tendencias,
)
from src.backend.analisis.sesiones_personales import (
    fecha_local, obtener_sesiones, preparar, seleccionar,
)

BLOQUES = ('sesiones', 'albumes', 'tendencias', 'rankings', 'diversidad', 'recordes')


#----| Entrada pública para cada bloque de lectura
def obtener_estadisticas_personales(
        bloque: str, desde: date | None = None, hasta: date | None = None,
        zona: str = settings.ZONA_HORARIA, zona_origen: str = settings.ZONA_ORIGEN,
        limite: int = 20,
        ruta_ediciones: Path | None = None, estado: Path | None = None,
        recalcular: bool = False, ruta_generos: Path | None = None) -> dict:
    """Calcula un bloque sobre el historial privado disponible hasta el corte."""
    if bloque not in BLOQUES or limite < 1:
        raise ValueError('Bloque o límite inválido')
    if desde and hasta and desde > hasta:
        raise ValueError('La fecha inicial debe preceder a la final')
    if ruta_ediciones and bloque != 'albumes':
        raise ValueError('El manifiesto de ediciones solo se usa con álbumes')
    if ruta_generos and bloque != 'diversidad':
        raise ValueError('La jerarquía de géneros solo se usa con diversidad')
    if recalcular and estado is None:
        raise ValueError('El recálculo requiere una ruta de estado')
    inicio = perf_counter()
    tz = ZoneInfo(zona)
    configuracion = {'bloque': bloque, 'zona': zona, 'zona_origen': zona_origen,
                     'revision_secuencia': 1}
    previo, huella_previa = leer_estado(estado) if estado else (None, None)
    if previo and previo['configuracion'] != configuracion:
        raise ValueError('El estado pertenece a otro bloque o configuración')
    ediciones = leer_ediciones(ruta_ediciones)
    jerarquia = leer_jerarquia_generos(ruta_generos)
    eventos, canciones = obtener_datos_personales(hasta, zona, zona_origen)
    huellas = huellas_eventos(eventos, canciones) if estado else []
    reutilizados = (prefijo_comun(huellas, previo['huellas'])
                    if previo and not recalcular else 0)
    anotaciones = previo['anotaciones'][:reutilizados] if reutilizados else []
    calidad = preparar(eventos, canciones, anotaciones)
    descripciones = describir_canciones(canciones)
    incorporar_primeras_escuchas(eventos, descripciones, tz)
    seleccion = seleccionar(eventos, desde, tz)
    ultima = hasta or (fecha_local(eventos[-1], tz) if eventos else None)
    primera = desde or (fecha_local(eventos[0], tz) if eventos else ultima)
    dias = max(1, (ultima - primera).days + 1) if ultima and primera else 1
    if bloque == 'sesiones':
        resultado = obtener_sesiones(eventos, seleccion, tz, desde, ultima, limite)
    elif bloque == 'albumes':
        resultado = obtener_albumes(eventos, seleccion, descripciones, ediciones,
                                   tz, limite)
    elif bloque == 'tendencias':
        resultado = (obtener_tendencias(eventos, seleccion, descripciones, tz,
                                        ultima, limite) if ultima else
                     {'ventanas': {}, 'etapas_historicas': []})
    elif bloque == 'rankings':
        resultado = obtener_rankings(seleccion, descripciones, tz, dias, limite)
    elif bloque == 'diversidad':
        resultado = obtener_diversidad(seleccion, descripciones, tz, limite, jerarquia)
    else:
        resultado = obtener_records(eventos, seleccion, descripciones, tz, limite, desde=primera)
    resultado = {'version_metricas': '1.4.0', 'bloque': bloque,
            'periodo': {'desde': primera, 'hasta': ultima, 'zona': zona},
            'zona_origen_sin_offset': zona_origen,
            'calidad_historial_hasta_corte': calidad,
            'metadatos': 'catálogo abierto vigente al consultar',
            'resultado': resultado,
            'secuencia': {'reutilizados': reutilizados,
                          'recalculados': len(eventos) - reutilizados},
            'coste': {'eventos_leidos': len(eventos),
                      'calculo_ms': round((perf_counter() - inicio) * 1000, 2)}}
    if estado:
        guardar_estado(estado, {'formato': FORMATO,
            'configuracion': configuracion, 'huellas': huellas,
            'anotaciones': anotaciones_eventos(eventos), 'resultado': resultado},
            huella_previa)
    return resultado


def ultimo_resultado(bloque: str, estado: Path) -> dict:
    """Recupera el último resultado coherente con su periodo original."""
    datos, _ = leer_estado(estado)
    if not datos or datos['configuracion'].get('bloque') != bloque:
        raise ValueError('No hay un resultado guardado para este bloque')
    return {'estado': 'ultimo_coherente', 'resultado_guardado': datos['resultado']}


## -- ## -- ## -- ## --| EDICIONES Y CICLOS DE ESCUCHA DE ALBUMES |-- ## -- ## -- ## -- ##
def _prefijos(pistas: list[str]) -> list[int]:
    """Construye los prefijos para reconocer el orden sin reutilizar escuchas."""
    prefijos = [0] * len(pistas)
    j = 0
    for i in range(1, len(pistas)):
        while j and pistas[i] != pistas[j]:
            j = prefijos[j - 1]
        if pistas[i] == pistas[j]:
            j += 1
        prefijos[i] = j
    return prefijos


def _ciclos(filas: list[tuple], pistas: list[str]) -> dict:
    """Cuenta ciclos independientes por cobertura, sesión y orden observado."""
    necesarios = Counter(pistas)
    prefijos = _prefijos(pistas)
    total, sesion, aleatorio = Counter(), Counter(), Counter()
    ciclos = {'cobertura': 0, 'misma_sesion': 0, 'orden_original': 0,
              'shuffle_registrado': 0}
    ultima_sesion = None
    j = 0
    for evento, pista in filas:
        if evento is None:
            j = 0
            aleatorio.clear()
            continue
        if evento.sesion != ultima_sesion:
            sesion.clear()
            ultima_sesion = evento.sesion
        if pista in necesarios:
            for cuenta, nombre in ((total, 'cobertura'), (sesion, 'misma_sesion')):
                cuenta[pista] = min(necesarios[pista], cuenta[pista] + 1)
                if cuenta == necesarios:
                    ciclos[nombre] += 1
                    cuenta.clear()
            if evento.shuffle is True:
                aleatorio[pista] = min(necesarios[pista], aleatorio[pista] + 1)
                if aleatorio == necesarios:
                    ciclos['shuffle_registrado'] += 1
                    aleatorio.clear()
            else:
                aleatorio.clear()
        else:
            aleatorio.clear()
        while j and pista != pistas[j]:
            j = prefijos[j - 1]
        if pista == pistas[j]:
            j += 1
        if j == len(pistas):
            ciclos['orden_original'] += 1
            j = 0
    return ciclos


def obtener_albumes(historia: list[Escucha], seleccion: list[Escucha],
                    descripciones: dict, ediciones: dict, zona: ZoneInfo,
                    limite: int) -> dict:
    """Describe cobertura conocida y parejas sin deducir roles por el nombre."""
    primera = {}
    for e in historia:
        if e.valido:
            for artista in descripciones[e.cancion]['artistas']:
                primera.setdefault(artista['id'], fecha_local(e, zona))
    listas = listas_albumes(descripciones, ediciones)
    albumes, duos = {}, {}
    filas = defaultdict(list)
    for e in seleccion:
        d = descripciones[e.cancion]
        album = d['album']
        grabacion = d['cancion']['id']
        if not e.valido:
            continue
        if album:
            lista = listas.get(album['id'])
            if lista and lista['verificable'] and pertenece_a_lista(album, lista):
                filas[album['id']].append((e.orden, e, grabacion))
            g = albumes.setdefault(album['id'], {'id': album['id'],
                'nombre': album['nombre'], 'edicion': album['edicion'],
                'fecha_edicion': album.get('fecha_edicion'),
                'primera_escucha_personal': album.get('primera_escucha_personal'),
                'reproducciones': 0, 'pistas': Counter()})
            g['reproducciones'] += 1
            g['pistas'][grabacion] += 1
        artistas = sorted(d['artistas'], key=lambda a: a['id'])
        for i, a in enumerate(artistas):
            for b in artistas[i + 1:]:
                par = (a['id'], b['id'])
                g = duos.setdefault(par, {'artistas': [a['nombre'], b['nombre']],
                    'ids': par, 'reproducciones': 0, 'canciones': set(),
                    'primera': fecha_local(e, zona), 'ultima': None,
                    'roles': Counter()})
                g['reproducciones'] += 1
                g['canciones'].add(grabacion)
                g['roles'][a['rol'] + ' / ' + b['rol']] += 1
                g['ultima'] = fecha_local(e, zona)
    resultados = []
    for g in albumes.values():
        pistas = g.pop('pistas')
        edicion = listas.get(g['id'])
        g.update(pistas_distintas=len(pistas), concentracion_pista=round(
            max(pistas.values()) / g['reproducciones'], 4), cobertura=None,
            ciclos=None, escucha_integra=None, tipo='desconocido', lista_completa=False)
        if edicion:
            lista = edicion['pistas']
            g.update(tipo=edicion['tipo'], lista_completa=edicion['lista_completa'],
                     version_lista=edicion['version'], pistas_listadas=len(lista))
            #Una grabación repetida no identifica por sí sola una posición.
            if edicion['verificable']:
                escuchas = filas[g['id']]
                vistas_ids = {p for _, _, p in escuchas}
                completas = {p for _, e, p in escuchas if e.completo}
                conocidas = {p for _, e, p in escuchas if e.completo is not None}
                requeridas = set(lista)
                vistas = len(requeridas & vistas_ids)
                proporcion = vistas / len(lista)
                nivel = ('completado' if proporcion == 1 else 'casi_completo'
                         if proporcion >= .75 else 'conocido' if proporcion >= .5
                         else 'explorado' if proporcion >= .25 else 'descubierto'
                         if vistas else 'sin_pistas')
                g['cobertura'] = {'pistas_escuchadas': vistas, 'total': len(lista),
                                   'proporcion': round(proporcion, 4), 'nivel': nivel}
                g['escucha_integra'] = (True if requeridas <= completas else
                    None if requeridas <= vistas_ids and requeridas - conocidas else False)
                secuencia = []
                anterior = None
                for indice, evento, pista in escuchas:
                    if anterior is not None and indice != anterior + 1:
                        secuencia.append((None, None))
                    secuencia.append((evento, pista))
                    anterior = indice
                g['ciclos'] = _ciclos(secuencia, lista)
                completa = [(e, p) if e and e.completo else (None, None)
                            for e, p in secuencia]
                g['ciclos']['escucha_integra'] = _ciclos(completa, lista)['cobertura']
            else:
                g['motivo_sin_ciclos'] = 'lista incompleta o posiciones repetidas'
        resultados.append(g)
    parejas = [{**g, 'canciones': len(g['canciones']), 'roles': dict(g['roles'])}
               for g in duos.values()]
    parejas.sort(key=lambda g: (-g['reproducciones'], g['ids']))
    conexiones = {}
    for (a, b), pareja in duos.items():
        for i, otro, nombre in ((a, b, pareja['artistas'][0]),
                                (b, a, pareja['artistas'][1])):
            g = conexiones.setdefault(i, {'id': i, 'nombre': nombre,
                                         'colaboradores': set(), 'canciones': set()})
            g['colaboradores'].add(otro)
            g['canciones'].update(pareja['canciones'])
    red = [{'id': g['id'], 'nombre': g['nombre'],
            'colaboradores': len(g['colaboradores']), 'canciones': len(g['canciones'])}
           for g in conexiones.values()]
    descubrimientos = [{'id': i, 'primera': d} for i, d in primera.items()]
    seleccion_ids = {a['id'] for e in seleccion if e.valido
                     for a in descripciones[e.cancion]['artistas']}
    fechas = {fecha_local(e, zona) for e in seleccion if e.valido}
    descubrimientos = [d for d in descubrimientos if d['id'] in seleccion_ids
                       and d['primera'] in fechas]
    return {'albumes': sorted(resultados, key=lambda g: (-g['reproducciones'],
                g['id']))[:limite], 'duos': parejas[:limite],
            # El top por variedad puede incluir dúos fuera del top por escuchas.
            'duos_por_canciones': sorted(parejas, key=lambda g: -g['canciones'])[:limite],
            'conexiones': sorted(red, key=lambda g: (-g['colaboradores'], g['id']))[:limite],
            'descubrimientos_artistas': sorted(descubrimientos,
                key=lambda d: (d['primera'], d['id']))[:limite],
            'asignacion': 'edición inferida del vínculo vigente',
            'nota_ciclos': 'Cada métrica consume escuchas sin reutilizarlas en sí misma.'}


## -- ## -- ## -- ## --| DIVERSIDAD Y PROCEDENCIA MUSICAL |-- ## -- ## -- ## -- ##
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
        """Calcula la profundidad y rechaza ciclos o exceso de niveles.

        Args:
            genero: Identificador del género que se va a evaluar.

        Returns:
            Profundidad máxima de sus relaciones superiores.
        """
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
                       zona: ZoneInfo, limite: int, jerarquia: dict | None = None,
                       *, limite_generos: int | None = None) -> dict:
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
            'paises_origen': {origen_comun(p) for p in d['paises']}, 'areas_inicio': d['areas_inicio'],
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
        por_pais = defaultdict(set)
        for pais in d['paises']:
            por_pais[origen_comun(pais)].update(d['origenes_artistas'][pais])
        for pais, ids in por_pais.items():
            g = pasaporte.setdefault(pais, {'artistas': set(), 'escuchas': 0})
            g['escuchas'] += 1
            g['artistas'].update(ids)
    resumen = {c: _medidas(pesos[c], faltan[c], total,
                           (limite_generos or limite) if c == 'generos' else limite)
               for c in campos}
    for campo, etiqueta in [('generos', nombre_genero), ('idiomas_obra', nombre_idioma)]:
        for elemento in resumen[campo]['distribucion']:
            elemento['nombre'] = etiqueta(elemento['valor'])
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
