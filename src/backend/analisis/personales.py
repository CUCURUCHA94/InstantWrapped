"""Coordina los bloques independientes de estadísticas personales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.analisis.albumes_personales import obtener_albumes
from src.backend.analisis.datos_personales import leer_ediciones, obtener_datos_personales
from src.backend.analisis.diversidad_personal import (
    leer_jerarquia_generos, obtener_diversidad,
)
from src.backend.analisis.estado_personal import (
    anotaciones_eventos, guardar_estado, huellas_eventos, leer_estado, prefijo_comun,
)
from src.backend.analisis.identidades_personales import (
    describir_canciones, incorporar_primeras_escuchas,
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
        resultado = obtener_records(eventos, seleccion, descripciones, tz, limite)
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
        guardar_estado(estado, {'formato': 'instantwrapped-personales-1',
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
