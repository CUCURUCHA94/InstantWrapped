"""Calcula perfiles históricos y vistas compartibles de identidad musical"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from calendar import monthrange
from collections import Counter
from math import log
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.analisis.datos_personales import (
    describir_canciones, incorporar_primeras_escuchas, leer_ediciones,
    obtener_datos_personales,
)
from src.backend.analisis.estado_personal import (
    cambiar_preferencias, guardar_identidad, inventario, leer_identidad, preferencias_en,
)
from src.backend.analisis.identidad_logros import (
    conservar_logros, evaluar_logros, leer_logros_privados, mostrar_logros,
)
from src.backend.analisis.personalidades import puntuar
from src.backend.analisis.resumen_personal import (
    obtener_capsula, obtener_rankings, resumir_calendario, resumir_meses,
)
from src.backend.analisis.sesiones_personales import fecha_local, preparar, seleccionar

MS_DIA_COMPLETO = 120 * 60 * 1000


@dataclass
class OpcionesIdentidad:
    """Agrupa las opciones de consulta y personalización de la CLI."""

    fecha: date | None = None
    anio: int | None = None
    nivel: str = 'social'
    incluir_declarados: bool = False
    ediciones: Path | None = None
    ranura: str | None = None
    opcion: str | None = None
    tipo: str | None = None
    valores: list[str] | None = None


def calcular_indicadores(historia: list, descripciones: dict, zona, desde: date | None,
                         hasta: date) -> dict:
    """Mide proporciones observadas sin usar escuchas posteriores al corte."""
    primeras_artistas, primeras_canciones = {}, {}
    artistas, dias, presencias = Counter(), Counter(), Counter()
    ultimas = {}
    regresos = 0
    previas, dias_previos = 0, set()
    validas = nuevos = nostalgicas = bucles = 0
    primera = None
    for evento in historia:
        dia = fecha_local(evento, zona)
        if dia > hasta or not evento.valido:
            continue
        primera = primera or dia
        d = descripciones[evento.cancion]
        seleccionada = desde is None or dia >= desde
        if seleccionada:
            validas += 1
            dias[dia] += evento.ms or 0
            bucles += int(evento.bucle)
        else:
            previas += 1
            dias_previos.add(dia)
        cancion = d['cancion']['id']
        anterior = primeras_canciones.setdefault(cancion, dia)
        if seleccionada:
            if (dia - anterior).days >= 365:
                nostalgicas += 1
            elif cancion in ultimas and (dia - ultimas[cancion]).days >= 180:
                regresos += 1
        ultimas[cancion] = dia
        for artista in d['artistas']:
            clave = artista['id']
            primeras_artistas.setdefault(clave, dia)
            if seleccionada:
                presencias[clave] += 1
                artistas[clave] += 1 / len(d['artistas'])
    recurrentes = [k for k, n in presencias.items() if n >= 3]
    nuevos = sum(desde is None or primeras_artistas[k] >= desde for k in recurrentes)
    inicio = max(desde or primera or hasta, primera or hasta)
    dias_posibles = max(1, (hasta - inicio).days + 1)
    peso = sum(artistas.values())
    cobertura_90 = bool(primera and desde and primera <= desde - timedelta(days=90)
                        and previas >= 5 and len(dias_previos) >= 3)
    cobertura_365 = bool(primera and primera <= hasta - timedelta(days=365))
    disponibles = set()
    if validas:
        disponibles.update(('repeticion', 'constancia'))
        if artistas:
            disponibles.update(('fidelidad', 'diversidad'))
            if cobertura_90 and recurrentes:
                disponibles.add('exploracion')
        if cobertura_365:
            disponibles.add('nostalgia')
    dias_ponderados = sum(min(ms / MS_DIA_COMPLETO, 1) for ms in dias.values())
    entropia = -sum((v / peso) * log(v / peso) for v in artistas.values())
    valores = {'exploracion': nuevos / len(recurrentes) if recurrentes else 0,
        'fidelidad': sum(v for _, v in artistas.most_common(5)) / peso if peso else 0,
        'diversidad': entropia / log(len(artistas)) if len(artistas) > 1 else 0,
        'nostalgia': (nostalgicas + regresos) / validas if validas else 0,
        'constancia': len(dias) / dias_posibles,
        'repeticion': bucles / validas if validas else 0}
    intensidad = {**valores, 'fidelidad': valores['fidelidad'] * 2,
                   'constancia': dias_ponderados / dias_posibles,
                   'diversidad': entropia / log(max(20, len(artistas))),
                   'repeticion': valores['repeticion'] * 4}
    return {'indicadores': {k: round(v, 4) for k, v in valores.items()},
            'intensidades': {k: round(min(1, max(0, v)), 4) for k, v in intensidad.items()},
            'disponibles': sorted(disponibles),
            'constancia_ponderada': round(dias_ponderados / dias_posibles, 4),
            'evidencia': {'escuchas_validas': validas, 'dias_activos': len(dias),
                'escuchas_previas': previas, 'dias_previos': len(dias_previos),
                'historial_previo_90_dias': cobertura_90,
                'historial_anterior_365_dias': cobertura_365,
                'dias_observables': dias_posibles if primera else 0,
                'artistas_recurrentes': len(recurrentes), 'regresos_adicionales': regresos,
                'artistas': len(artistas), 'artistas_descubiertos': nuevos,
                'escuchas_de_canciones_antiguas': nostalgicas, 'bucles': bucles},
            'suficiente': validas >= 5 and len(dias) >= 3}


def _arquetipos(medidas: dict) -> list[dict]:
    """La CLI y el informe aplican los mismos filtros y la misma puntuación."""
    if not medidas['suficiente']:
        return []
    return puntuar(medidas['intensidades'], set(medidas['disponibles']),
                   medidas['constancia_ponderada'])


def construir_perfiles_anuales_web(historia: list, descripciones: dict,
                                    zona, hasta: date) -> list[dict]:
    """Proyecta agregados anuales con cobertura explícita para la vista web."""
    primera = min((fecha_local(e, zona) for e in historia if e.valido), default=None)
    if primera is None or primera > hasta:
        return []
    perfiles = []
    for anio in range(primera.year, hasta.year + 1):
        inicio = date(anio, 1, 1)
        fin = min(date(anio, 12, 31), hasta)
        medidas = calcular_indicadores(historia, descripciones, zona, inicio, fin)
        evidencia = medidas['evidencia']
        disponibles = medidas['disponibles']
        candidatos = _arquetipos(medidas)
        avisos = []
        if not medidas['suficiente']:
            avisos.append('Perfil en formación. Se necesitan cinco escuchas válidas en tres días distintos.')
        if not evidencia['artistas_recurrentes']:
            avisos.append('Para medir exploración hace falta algún artista con tres escuchas válidas.')
        if not evidencia['historial_previo_90_dias']:
            avisos.append('Para medir descubrimientos se necesitan 90 días previos, cinco escuchas válidas y tres días distintos.')
        if 'nostalgia' not in disponibles:
            avisos.append('Falta un año de historial anterior al corte para medir nostalgia.')
        elif primera + timedelta(days=365) > inicio:
            referencia = (primera + timedelta(days=365)).strftime('%d/%m/%Y')
            avisos.append(f'Solo hay 365 días de referencia para nostalgia desde el {referencia}.')
        if not evidencia['artistas']:
            avisos.append('Faltan créditos de artista para medir fidelidad y diversidad.')
        if not evidencia['escuchas_validas']:
            avisos = ['No hay escuchas válidas en este año.']
        perfiles.append({
            'anio': anio,
            'desde': max(inicio, primera),
            'hasta': fin,
            'perfil': candidatos[0]['nombre'] if candidatos else 'Perfil en formación',
            'secundario': candidatos[1]['nombre'] if len(candidatos) > 1 else None,
            'personalidades': candidatos,
            'constancia_ponderada': medidas['constancia_ponderada'],
            'intensidades': {k: v if k in disponibles else None
                             for k, v in medidas['intensidades'].items()},
            'indicadores': {k: v if k in disponibles else None
                            for k, v in medidas['indicadores'].items()},
            'disponibles': disponibles,
            'evidencia': {k: evidencia[k] for k in (
                'escuchas_validas', 'dias_activos', 'dias_observables', 'escuchas_previas',
                'dias_previos', 'historial_previo_90_dias', 'historial_anterior_365_dias',
                'escuchas_de_canciones_antiguas', 'regresos_adicionales', 'bucles',
                'artistas_recurrentes', 'artistas_descubiertos', 'artistas')},
            'avisos': avisos,
            'hechos': [],
        })
    return perfiles


def _periodo(anio: int | None, fecha: date) -> tuple[date | None, date]:
    """Acota un perfil anual al último día conocido."""
    if anio is None:
        return None, fecha
    if not 3 <= anio <= fecha.year:
        raise ValueError('El año debe estar entre 3 y el año de corte')
    return date(anio, 1, 1), min(date(anio, 12, 31), fecha)


def construir_perfil(historia: list, descripciones: dict, zona, fecha: date,
                     anio: int | None, datos: dict) -> dict:
    """Construye un perfil y compara indicadores con el periodo anterior."""
    desde, hasta = _periodo(anio, fecha)
    historia = [e for e in historia if fecha_local(e, zona) <= hasta]
    seleccion = seleccionar(historia, desde, zona)
    medidas = calcular_indicadores(historia, descripciones, zona, desde, hasta)
    arquetipos = _arquetipos(medidas)
    if anio:
        anterior_desde = date(anio - 1, 1, 1)
        dia = min(hasta.day, monthrange(anio - 1, hasta.month)[1])
        anterior_hasta = date(anio - 1, hasta.month, dia)
    else:
        anterior_hasta = hasta - timedelta(days=365)
        anterior_desde = anterior_hasta - timedelta(days=364)
    anterior = calcular_indicadores(historia, descripciones, zona,
                                    anterior_desde, anterior_hasta)
    actual_comparable = (medidas if anio else calcular_indicadores(
        historia, descripciones, zona, anterior_hasta + timedelta(days=1), hasta))
    comparacion = {'desde': anterior_desde, 'hasta': anterior_hasta,
        'cambios': {k: round(actual_comparable['indicadores'][k] - v, 4)
                    for k, v in anterior['indicadores'].items()}
                   if anterior['suficiente'] and actual_comparable['suficiente'] else None,
        'arquetipos_anteriores': _arquetipos(anterior)[:2]}
    inicio_real = desde or min((fecha_local(e, zona) for e in historia if e.valido),
                               default=hasta)
    dias = max(1, (hasta - inicio_real).days + 1)
    rankings = obtener_rankings(seleccion, descripciones, zona, dias, 5)['rankings']
    favoritos = {tipo: [{k: f[k] for k in ('id', 'nombre', 'estimacion', 'reproducciones')}
                         for f in ranking['favoritos_estimados']]
                 for tipo, ranking in rankings.items()}
    preferencias = preferencias_en(datos, hasta)
    return {'periodo': {'desde': inicio_real, 'hasta': hasta, 'anio': anio},
            **medidas, 'personalidades': arquetipos,
            'arquetipo_principal': arquetipos[0] if arquetipos else None,
            'arquetipo_secundario': arquetipos[1] if arquetipos else None,
            'comparacion': comparacion, 'favoritos_calculados': favoritos,
            'favoritos_declarados': preferencias['declarados'],
            'personalizacion': preferencias['equipado'],
            'nota': 'Los indicadores describen el historial disponible.'}


def preparar_compartir(perfil: dict, nivel: str = 'social',
                      incluir_declarados: bool = False) -> dict:
    """Proyecta campos permitidos sin incluir identificadores ni eventos."""
    if nivel not in ('basico', 'social', 'completo'):
        raise ValueError('Nivel de compartir inválido')
    salida = {'formato': 'instantwrapped-carta-1', 'nivel': nivel,
              'anio': perfil['periodo']['anio'],
              'arquetipo': (perfil['arquetipo_principal'] or {}).get('nombre'),
              'personalizacion': dict(perfil['personalizacion'])}
    if nivel != 'basico':
        salida['favoritos'] = {k: [f['nombre'] for f in v]
                               for k, v in perfil['favoritos_calculados'].items()}
    if nivel == 'completo':
        salida['indicadores'] = dict(perfil['indicadores'])
        salida['arquetipo_secundario'] = (perfil['arquetipo_secundario'] or {}).get('nombre')
        salida['evidencia_agregada'] = dict(perfil['evidencia'])
    if incluir_declarados:
        salida['favoritos_declarados'] = perfil['favoritos_declarados']
    return salida


def ejecutar_identidad(accion: str, archivo: Path, zona: str = settings.ZONA_HORARIA,
                       zona_origen: str = settings.ZONA_ORIGEN,
                       opciones: OpcionesIdentidad | None = None) -> dict:
    """Coordina consultas y cambios explícitos de identidad local."""
    opciones = opciones or OpcionesIdentidad()
    tz = ZoneInfo(zona)
    ZoneInfo(zona_origen)
    hoy = datetime.now(tz).date()
    fecha = opciones.fecha or hoy
    if fecha > hoy or fecha.year < 3:
        raise ValueError('La fecha debe estar entre el año 3 y hoy')
    datos, huella = leer_identidad(archivo)
    if accion in ('equipar', 'declarar'):
        cambiar_preferencias(datos, hoy, opciones.ranura, opciones.opcion,
                            opciones.tipo, opciones.valores)
        guardar_identidad(archivo, datos, huella)
        return preferencias_en(datos, hoy)
    if accion == 'personalizacion':
        return {'equipado': preferencias_en(datos, fecha)['equipado'],
                'inventario': inventario(datos, fecha)}
    if accion not in ('perfil', 'compartir', 'logros', 'actualizar', 'capsula', 'calendario'):
        raise ValueError('Operación de identidad inválida')
    _, corte = _periodo(opciones.anio, fecha)
    if accion in ('capsula', 'logros', 'actualizar'):
        corte = fecha
    historia, canciones = obtener_datos_personales(corte, zona, zona_origen)
    historia = [e for e in historia if fecha_local(e, tz) <= corte]
    preparar(historia, canciones)
    descripciones = describir_canciones(canciones)
    incorporar_primeras_escuchas(historia, descripciones, tz)
    if accion in ('perfil', 'compartir'):
        perfil = construir_perfil(historia, descripciones, tz, fecha, opciones.anio, datos)
        salida = (preparar_compartir(perfil, opciones.nivel, opciones.incluir_declarados)
                  if accion == 'compartir' else perfil)
    elif accion == 'capsula':
        salida = obtener_capsula(historia, descripciones, tz, fecha)
    elif accion == 'calendario':
        anio = opciones.anio or fecha.year
        dias = resumir_calendario(historia, descripciones, tz, corte, anio)
        salida = {'anio': anio, 'hasta': corte, 'dias': dias, 'meses': resumir_meses(dias)}
    else:
        privados = leer_logros_privados()
        evaluacion = evaluar_logros(historia, descripciones, tz,
                                    leer_ediciones(opciones.ediciones), privados)
        logros = conservar_logros(datos['logros'], evaluacion['encontrados'])
        salida = mostrar_logros(logros, evaluacion['progreso'], fecha, privados)
        if accion == 'actualizar':
            salida['logros_nuevos'] = len(logros.keys() - datos['logros'].keys())
            datos['logros'] = logros
            guardar_identidad(archivo, datos, huella)
    return salida
