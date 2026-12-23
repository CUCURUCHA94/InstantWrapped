"""Resume ediciones, ciclos estimados y conexiones entre artistas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.sesiones_personales import fecha_local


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
    albumes, duos = {}, {}
    filas = defaultdict(list)
    for e in seleccion:
        d = descripciones[e.cancion]
        album = d['album']
        grabacion = d['cancion']['id']
        if not e.valido:
            continue
        if album and album['edicion']:
            filas[album['edicion']].append((e.orden, e, grabacion))
        if album:
            g = albumes.setdefault(album['id'], {'id': album['id'],
                'nombre': album['nombre'], 'edicion': album['edicion'],
                'fecha_edicion': album.get('fecha_edicion'),
                'primera_escucha_personal': album.get('primera_escucha_personal'),
                'reproducciones': 0, 'pistas': Counter(), 'completas': set(),
                'duracion_conocida': set()})
            g['reproducciones'] += 1
            g['pistas'][grabacion] += 1
            if e.completo is not None:
                g['duracion_conocida'].add(grabacion)
            if e.completo:
                g['completas'].add(grabacion)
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
        completas = g.pop('completas')
        conocidas = g.pop('duracion_conocida')
        edicion = ediciones.get(g['edicion'])
        g.update(pistas_distintas=len(pistas), concentracion_pista=round(
            max(pistas.values()) / g['reproducciones'], 4), cobertura=None,
            ciclos=None, escucha_integra=None, tipo='desconocido', lista_completa=False)
        if edicion:
            lista = edicion['pistas']
            g.update(tipo=edicion['tipo'], lista_completa=edicion['lista_completa'],
                     version_lista=edicion['version'], pistas_listadas=len(lista))
            #Una grabación repetida no identifica por sí sola una posición.
            if edicion['lista_completa'] and len(set(lista)) == len(lista):
                vistas = sum('mb:' + p in pistas for p in lista)
                proporcion = vistas / len(lista)
                nivel = ('completado' if proporcion == 1 else 'casi_completo'
                         if proporcion >= .75 else 'conocido' if proporcion >= .5
                         else 'explorado' if proporcion >= .25 else 'descubierto'
                         if vistas else 'sin_pistas')
                g['cobertura'] = {'pistas_escuchadas': vistas, 'total': len(lista),
                                   'proporcion': round(proporcion, 4), 'nivel': nivel}
                ids = ['mb:' + p for p in lista]
                g['escucha_integra'] = (True if set(ids) <= completas else
                    None if set(ids) <= set(pistas) and set(ids) - conocidas else False)
                secuencia = []
                anterior = None
                for indice, evento, pista in filas[g['edicion']]:
                    if anterior is not None and indice != anterior + 1:
                        secuencia.append((None, None))
                    secuencia.append((evento, pista))
                    anterior = indice
                g['ciclos'] = _ciclos(secuencia, ids)
                completa = [(e, p) if e and e.completo else (None, None)
                            for e, p in secuencia]
                g['ciclos']['escucha_integra'] = _ciclos(completa, ids)['cobertura']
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
            'conexiones': sorted(red, key=lambda g: (-g['colaboradores'], g['id']))[:limite],
            'descubrimientos_artistas': sorted(descubrimientos,
                key=lambda d: (d['primera'], d['id']))[:limite],
            'asignacion': 'edición inferida del vínculo vigente',
            'nota_ciclos': 'Cada métrica consume escuchas sin reutilizarlas en sí misma.'}
