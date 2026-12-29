"""Clasifica escuchas y resume sesiones, hábitos y maratones"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import Counter, defaultdict
from datetime import date, timedelta, timezone
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import Escucha


#----| Identidad de grabación o pista local aún sin resolver
def clave_cancion(id_cancion: int, canciones: dict) -> str:
    """Separa grabaciones enlazadas de pistas sin identidad pública."""
    grabacion = canciones[id_cancion]['grabacion']
    return 'mb:' + grabacion if grabacion else f'local:{id_cancion}'


#----| Secuencia global antes de seleccionar el periodo
def preparar(eventos: list[Escucha], canciones: dict,
             anotaciones: list | None = None) -> dict:
    """Aplica las reglas personales sin alterar los eventos históricos."""
    calidad = Counter()
    anterior = previo_positivo = None
    sesion = continua = maraton = 0
    anotaciones = anotaciones or []
    for indice, evento in enumerate(eventos):
        evento.orden = indice
        ms = evento.ms_tramo if evento.ms_tramo is not None else evento.ms
        original = evento.ms_original if evento.ms_original is not None else ms
        duracion = canciones[evento.cancion]['datos'].get('duracion_ms')
        duracion = duracion if type(duracion) is int and duracion > 0 else None
        if ms is None or ms <= 0:
            calidad['nulos' if ms is None else 'ceros' if ms == 0 else 'negativos'] += 1
            anterior = evento
            continue
        corto = (duracion is not None and duracion < 30000 and
                 ms >= duracion * .9 and evento.fin == 'trackdone' and
                 evento.salto is not True)
        evento.valido = ms >= 30000 or corto
        evento.completo = ms >= duracion * .9 if duracion else None
        calidad['validas' if evento.valido else
                'accidentales' if ms < 5000 else 'breves'] += 1
        if duracion and original > max(duracion * 1.1, duracion + 10000):
            calidad['duracion_sospechosa'] += 1
        if previo_positivo:
            diferencia = (evento.instante.astimezone(timezone.utc) -
                          previo_positivo.instante.astimezone(timezone.utc))
            pausa = int(diferencia.total_seconds() * 1000) - ms
            evento.pausa_ms = max(0, pausa)
            if pausa + ms - original < 0:
                calidad['solapes'] += 1
        else:
            pausa = None
        if indice < len(anotaciones):
            (evento.valido, evento.completo, evento.bucle, evento.sesion,
             evento.continua, evento.maraton, evento.pausa_ms) = anotaciones[indice]
            sesion, continua, maraton = evento.sesion, evento.continua, evento.maraton
            anterior = previo_positivo = evento
            continue
        if pausa is None or pausa > 60000:
            continua += 1
        if pausa is None or pausa > 300000:
            sesion += 1
        if pausa is None or pausa > 900000:
            maraton += 1
        evento.sesion, evento.continua, evento.maraton = sesion, continua, maraton
        if (anterior and anterior.valido and evento.valido and pausa is not None
                and pausa <= 60000 and clave_cancion(anterior.cancion, canciones)
                == clave_cancion(evento.cancion, canciones)):
            evento.bucle = True
        anterior = previo_positivo = evento
    return dict(calidad)


def fecha_local(evento: Escucha, zona: ZoneInfo) -> date:
    """Devuelve el día del final de la escucha en la zona elegida."""
    return evento.instante.astimezone(zona).date()


def seleccionar(eventos: list[Escucha], desde: date | None,
                zona: ZoneInfo) -> list[Escucha]:
    """Selecciona desde el día inicial; la lectura ya aplicó el final."""
    return [e for e in eventos if e.ms is not None and e.ms > 0 and
            (desde is None or fecha_local(e, zona) >= desde)]


def _estacion(fecha: date) -> str:
    """Agrupa por estaciones meteorológicas del hemisferio norte."""
    return ('invierno', 'primavera', 'verano', 'otoño')[(fecha.month % 12) // 3]


def _grupos(eventos: list[Escucha], campo: str, ids: set[int],
            zona: ZoneInfo) -> list[dict]:
    """Resume grupos que tocan el periodo, conservando su inicio anterior."""
    grupos = defaultdict(list)
    for evento in eventos:
        if evento.ms and evento.ms > 0:
            grupos[getattr(evento, campo)].append(evento)
    ultimo_grupo = max(grupos, default=None)
    resultado = []
    for clave, grupo in grupos.items():
        elegidos = [e for e in grupo if e.id in ids]
        if not elegidos:
            continue
        tiempo = sum(e.ms for e in grupo)
        plataformas = [e.plataforma for e in grupo]
        cambios = sum(a != b for a, b in zip(plataformas, plataformas[1:])
                      if a is not None and b is not None)
        etiqueta = ('legendaria' if tiempo > 36000000 else
                    'épica' if tiempo >= 21600000 else
                    'extrema' if tiempo >= 14400000 else
                    'maratón' if tiempo >= 7200000 else
                    'prolongada' if tiempo >= 3600000 else 'normal')
        resultado.append({
            'id': clave, 'inicio_estimado': (grupo[0].instante.astimezone(timezone.utc)
                - timedelta(milliseconds=grupo[0].ms_tramo or grupo[0].ms)).astimezone(zona),
            'fin': grupo[-1].instante.astimezone(zona),
            'inicio_anterior_al_periodo': grupo[0].id not in ids,
            'cierre_observado': clave != ultimo_grupo,
            'tiempo_ms': tiempo, 'tiempo_periodo_ms': sum(e.ms for e in elegidos),
            'escuchas': len(grupo), 'cambios_plataforma': cambios,
            'pausas_ms': sum(e.pausa_ms or 0 for e in grupo[1:]),
            'banda': etiqueta,
        })
    return resultado


#----| Sesiones y distribución de hábitos
def _referencias(eventos: list[Escucha], corte: date | None,
                 zona: ZoneInfo) -> dict:
    """Agrupa solo la historia anterior al periodo seleccionado."""
    if corte is None:
        return {'escuchas': 0, 'por_grupo': {}}
    grupos = {k: Counter() for k in ('dias_iso', 'horas', 'estaciones')}
    total = 0
    for e in eventos:
        local = e.instante.astimezone(zona)
        if local.date() >= corte:
            break
        if not e.ms or e.ms < 0:
            continue
        total += 1
        grupos['dias_iso'][local.isoweekday()] += 1
        grupos['horas'][local.hour] += 1
        grupos['estaciones'][_estacion(local.date())] += 1
    return {'escuchas': total, 'por_grupo': {k: dict(v) for k, v in grupos.items()}}


def _ventanas_sesiones(eventos: list[Escucha], zona: ZoneInfo,
                        hasta: date | None) -> dict:
    """Compara actividad y sesiones en ventanas de igual duración."""
    if hasta is None or hasta.toordinal() < 731:
        return {}
    primeros = {}
    dias = []
    for e in eventos:
        if not e.ms or e.ms < 0:
            continue
        dia = fecha_local(e, zona)
        primeros.setdefault(e.sesion, dia)
        dias.append((dia, e))

    def resumir(desde: date, fin: date) -> dict:
        """Resume actividad y sesiones iniciadas en una ventana inclusiva.

        Args:
            desde: Primer día incluido en la ventana.
            fin: Último día incluido en la ventana.

        Returns:
            Totales de actividad y sesiones de la ventana.
        """
        filas = [(d, e) for d, e in dias if desde <= d <= fin]
        sesiones = {e.sesion for _, e in filas}
        return {'escuchas': len(filas), 'tiempo_ms': sum(e.ms for _, e in filas),
                'dias_activos': len({d for d, _ in filas}),
                'sesiones_presentes': len(sesiones),
                'sesiones_iniciadas': sum(desde <= primeros[s] <= fin for s in sesiones),
                'pausas_ms': sum(e.pausa_ms or 0 for _, e in filas)}

    resultado = {}
    for n in (7, 30, 90, 365):
        inicio = hasta - timedelta(days=n - 1)
        fin_anterior = inicio - timedelta(days=1)
        inicio_anterior = inicio - timedelta(days=n)
        resultado[str(n)] = {'desde': inicio, 'hasta': hasta,
            'desde_anterior': inicio_anterior, 'hasta_anterior': fin_anterior,
            'actual': resumir(inicio, hasta),
            'anterior': resumir(inicio_anterior, fin_anterior)}
    return resultado


def obtener_sesiones(eventos: list[Escucha], seleccion: list[Escucha],
                     zona: ZoneInfo, desde: date | None = None,
                     hasta: date | None = None, limite: int | None = None) -> dict:
    """Describe pausas, franjas y grupos sin consultar datos posteriores."""
    franjas, dias, horas, estaciones, plataformas, inicios, finales = (
        Counter() for _ in range(7))
    for e in seleccion:
        local = e.instante.astimezone(zona)
        franja = ('madrugada' if 5 <= local.hour < 9 else
                  'mañana' if 9 <= local.hour < 14 else
                  'tarde' if 14 <= local.hour < 21 else 'noche')
        for contador, clave in ((franjas, franja), (dias, local.isoweekday()),
                (horas, local.hour), (estaciones, _estacion(local.date())),
                (plataformas, e.plataforma or 'desconocida'),
                (inicios, e.inicio or 'desconocido'), (finales, e.fin or 'desconocido')):
            contador[clave] += 1
    ids = {e.id for e in seleccion}
    grupos = {campo: _grupos(eventos, campo, ids, zona)
              for campo in ('continua', 'sesion', 'maraton')}
    totales_grupos = {campo: len(lista) for campo, lista in grupos.items()}
    if limite is not None:
        if limite < 1:
            raise ValueError('El límite debe ser positivo')
        grupos = {campo: lista[-limite:][::-1] for campo, lista in grupos.items()}
    referencia = _referencias(eventos, desde, zona)
    comparacion = {}
    for campo, actual in (('dias_iso', dias), ('horas', horas),
                          ('estaciones', estaciones)):
        anterior = referencia['por_grupo'].get(campo, {})
        comparacion[campo] = [{'valor': k,
            'cuota_actual': round(actual[k] / len(seleccion), 4) if seleccion else 0,
            'cuota_anterior': round(anterior.get(k, 0) / referencia['escuchas'], 4)
                              if referencia['escuchas'] else None}
            for k in sorted(actual.keys() | anterior.keys())]
    return {'escuchas': len(seleccion), 'tiempo_ms': sum(e.ms for e in seleccion),
            'franjas': dict(franjas), 'dias_iso': dict(dias), 'horas': dict(horas),
            'estaciones': dict(estaciones), 'plataformas': dict(plataformas),
            'motivos_inicio': dict(inicios), 'motivos_fin': dict(finales),
            'grupos': grupos, 'totales_grupos': totales_grupos,
            'referencia_anterior': referencia['escuchas'],
            'comparacion_cuotas': comparacion,
            'ventanas': _ventanas_sesiones(eventos, zona, hasta or
                (fecha_local(eventos[-1], zona) if eventos else None))}
