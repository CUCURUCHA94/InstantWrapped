"""Construye calendarios y recuerdos a partir de escuchas observadas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import Counter, defaultdict
from datetime import date, timedelta

from src.backend.analisis.sesiones_personales import fecha_local


def _aniversario(anterior: date, actual: date) -> bool:
    """Traslada el 29 de febrero al 28 en años sin día bisiesto."""
    if anterior.year >= actual.year:
        return False
    try:
        aniversario = anterior.replace(year=actual.year)
    except ValueError:
        aniversario = date(actual.year, 2, 28)
    return aniversario == actual


def resumir_calendario(eventos: list, descripciones: dict, zona, hasta: date,
                       anio: int | None = None) -> list[dict]:
    """Resume días activos y récords diarios usando solo datos hasta el corte."""
    dias = defaultdict(list)
    for evento in eventos:
        dia = fecha_local(evento, zona)
        if dia <= hasta and evento.ms and evento.ms > 0:
            dias[dia].append(evento)
    artistas, canciones = set(), {}
    maximo = 0
    salida = []
    for dia, filas in sorted(dias.items()):
        nuevos, retornos = set(), {}
        for evento in filas:
            if not evento.valido:
                continue
            d = descripciones[evento.cancion]
            for artista in d['artistas']:
                if artista['id'] not in artistas:
                    nuevos.add(artista['id'])
                artistas.add(artista['id'])
            cancion = d['cancion']
            anterior = canciones.get(cancion['id'])
            if anterior and (dia - anterior).days >= 180:
                retornos[cancion['id']] = {'nombre': cancion['nombre'],
                    'ultima': anterior, 'ausencia_dias': (dia - anterior).days}
            canciones[cancion['id']] = dia
        tiempo = sum(e.ms for e in filas)
        record = tiempo > maximo
        maximo = max(maximo, tiempo)
        if anio is None or dia.year == anio:
            salida.append({'fecha': dia, 'tiempo_ms': tiempo,
                'escuchas_validas': sum(e.valido for e in filas),
                'artistas_nuevos': len(nuevos), 'redescubrimientos': list(retornos.values()),
                'record_tiempo_observado': record})
    return salida


def resumir_meses(dias: list[dict]) -> list[dict]:
    """Compara meses observados consecutivos sin asumir cobertura completa."""
    meses = {}
    for dia in dias:
        fecha = dia['fecha']
        indice = fecha.year * 12 + fecha.month - 1
        mes = meses.setdefault(indice, {'anio': fecha.year, 'mes': fecha.month,
            'dias_activos': 0, 'tiempo_ms': 0, 'escuchas_validas': 0, 'artistas_nuevos': 0})
        mes['dias_activos'] += 1
        for campo in ('tiempo_ms', 'escuchas_validas', 'artistas_nuevos'):
            mes[campo] += dia[campo]
    for indice, mes in meses.items():
        anterior = meses.get(indice - 1)
        mes['cambio_escuchas'] = (mes['escuchas_validas'] - anterior['escuchas_validas']
                                  if anterior else None)
    return list(meses.values())


def _evolucion(eventos: list, descripciones: dict, zona, fecha: date) -> dict | None:
    """Busca un cambio de artista entre dos ventanas de treinta días."""
    if fecha.toordinal() < 61:
        return None
    inicio = fecha - timedelta(days=29)
    anterior = inicio - timedelta(days=30)
    ventanas = [Counter(), Counter()]
    dias = [set(), set()]
    escuchas = [0, 0]
    nombres = {}
    for evento in eventos:
        dia = fecha_local(evento, zona)
        if not evento.valido or not anterior <= dia <= fecha:
            continue
        indice = int(dia >= inicio)
        dias[indice].add(dia)
        escuchas[indice] += 1
        for artista in descripciones[evento.cancion]['artistas']:
            ventanas[indice][artista['id']] += 1
            nombres[artista['id']] = artista['nombre']
    if any(len(d) < 3 or n < 5 for d, n in zip(dias, escuchas)):
        return None
    if any(len([n for n in v.values() if n == max(v.values())]) != 1 for v in ventanas):
        return None
    lideres = [sorted(v.items(), key=lambda par: (-par[1], par[0]))[0][0] for v in ventanas]
    if lideres[0] == lideres[1]:
        return None
    return {'tipo': 'evolucion', 'fecha': fecha, 'antes': nombres[lideres[0]],
            'ahora': nombres[lideres[1]], 'desde_anterior': anterior, 'desde_actual': inicio}


def obtener_capsula(eventos: list, descripciones: dict, zona, fecha: date) -> dict:
    """Selecciona un recuerdo reproducible sin usar fechas posteriores."""
    primeras, ultimas, dias = {}, {}, Counter()
    candidatos = []
    for evento in eventos:
        dia = fecha_local(evento, zona)
        if dia > fecha or not evento.ms or evento.ms <= 0:
            continue
        dias[dia] += evento.ms
        if not evento.valido:
            continue
        cancion = descripciones[evento.cancion]['cancion']
        clave = cancion['id']
        if clave not in primeras:
            primeras[clave] = {'fecha': dia, 'nombre': cancion['nombre']}
        anterior = ultimas.get(clave)
        if dia == fecha and anterior and (dia - anterior).days >= 180:
            candidatos.append({'tipo': 'redescubrimiento', 'fecha': anterior,
                               'nombre': cancion['nombre']})
        ultimas[clave] = dia
    for dato in primeras.values():
        if _aniversario(dato['fecha'], fecha):
            candidatos.append({'tipo': 'aniversario', **dato})
    if dias.get(fecha) and dias[fecha] > max((v for d, v in dias.items() if d < fecha),
                                             default=0):
        candidatos.append({'tipo': 'record_diario_observado', 'fecha': fecha,
                           'tiempo_ms': dias[fecha]})
    evolucion = _evolucion(eventos, descripciones, zona, fecha)
    if evolucion:
        candidatos.append(evolucion)
    if not candidatos:
        candidatos = [{'tipo': 'primera_escucha', **dato} for dato in primeras.values()
                      if dato['fecha'] < fecha]
    candidatos.sort(key=lambda c: (c['tipo'], c['fecha'], c.get('nombre', '')))
    posicion = fecha.toordinal()
    if candidatos and all(c['tipo'] == 'primera_escucha' for c in candidatos):
        posicion //= 7
        if len(candidatos) == 1 and fecha.toordinal() % 7:
            candidatos = []
    elegido = candidatos[posicion % len(candidatos)] if candidatos else None
    return {'fecha': fecha, 'recuerdo': elegido, 'candidatos': len(candidatos)}
