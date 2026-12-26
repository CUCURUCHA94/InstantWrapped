"""Calcula perfiles históricos y vistas compartibles de identidad musical"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from calendar import monthrange
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.analisis.datos_personales import leer_ediciones, obtener_datos_personales
from src.backend.analisis.identidad_estado import (
    cambiar_preferencias, guardar_identidad, inventario, leer_identidad, preferencias_en,
)
from src.backend.analisis.identidad_logros import (
    conservar_logros, evaluar_logros, mostrar_logros,
)
from src.backend.analisis.identidad_logros_privados import leer_logros_privados
from src.backend.analisis.identidades_personales import (
    describir_canciones, incorporar_primeras_escuchas,
)
from src.backend.analisis.recuerdos_personales import (
    obtener_capsula, resumir_calendario, resumir_meses,
)
from src.backend.analisis.resumen_personal import obtener_rankings
from src.backend.analisis.sesiones_personales import fecha_local, preparar

ARQUETIPOS = {'exploracion': 'Explorador', 'fidelidad': 'Fiel', 'diversidad': 'Ecléctico',
              'nostalgia': 'Nostálgico', 'constancia': 'Constante', 'repeticion': 'Repetidor'}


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
    artistas, dias = Counter(), set()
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
            dias.add(dia)
            bucles += int(evento.bucle)
        cancion = d['cancion']['id']
        anterior = primeras_canciones.setdefault(cancion, dia)
        if seleccionada and (dia - anterior).days >= 365:
            nostalgicas += 1
        for artista in d['artistas']:
            clave = artista['id']
            if clave not in primeras_artistas:
                primeras_artistas[clave] = dia
                if seleccionada:
                    nuevos += 1
            if seleccionada:
                artistas[clave] += 1 / len(d['artistas'])
    inicio = max(desde or primera or hasta, primera or hasta)
    dias_posibles = max(1, (hasta - inicio).days + 1)
    peso = sum(artistas.values())
    valores = {'exploracion': nuevos / len(artistas) if artistas else 0,
        'fidelidad': max(artistas.values(), default=0) / peso if peso else 0,
        'diversidad': 1 - sum((v / peso) ** 2 for v in artistas.values()) if peso else 0,
        'nostalgia': nostalgicas / validas if validas else 0,
        'constancia': len(dias) / dias_posibles,
        'repeticion': bucles / validas if validas else 0}
    return {'indicadores': {k: round(v, 4) for k, v in valores.items()},
            'evidencia': {'escuchas_validas': validas, 'dias_activos': len(dias),
                'dias_observables': dias_posibles if primera else 0,
                'artistas': len(artistas), 'artistas_descubiertos': nuevos,
                'escuchas_de_canciones_antiguas': nostalgicas, 'bucles': bucles},
            'suficiente': validas >= 5 and len(dias) >= 3}


def _arquetipos(medidas: dict) -> list[dict]:
    """Ordena indicadores con desempate estable y exige muestra mínima."""
    if not medidas['suficiente']:
        return []
    orden = sorted(ARQUETIPOS, key=lambda k: (-medidas['indicadores'][k],
                                              list(ARQUETIPOS).index(k)))
    return [{'nombre': ARQUETIPOS[k], 'indicador': k,
             'valor': medidas['indicadores'][k]} for k in orden[:2]]


_UMBRALES_WEB = {
    'exploracion': (0.30, 0.80), 'fidelidad': (0.15, 0.50),
    'diversidad': (0.80, 0.98), 'nostalgia': (0.15, 0.60),
    'constancia': (0.50, 0.95), 'repeticion': (0.05, 0.30),
}
_NOMBRES_INDICADORES = {
    'exploracion': 'Exploración', 'fidelidad': 'Fidelidad',
    'diversidad': 'Diversidad', 'nostalgia': 'Nostalgia',
    'constancia': 'Constancia', 'repeticion': 'Repetición',
}


def construir_perfiles_anuales_web(historia: list, descripciones: dict,
                                    zona, hasta: date) -> list[dict]:
    """Proyecta agregados anuales con cobertura explícita para la vista web."""
    validas = [(fecha_local(e, zona), e) for e in historia
               if e.valido and fecha_local(e, zona) <= hasta]
    if not validas:
        return []
    primera = min(dia for dia, _ in validas)
    perfiles = []
    for anio in range(primera.year, hasta.year + 1):
        inicio = date(anio, 1, 1)
        fin = min(date(anio, 12, 31), hasta)
        medidas = calcular_indicadores(historia, descripciones, zona, inicio, fin)
        previos = [dia for dia, _ in validas if dia < inicio]
        dias_previos = len(set(previos))
        cobertura_90 = (primera <= inicio - timedelta(days=90)
                        and len(previos) >= 5 and dias_previos >= 3)
        cobertura_365 = primera <= fin - timedelta(days=365)
        disponibles = set(_UMBRALES_WEB)
        disponibles.discard('exploracion')
        if cobertura_90 and medidas['evidencia']['artistas']:
            disponibles.add('exploracion')
        if medidas['evidencia']['artistas']:
            disponibles.update(('fidelidad', 'diversidad'))
        if not cobertura_365:
            disponibles.discard('nostalgia')
        if not medidas['evidencia']['escuchas_validas']:
            disponibles.clear()

        suficiencia = medidas['suficiente']
        candidatos = []
        for clave in disponibles:
            valor = medidas['indicadores'][clave]
            comienzo, alto = _UMBRALES_WEB[clave]
            if valor >= comienzo:
                candidatos.append((-(valor - comienzo) / (alto - comienzo), clave))
        candidatos.sort()
        elegidos = candidatos[:2] if suficiencia else []
        if not suficiencia:
            nombre, secundario = 'Perfil en formación', None
        elif elegidos:
            nombre = ARQUETIPOS[elegidos[0][1]]
            secundario = ARQUETIPOS[elegidos[1][1]] if len(elegidos) > 1 else None
        else:
            nombre, secundario = 'Sin un rasgo dominante', None

        avisos = []
        if not suficiencia:
            avisos.append('Perfil en formación: se muestran los valores observados con la muestra disponible.')
        if 'exploracion' not in disponibles:
            avisos.append('No hay historial suficiente para explorar tus primeros descubrimientos; se necesitan 90 días previos, cinco escuchas válidas y tres días distintos.')
        if 'nostalgia' not in disponibles:
            avisos.append('Cobertura parcial: se necesita al menos un año de historial anterior al corte para medir nostalgia.')
        if not medidas['evidencia']['artistas']:
            avisos.append('No hay créditos de artista suficientes para medir fidelidad ni diversidad en este año.')
        if not medidas['evidencia']['escuchas_validas']:
            avisos.append('No hay escuchas válidas en este año; sus indicadores no están disponibles.')
        if fin < date(anio, 12, 31):
            avisos.append('Este año todavía está en curso.')
        hechos = []
        if suficiencia and not elegidos:
            orden = sorted(disponibles, key=lambda clave: (-medidas['indicadores'][clave], clave))
            hechos = [f"{_NOMBRES_INDICADORES[clave]}: {round(100 * medidas['indicadores'][clave], 1)} %"
                      for clave in orden[:2]]
        valores = {clave: (medidas['indicadores'][clave] if clave in disponibles else None)
                   for clave in _UMBRALES_WEB}
        perfiles.append({
            'anio': anio,
            'desde': max(inicio, primera),
            'hasta': fin,
            'perfil': nombre,
            'secundario': secundario,
            'indicadores': valores,
            'disponibles': sorted(disponibles),
            'evidencia': {
                'escuchas_validas': medidas['evidencia']['escuchas_validas'],
                'dias_activos': medidas['evidencia']['dias_activos'],
                'dias_observables': medidas['evidencia']['dias_observables'],
                'escuchas_previas': len(previos),
                'dias_previos': dias_previos,
                'historial_previo_90_dias': cobertura_90,
                'historial_anterior_365_dias': cobertura_365,
            },
            'avisos': avisos,
            'hechos': hechos,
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
    seleccion = [e for e in historia if desde is None or fecha_local(e, zona) >= desde]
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
        'arquetipos_anteriores': _arquetipos(anterior)}
    inicio_real = desde or min((fecha_local(e, zona) for e in historia if e.valido),
                               default=hasta)
    dias = max(1, (hasta - inicio_real).days + 1)
    rankings = obtener_rankings(seleccion, descripciones, zona, dias, 5)['rankings']
    favoritos = {tipo: [{k: f[k] for k in ('id', 'nombre', 'estimacion', 'reproducciones')}
                         for f in ranking['favoritos_estimados']]
                 for tipo, ranking in rankings.items()}
    preferencias = preferencias_en(datos, hasta)
    return {'periodo': {'desde': inicio_real, 'hasta': hasta, 'anio': anio},
            **medidas, 'arquetipo_principal': arquetipos[0] if arquetipos else None,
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
