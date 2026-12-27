"""Evalúa logros musicales con evidencia fechada y visibilidad gradual."""
from datetime import date, timezone

from src.backend.analisis.identidad_catalogo_logros import (
    CATALOGO, EXPLICACIONES_ESPECIALES, REGLAS,
)
from src.backend.analisis.identidad_logros_avanzados import evaluar_avanzados
from src.backend.analisis.identidad_logros_privados import catalogo_con_privados
from src.backend.analisis.sesiones_personales import fecha_local

POR_CAMPO = {campo: [clave for clave, regla in REGLAS.items() if regla == campo]
             for campo in set(REGLAS.values())}


def _tiempo_escucha(evento, cancion: dict) -> int:
    """Limita tiempos anómalos usando la duración conocida o treinta minutos."""
    duracion = cancion.get('duracion_ms')
    limite = (duracion if isinstance(duracion, int) and not isinstance(duracion, bool)
              and duracion > 0 else 1800000)
    return min(max(evento.ms or 0, 0), limite)


def _registrar_album(album: dict, clave: str, dia: date, ediciones: dict,
                     pistas_album: dict, registrar) -> None:
    """Separa las pistas escuchadas por edición antes de completar un álbum."""
    ficha = {'tipo': 'album', 'id': album['id'], 'nombre': album['nombre']}
    registrar('albumes', album['id'], dia, ficha)
    edicion = ediciones.get(album['edicion'])
    if not edicion or not edicion['lista_completa'] or not clave.startswith('mb:'):
        return
    esperadas = {'mb:' + p for p in edicion['pistas']}
    if clave not in esperadas:
        return
    escuchadas = pistas_album.setdefault((album['id'], album['edicion']), set())
    escuchadas.add(clave)
    if esperadas and len(esperadas) == len(edicion['pistas']) and esperadas <= escuchadas:
        registrar('completos', album['id'], dia, ficha)


def evaluar_logros(eventos: list, descripciones: dict, zona, ediciones: dict,
                   privados: dict | None = None) -> dict:
    """Evalúa hitos cronológicos sobre escuchas válidas y evidencia disponible."""
    vistos = {campo: set() for campo in POR_CAMPO}
    maximos = dict.fromkeys(POR_CAMPO, 0)
    encontrados, ultimas, pistas_album = {}, {}, {}
    dias_cancion, dias_artista = {}, {}
    artistas_dia, canciones_sesion = set(), set()
    dia_anterior = sesion_anterior = None
    racha = milisegundos = 0

    def alcanzar(campo: str, cantidad: int, dia: date, contexto: dict) -> None:
        """Registra el primer instante en que se alcanza cada meta."""
        if cantidad <= maximos[campo]:
            return
        maximos[campo] = cantidad
        for clave in POR_CAMPO[campo]:
            clase, titulo, meta, recompensas, _ = CATALOGO[clave]
            if clave not in encontrados and cantidad >= meta:
                encontrados[clave] = {'fecha': dia.isoformat(), 'clase': clase,
                    'titulo': titulo, 'recompensas': dict(recompensas),
                    'contexto': dict(contexto)}

    def registrar(campo: str, valor: str, dia: date, contexto: dict) -> None:
        """Cuenta identidades distintas, incluso si se escuchan repetidamente."""
        if valor not in vistos[campo]:
            vistos[campo].add(valor)
            alcanzar(campo, len(vistos[campo]), dia, contexto)

    def contar_dias(campo: str, tabla: dict, ident: str, dia: date,
                    contexto: dict) -> None:
        """Cuenta como máximo una escucha por identidad y día local."""
        ultimo, cantidad = tabla.get(ident, (None, 0))
        if ultimo != dia:
            tabla[ident] = (dia, cantidad + 1)
            alcanzar(campo, cantidad + 1, dia, contexto)

    def registrar_fecha(evento, dia: date) -> None:
        """Actualiza días, rachas y franjas en la zona elegida."""
        nonlocal dia_anterior, racha
        if dia != dia_anterior:
            racha = racha + 1 if dia_anterior and (dia - dia_anterior).days == 1 else 1
            artistas_dia.clear()
            dia_anterior = dia
            contexto = {'tipo': 'dia', 'fecha': dia.isoformat()}
            registrar('dias', dia.isoformat(), dia, contexto)
            registrar('meses', dia.strftime('%Y-%m'), dia, contexto)
            registrar('anios', str(dia.year), dia, contexto)
            alcanzar('racha', racha, dia, contexto)
            if dia.weekday() >= 5:
                registrar('fines_semana', dia.isoformat(), dia, contexto)
        hora = evento.instante.astimezone(zona).hour
        contexto = {'tipo': 'dia', 'fecha': dia.isoformat()}
        if hora < 5:
            registrar('noches', dia.isoformat(), dia, contexto)
        elif hora < 8:
            registrar('mananas', dia.isoformat(), dia, contexto)

    def registrar_sesion(evento, clave: str, dia: date) -> None:
        """Cuenta canciones diferentes dentro de una misma sesión."""
        nonlocal sesion_anterior
        if evento.sesion > 0:
            if evento.sesion != sesion_anterior:
                canciones_sesion.clear()
                sesion_anterior = evento.sesion
            canciones_sesion.add(clave)
            alcanzar('canciones_sesion', len(canciones_sesion), dia, {'tipo': 'sesion'})

    ordenados = sorted(eventos, key=lambda e: (e.instante.astimezone(timezone.utc), e.id))
    for evento in ordenados:
        if not evento.valido:
            continue
        dia = fecha_local(evento, zona)
        d = descripciones[evento.cancion]
        cancion = d['cancion']
        clave = cancion['id']
        contexto = {'tipo': 'cancion', 'id': clave, 'nombre': cancion['nombre']}
        registrar('reproducciones', str(evento.id), dia,
                  {'tipo': 'reproduccion', 'nombre': cancion['nombre']})
        nueva = clave not in vistos['canciones']
        registrar('canciones', clave, dia, contexto)
        if clave in ultimas and (dia - ultimas[clave]).days >= 180:
            registrar('retornos', clave, dia, contexto)
        ultimas[clave] = dia
        contar_dias('dias_por_cancion', dias_cancion, clave, dia, contexto)

        registrar_fecha(evento, dia)
        momento = evento.instante.astimezone(zona)
        if dia.month == 1 and dia.day == 1 and momento.hour == 0:
            alcanzar('momento_anio_nuevo', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if momento.hour == 11 and momento.minute == 11:
            alcanzar('momento_espejo', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if momento.hour == 22 and momento.minute == 22:
            alcanzar('momento_2222', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.month == 2 and dia.day == 29:
            alcanzar('momento_bisiesto', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if momento.hour == 12 and momento.minute == 34:
            alcanzar('momento_1234', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.day == dia.month:
            alcanzar('momento_fecha_espejo', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.weekday() == 4 and dia.day == 13:
            alcanzar('momento_viernes_trece', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.month == 12 and dia.day == 31 and momento.hour == 23 and momento.minute == 59:
            alcanzar('momento_ultimo_minuto', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if evento.sesion > 0:
            registrar('sesiones', str(evento.sesion), dia,
                      {'tipo': 'sesion', 'id': str(evento.sesion)})
        registrar_sesion(evento, clave, dia)
        milisegundos += _tiempo_escucha(evento, cancion)
        alcanzar('minutos', milisegundos // 60000, dia, {'tipo': 'tiempo'})
        for artista in d['artistas']:
            ident = artista['id']
            ficha = {'tipo': 'artista', 'id': ident, 'nombre': artista['nombre']}
            registrar('artistas', ident, dia, ficha)
            contar_dias('dias_por_artista', dias_artista, ident, dia, ficha)
            artistas_dia.add(ident)
            alcanzar('artistas_dia', len(artistas_dia), dia, {'tipo': 'dia',
                     'fecha': dia.isoformat()})
        if len({a['id'] for a in d['artistas']}) >= 2:
            registrar('colaboraciones', clave, dia, contexto)
        for genero in d['generos']:
            registrar('generos', genero, dia, {'tipo': 'genero', 'id': genero})
        for origen in d['paises']:
            registrar('origenes', origen, dia, {'tipo': 'origen_artista', 'id': origen})
        anio = d['anio_primera_publicacion']
        if anio and 0 < anio <= dia.year:
            decada = anio // 10 * 10
            registrar('decadas', str(decada), dia, {'tipo': 'decada', 'anio': decada})
        if d['album']:
            _registrar_album(d['album'], clave, dia, ediciones, pistas_album, registrar)
        if nueva and cancion.get('primera_publicacion') == dia.isoformat():
            registrar('estrenos', clave, dia, contexto)

    progreso = {clave: min(maximos[campo], CATALOGO[clave][2])
                for clave, campo in REGLAS.items()}
    if privados:
        nuevos, avance = evaluar_avanzados(ordenados, descripciones, zona, privados)
        encontrados.update(nuevos)
        progreso.update(avance)
    return {'encontrados': encontrados, 'progreso': progreso}


def conservar_logros(guardados: dict, encontrados: dict) -> dict:
    """Reevalúa extras y descarta IDs antiguos que ya no están en el catálogo."""
    resultado = {k: {**v, 'recompensas': {}} for k, v in guardados.items()
                 if k in CATALOGO}
    for clave, nuevo in encontrados.items():
        anterior = resultado.get(clave)
        if anterior is None:
            resultado[clave] = {**nuevo, 'recompensas': {}}
        elif nuevo['fecha'] < anterior['fecha']:
            resultado[clave] = {**anterior, 'fecha': nuevo['fecha'],
                                'contexto': nuevo['contexto'], 'recompensas': {}}
    return resultado


def mostrar_logros(logros: dict, progreso: dict, fecha: date,
                   privados: dict | None = None) -> dict:
    """Oculta los ultrasecretos pendientes y da pistas de los secretos."""
    visibles = []
    catalogo = catalogo_con_privados(privados)
    vigentes = {k: v for k, v in logros.items() if v['fecha'] <= fecha.isoformat()}
    for clave, (clase, titulo, meta, _, pista) in catalogo.items():
        logro = vigentes.get(clave)
        if not logro and privados and clave in privados and privados[clave].get('oculto', True):
            continue
        if clase == 'ultrasecreto' and not logro:
            continue
        fila = {'id': clave, 'clase': clase, 'titulo': titulo, 'desbloqueado': bool(logro)}
        if logro:
            fila.update(fecha=logro['fecha'], contexto=logro['contexto'],
                        recompensas=logro['recompensas'])
            explicacion = logro.get('explicacion') or EXPLICACIONES_ESPECIALES.get(clave)
            if explicacion:
                fila['explicacion'] = explicacion
        elif clase == 'normal':
            fila.update(progreso=progreso.get(clave, 0), meta=meta)
        else:
            fila['pista'] = pista
        visibles.append(fila)
    if any(clase == 'ultrasecreto' and clave not in vigentes
           for clave, (clase, *_resto) in catalogo.items()):
        visibles.append({'id': 'ocultos_pendientes', 'clase': 'secreto',
                         'titulo': 'Por descubrir', 'desbloqueado': False})
    for clave, logro in vigentes.items():
        if (clave not in catalogo and not clave.startswith('adicional_')
                and not clave.startswith('bisiestos_nivel_')):
            visibles.append({'id': clave, **logro, 'desbloqueado': True})
    total = sum(v[0] != 'ultrasecreto' for v in catalogo.values())
    obtenidos = sum(1 for k, v in vigentes.items() if k in catalogo
                    and v['clase'] in ('normal', 'secreto'))
    return {'coleccion': {'obtenidos': obtenidos, 'total': total}, 'logros': visibles}
