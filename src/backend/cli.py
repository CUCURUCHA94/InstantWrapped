"""Lanza comandos desde la consola para probar el funcionamiento manualmente"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import argparse
from datetime import date
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
#--| Mis imports
from src.backend.catalogo.almacen import (
    consultar_grabacion, instalar_paquete, obtener_estado,
)
from src.backend.catalogo.automatico import (
    ErrorCatalogoBD, diagnosticar, enriquecer_automatico, estado_trabajos,
    reintentar,
)
from src.backend.catalogo.portabilidad_bd import (
    exportar_catalogo, instalar_directorio,
)
from src.backend.catalogo.fuentes import FUENTES
from src.backend.catalogo.identidades import consultar_cancion, vincular
from src.backend.catalogo.paquetes import (
    crear_paquete, descargar_paquete, guardar_paquete,
)
from src.backend.catalogo.paquetes_entidades import crear_paquete as crear_entidades
from src.backend.catalogo.remoto import obtener_entidad
from src.backend.conexdb import ejecutar_archivo_sql
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.analisis.artistas import obtener_estadisticas_artistas
from src.backend.analisis.canciones import obtener_estadisticas_cancion
from src.backend.analisis.temporal import obtener_estadisticas_temporales
from src.backend.analisis.catalogos import listar_artistas, listar_canciones
from src.backend.analisis.calidad import obtener_diagnostico_calidad
from src.backend.analisis.personales import (
    BLOQUES, obtener_estadisticas_personales, ultimo_resultado,
)
from src.backend.analisis.identidad_estado import RANURAS, TIPOS
from src.backend.analisis.perfil_personal import OpcionesIdentidad, ejecutar_identidad
from src.backend.importar import BATCH_DEF, importar_json_entrante
from src.backend.logs import logger_personalizado
from src.backend.portabilidad import NIVELES, exportar_portatil
from src.backend.procesamiento import (
    estado_procesamiento, ejecutar_procesamiento, resumen_publicado, vigilar,
)
from src.backend.spotify.estado import obtener_diagnostico, reanudar_pausa
from src.backend.spotify.spotify_exportar import exportar_cache, importar_cache
from src.backend.spotify.spotify_guardado import aplicar_cache
from config.settings import settings

cli_logger = logger_personalizado('CLI', 'cli.log')


#----| Formateo de milisegundos legible en consola
def formatear_ms(ms: float | int) -> str:
    """Convierte milisegundos a formato legible 'Xd Yh Zm Ss'.

    Args:
        ms (float | int): Cantidad de milisegundos.
    Returns:
        str: Texto legible de duración.
    """
    signo = '-' if ms < 0 else ''
    total_seg: int = int(abs(ms) // 1000)
    dias: int = total_seg // 86400
    horas: int = (total_seg % 86400) // 3600
    minutos: int = (total_seg % 3600) // 60
    segundos: int = total_seg % 60
    return f'{signo}{dias}d {horas}h {minutos}m {segundos}s'


def _imprimir_actividad(datos: dict) -> None:
    """Muestra el tiempo medio por día activo y el mes destacado si existe."""
    actividad = datos.get('actividad', {})
    if 'media_diaria_ms' in actividad:
        print(f"Media por día activo    : "
              f"{formatear_ms(actividad['media_diaria_ms'])}")
        print(f"Días activos            : {actividad['dias_activos']}")
    mes = actividad.get('mes_mayor_tiempo')
    if mes:
        print(f"Mes con mayor tiempo    : {mes['periodo']} | "
              f"{formatear_ms(mes['tiempo_ms'])}")


#----| Impresión en terminal del diccionario de estadísticas generales
def imprimir_estadisticas_generales(limite_top: int = 5) -> None:
    """Obtiene e imprime en consola las estadísticas generales.

    Args:
        limite_top (int): Número de elementos a mostrar en cada top.
    """
    datos = obtener_estadisticas_generales(limite_top=limite_top)
    totales = datos['totales']
    tiempos = datos['tiempos_ms']
    tops = datos['tops']
    momentos = datos['momentos']
    patrones = datos['patrones']

    print('\n=== TOTALES GENERALES ===')
    print(f"Reproducciones totales : {totales['reproducciones']}")
    print(f"Canciones distintas     : {totales['canciones_distintas']}")
    print(f"Artistas distintos     : {totales['artistas_distintos']}")
    print(f"Álbumes distintos      : {totales['albumes_distintos']}")
    print(f"Porcentaje de repetición: {totales['porcentaje_bucle']}%")

    print('\n=== TIEMPO DE ESCUCHA ===')
    print(f"Tiempo total           : {formatear_ms(tiempos['total'])}")
    print(f"Duración promedio      : {formatear_ms(tiempos['promedio'])}")
    print(f"Duración máxima        : {formatear_ms(tiempos['maximo'])}")
    print(f"Duración mínima        : {formatear_ms(tiempos['minimo'])}")
    _imprimir_actividad(datos)

    print(f"\n=== TOP {limite_top} CANCIONES (TIEMPO) ===")
    for idx, (nombre, ms) in enumerate(tops['canciones_tiempo'], 1):
        print(f'  {idx}. {nombre} - {formatear_ms(ms)}')

    print(f"\n=== TOP {limite_top} CANCIONES (REPRODUCCIONES) ===")
    for idx, (nombre, rep) in enumerate(tops['canciones_reproducciones'], 1):
        print(f'  {idx}. {nombre} - {rep} rep')

    print(f"\n=== TOP {limite_top} ARTISTAS (TIEMPO) ===")
    for idx, (nombre, ms) in enumerate(tops['artistas_tiempo'], 1):
        print(f'  {idx}. {nombre} - {formatear_ms(ms)}')

    print('\n=== MOMENTOS PREFERIDOS ===')
    print(f"Hora más escuchada     : {momentos['hora_mas_escuchada']}h")
    print(f"Día de la semana top   : {momentos['dia_semana_mas_escuchado']}")
    print(f"Mes más activo         : {momentos['mes_mas_activo']}")
    print(
        f"Fin de semana / Semana : {momentos['finde']} / {momentos['entre_semana']}"
    )

    print('\n=== PATRONES DE REPRODUCCIÓN ===')
    for plataforma, count in patrones['plataformas']:
        print(f'  - {plataforma}: {count}')
    print(f"Shuffle activado       : {patrones['shuffle']}")
    print(f"Canciones saltadas     : {patrones['skipped']}")
    print(f"Modo incógnito         : {patrones['incognito']}\n")


#----| Impresión en terminal del diccionario de estadísticas por artista
def imprimir_estadisticas_artista(id_artista: int, limite_top: int = 5) -> None:
    """Obtiene e imprime en consola las estadísticas de un artista concreto.

    Args:
        id_artista (str): Identificador del artista.
        limite_top (int): Número de canciones en el ranking top.
    """
    datos = obtener_estadisticas_artistas(id_artista=id_artista, limite_top=limite_top)
    if not datos:
        print(f"\nNo se encontraron datos para el artista con ID: '{id_artista}'\n")
        return

    art = datos['artista']
    totales = datos['totales']
    tiempos = datos['tiempos_ms']
    tops = datos['tops']
    patrones = datos['patrones']
    cobertura = datos['cobertura_catalogo']

    print(f"\n=== ESTADÍSTICAS DEL ARTISTA: {art['nombre']} ({art['id']}) ===")
    print(f"Reproducciones totales  : {totales['reproducciones']}")
    print(f" % sobre repros globales: {totales['porcentaje_escucha_reproducciones']}%")
    print(f" % sobre tiempo global  : {totales['porcentaje_escucha_tiempo']}%")
    print(f"Canciones distintas     : {totales['canciones_distintas']} (Principales: {totales['canciones_principales']}, Colabs: {totales['colaboraciones']})")
    print(f"Ratio de repetición     : {totales['ratio_repeticion']}")

    print('\n=== TIEMPOS DE ESCUCHA ===')
    print(f"Tiempo total            : {formatear_ms(tiempos['total'])}")
    print(f"Duración promedio       : {formatear_ms(tiempos['promedio'])}")
    print(f"Duración máxima         : {formatear_ms(tiempos['maximo'])}")
    print(f"Duración mínima         : {formatear_ms(tiempos['minimo'])}")
    _imprimir_actividad(datos)

    print('\n=== DESTACADOS (TOPS) ===')
    top_c = tops['cancion_mas_escuchada']
    if top_c['nombre']:
        print(f"Canción top             : {top_c['nombre']} ({top_c['reproducciones']} rep | {formatear_ms(top_c['tiempo_ms'])} | Dominación: {top_c['dominacion_porcentaje']}%)")
    top_a = tops['album_mas_escuchado']
    if top_a['nombre']:
        print(f"Álbum top               : {top_a['nombre']} ({top_a['reproducciones']} rep | {formatear_ms(top_a['tiempo_ms'])})")

    print(f"\n=== TOP {limite_top} CANCIONES DEL ARTISTA ===")
    columnas = ('nombre', 'reproducciones', 'tiempo_ms', 'bucles', 'saltos')
    for idx, fila in enumerate(tops['ranking_canciones'], 1):
        datos = dict(zip(columnas, fila))
        print(f'  {idx}. {datos["nombre"]} - {datos["reproducciones"]} rep ({formatear_ms(datos["tiempo_ms"])} | {datos["bucles"]} bucles | {datos["saltos"]} saltos)')

    print('\n=== PATRONES DE ESCUCHA ===')
    print(f"Saltos totales          : {patrones['saltos_totales']} (Tasa de saltos: {patrones['tasa_saltos']}%)")
    print(f"Finalizaciones          : {patrones['finalizaciones_totales']} (Tasa de finalización: {patrones['tasa_finalizacion']}%)")
    print(f"Modo incógnito          : {patrones['incognito_totales']}")

    print('\n=== COBERTURA DEL CATÁLOGO ===')
    print(f"Cobertura total         : {cobertura['canciones_historial_escuchadas']}/{cobertura['canciones_historial_total']} canciones ({cobertura['porcentaje_cobertura_total']}%)")
    print(f"Cobertura artista pcpal : {cobertura['canciones_principal_escuchadas']}/{cobertura['canciones_principal_total']} canciones ({cobertura['porcentaje_cobertura_principal']}%\n)")


#----| Comandos CLI
def comando_init_db(_args: argparse.Namespace) -> None:
    """Inicializa esquemas y tablas base ejecutando scripts SQL en orden."""
    for nombre_sql in ('0_logs.sql', '2_analisis.sql', '1_raw.sql',
                       '4_spotify_cache.sql', '5_spotify_reanudacion.sql',
                       '6_catalogo_abierto.sql', '7_catalogo_trabajos.sql',
                       '8_procesamiento_local.sql', '9_identidad_grabacion.sql',
                       '10_creditos_artista.sql'):
        ejecutar_archivo_sql(settings.SQL_DIR / nombre_sql)


def comando_spotify_estado(_args: argparse.Namespace) -> None:
    """Muestra el diagnóstico local sin consultar la API de Spotify."""
    datos = obtener_diagnostico()
    print('\n=== PETICIONES SPOTIFY ===')
    for fila in datos['peticiones']:
        print(f"{fila['tipo']} | {fila['estado']} | "
              f"aplicada={fila['aplicada']} | {fila['cantidad']}")
    print('\n=== COBERTURA DE PISTAS DEL HISTORIAL ===')
    total = datos['cobertura']['total']
    for campo, cantidad in datos['cobertura'].items():
        if campo != 'total':
            porcentaje = 100 * cantidad / total if total else 0
            print(f'{campo} | {cantidad}/{total} ({porcentaje:.1f}%)')
    print('\n=== ERRORES ===')
    for error, cantidad in sorted(datos['errores'].items()):
        print(f'{error} | {cantidad}')
    pausa = datos['pausa']
    if pausa:
        hasta = pausa['reanudar_desde'] or 'revisión manual'
        print(f"\nPausa activa | {pausa['motivo']} | {hasta}")
    else:
        print('\nSin pausa activa')


def comando_spotify_reanudar_pausa(_args: argparse.Namespace) -> None:
    """Retira una pausa manual sin modificar las peticiones."""
    reanudar_pausa()
    print('Pausa manual retirada.')


def comando_spotify_cache(args: argparse.Namespace) -> None:
    """Exporta o importa la caché privada y aplica respuestas locales."""
    if args.accion == 'exportar':
        ruta = exportar_cache(args.destino)
        print(f'Exportación privada de Spotify creada: {ruta}')
        return
    importadas = importar_cache(args.archivo, permitir_legacy=args.permitir_legacy)
    aplicadas = aplicar_cache()
    print(json.dumps({'registros_importados': importadas,
                      'respuestas_aplicadas': aplicadas}, ensure_ascii=False))


def comando_importar(args: argparse.Namespace) -> None:
    """Importa archivos JSON de ENTR_DIR a raw.reproducciones y los mueve a PROC_DIR."""
    total = importar_json_entrante(
        mover_procesados=not args.sin_mover,
        tamano_lote=args.lote,
    )
    cli_logger.info('[IMPORTAR_OK] --> Total insertadas: %s', total)
    print(f'Reproducciones insertadas en raw.reproducciones: {total}')


def comando_transformar(_args: argparse.Namespace) -> None:
    """Ejecuta 3_transformacion.sql para poblar el esquema analisis."""
    ejecutar_archivo_sql(settings.SQL_DIR / '3_transformacion.sql')
    print('Transformación completada en el esquema analisis.')


def comando_pipeline(args: argparse.Namespace) -> None:
    """Ejecuta importación a raw y luego transformación a analisis."""
    comando_importar(args)
    comando_transformar(args)


def comando_general(args: argparse.Namespace) -> None:
    """Muestra estadísticas generales desde analisis."""
    imprimir_estadisticas_generales(limite_top=args.top)


def comando_artista(args: argparse.Namespace) -> None:
    """Muestra estadísticas por artista desde analisis."""
    imprimir_estadisticas_artista(id_artista=args.id, limite_top=args.top)


#----| Impresión en terminal del diccionario de estadísticas por canción
def imprimir_estadisticas_cancion(id_cancion: int) -> None:
    """Obtiene e imprime en consola las estadísticas de una canción concreta.

    Args:
        id_cancion: Identificador de la canción.
    """
    datos = obtener_estadisticas_cancion(id_cancion=id_cancion)
    if not datos:
        print(f"\nNo se encontraron datos para la canción con ID: '{id_cancion}'\n")
        return

    can = datos['cancion']
    art = datos['artistas']
    alb = datos['album']
    totales = datos['totales']
    tiempos = datos['tiempos_ms']
    mes = datos['mes_mas_escuchado']
    pat = datos['patrones']

    print(f"\n=== ESTADÍSTICAS DE LA CANCIÓN: {can['nombre']} ({can['id']}) ===")
    print(f"Artista principal      : {can['artista_principal']}")
    print(f"Total artistas         : {art['total_artistas']}")
    print(f"Pertenece a álbum      : {'Sí' if alb['pertenece_a_album'] else 'No'}")
    print(f"Reproducciones         : {totales['reproducciones']}")
    print(f"Días distintos         : {totales['dias_distintos']}")
    print(f"Media diaria (rep)     : {totales['media_diaria_reproducciones']}")
    print(f"Racha máxima (días)    : {totales['racha_maxima_dias']}")
    print(f"Veces en bucle         : {totales['veces_en_bucle']}")
    print(f"Tiempo total           : {formatear_ms(tiempos['total'])}")
    print(f"Duración promedio      : {formatear_ms(tiempos['promedio'])}")
    print(f"Duración máxima        : {formatear_ms(tiempos['maximo'])}")
    print(f"Duración mínima        : {formatear_ms(tiempos['minimo'])}")
    print(f"Media por día activo   : {formatear_ms(tiempos['media_diaria'])}")
    print(
        f"Mes más escuchado      : {mes['nombre_mes']} {mes['anio']} "
        f"({mes['reproducciones']} rep)"
    )
    print(
        f"Saltos / Finalizadas   : {pat['tasa_saltos']}% / "
        f"{pat['tasa_finalizacion']}%\n"
    )


def comando_cancion(args: argparse.Namespace) -> None:
    """Muestra estadísticas por canción desde analisis."""
    imprimir_estadisticas_cancion(id_cancion=args.id)


def _entero_positivo(valor: str) -> int:
    """Valida un identificador o límite positivo."""
    numero = int(valor)
    if numero <= 0:
        raise argparse.ArgumentTypeError('Debe ser mayor que cero')
    return numero


def _entero_no_negativo(valor: str) -> int:
    """Valida un desplazamiento."""
    numero = int(valor)
    if numero < 0:
        raise argparse.ArgumentTypeError('Debe ser cero o mayor')
    return numero


def comando_temporal(args: argparse.Namespace) -> None:
    """Muestra el análisis del intervalo seleccionado."""
    datos = obtener_estadisticas_temporales(
        desde=args.desde, hasta=args.hasta, granularidad=args.granularidad,
        id_artista=args.id_artista, id_cancion=args.id_cancion,
        limite_top=args.top)
    print(f"Reproducciones: {datos['totales']['reproducciones']}")
    print(f"Tiempo total: {formatear_ms(datos['tiempos_ms']['total'])}")
    tiempos = datos['tiempos_ms']
    print(f"Duración promedio: {formatear_ms(tiempos.get('promedio', 0))}")
    print(f"Duración máxima: {formatear_ms(tiempos.get('maximo', 0))}")
    print(f"Duración mínima: {formatear_ms(tiempos.get('minimo', 0))}")
    _imprimir_actividad(datos)
    for fila in datos['serie_temporal']:
        print(f"{fila['periodo']} | {fila['reproducciones']} | "
              f"{formatear_ms(fila['tiempo_ms'])}")
    artista = datos.get('artista')
    if artista:
        tops = artista['tops']
        cancion = tops['cancion_mas_escuchada']
        album = tops['album_mas_escuchado']
        print(f"\nCanción top: {cancion['nombre']} | "
              f"{formatear_ms(cancion['tiempo_ms'])}")
        print(f"Álbum top: {album['nombre']} | "
              f"{formatear_ms(album['tiempo_ms'])}")
        for nombre, rep, ms, bucles, saltos in tops['ranking_canciones']:
            print(f"{nombre} | {rep} rep | {formatear_ms(ms)} | "
                  f"{bucles} bucles | {saltos} saltos")


def comando_buscar(args: argparse.Namespace) -> None:
    """Busca artistas o canciones con paginación."""
    listar = listar_artistas if args.tipo == 'artistas' else listar_canciones
    datos = listar(args.texto, args.limite, args.desplazamiento)
    for fila in datos['items']:
        artista = fila.get('artista_principal')
        detalle = f' | {artista}' if artista else ''
        print(f"{fila['id']} | {fila['nombre']}{detalle}")
    print(f"Total: {datos['total']}")


def comando_calidad(_args: argparse.Namespace) -> None:
    """Muestra anomalías locales sin modificar los datos."""
    datos = obtener_diagnostico_calidad()
    for nombre, cantidad in datos['conteos'].items():
        print(f'{nombre} | {cantidad}')
    maximo = datos['maximo']
    if maximo:
        print(f"Máximo exacto: {maximo['tiempo_ms']} ms "
              f"({formatear_ms(maximo['tiempo_ms'])})")
        print(f"Grabación: {maximo['nombre']} | {maximo['uri']} | "
              f"{maximo['album']} | {maximo['uri_album_catalogo']}")
        print(f"Duración del catálogo: {maximo['duracion_catalogo_ms']} ms")
        print(f"Motivo: {maximo['motivo_fin']} | salto: {maximo['saltada']} | "
              f"Similares: {maximo['similares_mismo_motivo']}")
        print(f"Revisar: {maximo['revisar']}")
    else:
        print('Sin duraciones positivas.')


#----| Estadísticas personales en formato JSON
def comando_personales(args: argparse.Namespace) -> None:
    """Presenta un bloque personal con sus reglas y cobertura."""
    if args.ultimo:
        datos = ultimo_resultado(args.bloque, args.estado)
    else:
        datos = obtener_estadisticas_personales(
            args.bloque, desde=args.desde, hasta=args.hasta, zona=args.zona,
            zona_origen=args.zona_origen, limite=args.limite,
            ruta_ediciones=args.ediciones, estado=args.estado,
            recalcular=args.recalcular, ruta_generos=args.generos)
    print(json.dumps(datos, ensure_ascii=False, indent=2, default=str))


def _zona_horaria(valor: str) -> str:
    """Valida un nombre de zona IANA antes de consultar el historial."""
    try:
        ZoneInfo(valor)
    except ValueError as error:
        raise argparse.ArgumentTypeError('Zona horaria IANA inválida') from error
    except ZoneInfoNotFoundError as error:
        raise argparse.ArgumentTypeError(
            'Zona IANA no encontrada. Revisa el nombre o instala los datos con '
            'python -m pip install tzdata') from error
    return valor


def _fecha_iso(valor: str) -> date:
    """Valida fechas reales con formato AAAA-MM-DD."""
    try:
        fecha = date.fromisoformat(valor)
        if fecha.isoformat() != valor:
            raise ValueError
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            'Fecha inválida. Usa AAAA-MM-DD y un día existente.') from error
    return fecha


#----| Catálogo opcional y separado de los comandos históricos
def _crear_modulo(args: argparse.Namespace) -> dict:
    """Convierte una selección pública JSONL en un módulo redistribuible."""
    with args.origen.open(encoding='utf-8') as archivo:
        entidades = (json.loads(linea) for linea in archivo)
        contenido = crear_paquete(args.fuente, args.modulo, args.version,
                                    entidades)
    return guardar_paquete(args.destino, contenido)


def _crear_modulo_entidades(args: argparse.Namespace) -> dict:
    """Proyecta entidades públicas relacionadas a un módulo verificable."""
    with args.origen.open(encoding='utf-8') as archivo:
        entidades = (json.loads(linea) for linea in archivo)
        contenido = crear_entidades(args.fuente, args.tipo, args.modulo,
                                    args.version, entidades)
    return guardar_paquete(args.destino, contenido)


def _progreso_catalogo(mensaje: str) -> None:
    """Informa del avance sin mostrar datos de escucha."""
    print(mensaje, file=sys.stderr, flush=True)


def _consultar_ficha(args: argparse.Namespace) -> dict:
    """Consulta una grabación pública o una canción local."""
    if args.mbid:
        return consultar_grabacion(args.mbid, args.completa)
    if args.completa:
        return consultar_cancion(args.id_cancion, completa=True)
    return consultar_cancion(args.id_cancion)


def _exportar_catalogo_db(args: argparse.Namespace) -> dict:
    return exportar_catalogo(args.destino)


def _instalar_catalogo_db(args: argparse.Namespace) -> dict:
    return instalar_directorio(args.directorio)


def _configurar_catalogo(parser: argparse.ArgumentParser) -> None:
    """Registra las operaciones explícitas de catálogo de la CLI."""
    acciones = parser.add_subparsers(dest='accion', required=True)
    crear = acciones.add_parser('crear', help='Convierte entidades JSONL CC0.')
    crear.add_argument('fuente', choices=FUENTES)
    crear.add_argument('origen', type=Path)
    crear.add_argument('destino', type=Path)
    crear.add_argument('--modulo', required=True)
    crear.add_argument('--version', type=_entero_positivo, required=True)
    crear.set_defaults(operacion=_crear_modulo)

    entidades = acciones.add_parser('crear-entidades', help='Crea un módulo de entidades.')
    entidades.add_argument('fuente', choices=FUENTES)
    entidades.add_argument('tipo', choices=('artista', 'grabacion', 'obra', 'edicion'))
    entidades.add_argument('origen', type=Path)
    entidades.add_argument('destino', type=Path)
    entidades.add_argument('--modulo', required=True)
    entidades.add_argument('--version', type=_entero_positivo, required=True)
    entidades.set_defaults(operacion=_crear_modulo_entidades)

    descargar = acciones.add_parser('descargar', help='Descarga por HTTPS.')
    descargar.add_argument('url')
    descargar.add_argument('destino', type=Path)
    descargar.add_argument('--sha256', required=True)
    descargar.set_defaults(operacion=lambda a: descargar_paquete(
        a.url, a.sha256, a.destino))
    instalar = acciones.add_parser('instalar', help='Instala o actualiza.')
    instalar.add_argument('archivo', type=Path)
    instalar.set_defaults(operacion=lambda a: instalar_paquete(a.archivo))
    estado = acciones.add_parser('estado', help='Muestra el progreso local.')
    estado.set_defaults(operacion=lambda _: {
        **obtener_estado(), 'trabajos': estado_trabajos()})
    diagnostico = acciones.add_parser(
        'diagnostico', help='Resume errores, pausas y vínculos pendientes.')
    diagnostico.set_defaults(operacion=lambda _: diagnosticar())

    lote = acciones.add_parser('enriquecer', help='Enriquece desde catálogo y red.')
    lote.add_argument('--limite', type=_entero_positivo, default=100)
    lote.add_argument('--max-peticiones', type=_entero_positivo, default=None,
                      help='Limita los trabajos externos de esta ejecución.')
    lote.add_argument('--contacto', default=None,
                      help='URL pública HTTPS o variable CATALOGO_CONTACTO.')
    lote.add_argument('--solo-local', action='store_true',
                      help='Desactiva las consultas externas.')
    lote.add_argument('--supervisar', action='store_true',
                      help='Espera hasta 15 minutos para reanudar.')
    lote.add_argument('--id-artista', type=_entero_positivo,
                      help='Limita el trabajo a un artista local.')
    lote.set_defaults(operacion=lambda a: enriquecer_automatico(
        a.limite, a.max_peticiones, a.contacto or os.getenv('CATALOGO_CONTACTO'),
        a.solo_local, a.id_artista, a.supervisar, _progreso_catalogo))
    reintento = acciones.add_parser('reintentar', help='Reabre trabajos terminados.')
    reintento.add_argument('--estado', choices=('error', 'sin_datos', 'ambiguo', 'ok'),
                          default='error')
    reintento.add_argument('--tipo', choices=('buscar', 'grabacion', 'ediciones',
        'entidad_musicbrainz', 'wikidata', 'entidad_wikidata'))
    reintento.add_argument('--clave')
    reintento.set_defaults(operacion=lambda a: reintentar(a.estado, a.tipo, a.clave))
    ficha = acciones.add_parser('ficha', help='Consulta metadatos locales.')
    selector = ficha.add_mutually_exclusive_group(required=True)
    selector.add_argument('--mbid')
    selector.add_argument('--id-cancion', type=_entero_positivo)
    ficha.add_argument('--completa', action='store_true',
                       help='Incluye todos los campos disponibles y candidatos.')
    ficha.set_defaults(operacion=_consultar_ficha)
    manual = acciones.add_parser('vincular', help='Confirma un MBID local.')
    manual.add_argument('--id-cancion', type=_entero_positivo, required=True)
    manual.add_argument('--mbid', required=True)
    manual.set_defaults(operacion=lambda a: vincular(a.id_cancion, a.mbid))

    exportar = acciones.add_parser(
        'exportar', help='Exporta módulos CC0 activos a una carpeta nueva.')
    exportar.add_argument('--destino', type=Path, required=True)
    exportar.set_defaults(operacion=_exportar_catalogo_db)
    importar = acciones.add_parser(
        'instalar-carpeta', help='Instala una exportación completa validada.')
    importar.add_argument('directorio', type=Path)
    importar.set_defaults(operacion=_instalar_catalogo_db)

    remoto = acciones.add_parser(
        'obtener', help='Consulta por ID público en red solo si falta en local.')
    remoto.add_argument('fuente', choices=FUENTES)
    remoto.add_argument('identificador', help='MBID de grabación o QID de artista.')
    remoto.add_argument('--contacto', required=True, help='URL pública HTTPS.')
    remoto.add_argument('--supervisar', action='store_true',
                        help='Reanuda una vez si la espera no supera 15 min.')
    remoto.set_defaults(operacion=lambda a: obtener_entidad(
        a.fuente, a.identificador, a.contacto, a.supervisar))


def comando_catalogo(args: argparse.Namespace) -> int:
    """Presenta los metadatos, la procedencia y el estado de reanudación."""
    datos = args.operacion(args)
    print(json.dumps(datos, ensure_ascii=False, indent=2, default=str))
    if args.accion == 'obtener':
        return {'local': 0, 'pausa': 3, 'ocupado': 3,
                'interrumpido': 130}.get(datos.get('estado'), 1)
    return 0


def _configurar_identidad(parser: argparse.ArgumentParser) -> None:
    """Registra consultas y cambios locales de identidad musical."""
    acciones = parser.add_subparsers(dest='accion', required=True)
    for nombre in ('perfil', 'logros', 'capsula', 'calendario', 'compartir',
                   'personalizacion', 'actualizar', 'equipar', 'declarar'):
        accion = acciones.add_parser(nombre)
        accion.add_argument('--archivo', type=Path,
                            default=Path('data/identidad/propietario.json'))
        accion.add_argument('--zona', type=_zona_horaria, default=settings.ZONA_HORARIA)
        accion.add_argument('--zona-origen', type=_zona_horaria, default=settings.ZONA_ORIGEN)
        if nombre not in ('actualizar', 'equipar', 'declarar'):
            accion.add_argument('--fecha', type=_fecha_iso)
        if nombre in ('perfil', 'calendario', 'compartir'):
            accion.add_argument('--anio', type=_entero_positivo)
        if nombre in ('logros', 'actualizar'):
            accion.add_argument('--ediciones', type=Path)
        if nombre == 'compartir':
            accion.add_argument('--nivel', choices=('basico', 'social', 'completo'),
                                default='social')
            accion.add_argument('--incluir-declarados', action='store_true')
        if nombre == 'equipar':
            accion.add_argument('--ranura', choices=RANURAS, required=True)
            accion.add_argument('--opcion', required=True)
        if nombre == 'declarar':
            accion.add_argument('--tipo', choices=TIPOS, required=True)
            valores = accion.add_mutually_exclusive_group(required=True)
            valores.add_argument('--valor', action='append')
            valores.add_argument('--vaciar', action='store_true')


def comando_identidad(args: argparse.Namespace) -> None:
    """Presenta la identidad y las cartas como JSON local."""
    opciones = {k: getattr(args, k, None) for k in
                ('fecha', 'anio', 'ediciones', 'ranura', 'opcion', 'tipo')}
    opciones.update(nivel=getattr(args, 'nivel', 'social'),
                    incluir_declarados=getattr(args, 'incluir_declarados', False),
                    valores=[] if getattr(args, 'vaciar', False) else getattr(args, 'valor', None))
    datos = ejecutar_identidad(args.accion, args.archivo, args.zona, args.zona_origen,
                               OpcionesIdentidad(**opciones))
    print(json.dumps(datos, ensure_ascii=False, indent=2, default=str))


#----| Parser principal de argumentos
def _configurar_procesamiento(parser: argparse.ArgumentParser) -> None:
    """Registra el procesamiento local y sus controles manuales."""
    acciones = parser.add_subparsers(dest='accion', required=True)
    acciones.add_parser('preparar', help='Aplica las migraciones 8, 9 y 10.')
    acciones.add_parser('estado', help='Muestra publicación y archivos pendientes o fallidos.')
    resumen = acciones.add_parser('resumen', help='Lee los días de la última publicación.')
    resumen.add_argument('--desde', type=_fecha_iso)
    resumen.add_argument('--hasta', type=_fecha_iso)
    for accion in ('ejecutar', 'vigilar'):
        ejecutar = acciones.add_parser(accion, help='Procesa una vez o vigila la entrada.')
        ejecutar.add_argument('--entrada', type=Path, default=settings.ENTR_DIR)
        ejecutar.add_argument('--zona', type=_zona_horaria, default=settings.ZONA_HORARIA)
        ejecutar.add_argument('--zona-origen', type=_zona_horaria, default=settings.ZONA_ORIGEN)
        ejecutar.add_argument('--estabilidad', type=_entero_no_negativo, default=10,
                              help='Segundos mínimos desde la última modificación.')
        ejecutar.add_argument('--lote', type=_entero_positivo, default=BATCH_DEF)
        if accion == 'ejecutar':
            ejecutar.add_argument('--reconstruir', action='store_true',
                                  help='Regenera solo los datos derivados.')
            ejecutar.add_argument('--panel', action='store_true',
                                  help='Actualiza Mi Wrapped tras una publicación correcta.')
        else:
            ejecutar.add_argument('--intervalo', type=_entero_positivo, default=30)


def comando_procesar(args: argparse.Namespace) -> int:
    """Ejecuta acciones locales sin exponer operaciones administrativas por HTTP."""
    if args.accion == 'preparar':
        for nombre in ('8_procesamiento_local.sql', '9_identidad_grabacion.sql',
                       '10_creditos_artista.sql'):
            ejecutar_archivo_sql(settings.SQL_DIR / nombre)
        print('Migraciones locales 8-10 preparadas.')
        return 0
    if args.accion == 'estado':
        datos = estado_procesamiento()
    elif args.accion == 'resumen':
        datos = resumen_publicado(args.desde, args.hasta)
    else:
        opciones = {'zona': args.zona, 'zona_origen': args.zona_origen,
                    'estabilidad': args.estabilidad, 'lote': args.lote}
        if args.accion == 'vigilar':
            vigilar(args.entrada, args.intervalo, **opciones)
            return 0
        datos = ejecutar_procesamiento(args.entrada, reconstruir=args.reconstruir, **opciones)
        if getattr(args, 'panel', False):
            from src.backend.panel_web import inspeccionar_panel
            estado = inspeccionar_panel(obtener_estadisticas_generales(limite_top=1))
            if estado.get('estado') != 'listo' or estado.get('verificacion') != 'comprobada':
                try:
                    from src.backend.generar_panel import publicar
                    publicar()
                except Exception:  # pylint: disable=broad-exception-caught
                    print(json.dumps({
                        'estado': 'publicacion_ok_panel_pendiente',
                        'procesamiento': datos,
                        'panel': 'No se pudo actualizar; reintenta con «panel generar».',
                    }, ensure_ascii=False, default=str))
                    return 1
    print(json.dumps(datos, ensure_ascii=False, indent=2, default=str))
    return 0


def _configurar_panel(parser: argparse.ArgumentParser) -> None:
    """Registra el estado y la generación local de Mi Wrapped."""
    acciones = parser.add_subparsers(dest='accion', required=True)
    acciones.add_parser('estado', help='Comprueba la vigencia sin mostrar el informe.')
    acciones.add_parser('generar', help='Genera el informe desde la base ya procesada.')


def comando_panel(args: argparse.Namespace) -> int:
    """Consulta o prepara el informe privado desde el origen local activo."""
    if args.accion == 'generar':
        from src.backend.generar_panel import publicar
        publicar()
        return 0
    from src.backend.panel_web import inspeccionar_panel
    try:
        resumen = obtener_estadisticas_generales(limite_top=1)
    except Exception:  # pylint: disable=broad-exception-caught
        resumen = None
    print(json.dumps(inspeccionar_panel(resumen), ensure_ascii=False, indent=2, default=str))
    return 0


def _configurar_exportacion(parser: argparse.ArgumentParser) -> None:
    """Permite elegir explícitamente entre previsualizar y crear un archivo."""
    parser.add_argument('--nivel', choices=NIVELES, default='social')
    parser.add_argument('--desde', type=_fecha_iso)
    parser.add_argument('--hasta', type=_fecha_iso)
    parser.add_argument('--incluir-plataformas', action='store_true')
    parser.add_argument('--incluir-incognito', action='store_true')
    destino = parser.add_mutually_exclusive_group(required=True)
    destino.add_argument('--vista-previa', action='store_true')
    destino.add_argument('--salida', type=Path, help='Ruta nueva. Nunca sobrescribe archivos.')


def comando_exportar(args: argparse.Namespace) -> None:
    """Presenta la vista previa o confirma la creación del archivo portátil."""
    datos = exportar_portatil(args.nivel, args.desde, args.hasta,
                              args.incluir_plataformas, args.incluir_incognito,
                              args.salida, args.vista_previa)
    print(json.dumps(datos, ensure_ascii=False, indent=2, default=str))


#----| Parser principal de argumentos
def construir_parser() -> argparse.ArgumentParser:
    """Crea y configura el parser principal del CLI."""
    parser = argparse.ArgumentParser(description='CLI de InstantWrapped.')
    subparsers = parser.add_subparsers(dest='comando', required=True)

    subparsers.add_parser(
        'init-db', help='Inicializa los esquemas base, Spotify y catálogo.')
    _configurar_catalogo(subparsers.add_parser(
        'catalogo', help='Gestiona el catálogo abierto sin Spotify Premium.'))
    subparsers.add_parser(
        'spotify-estado', help='Muestra el diagnóstico local de Spotify.')
    subparsers.add_parser(
        'spotify-reanudar-pausa',
        help='Retira una pausa manual tras revisar el acceso o la cuota.')
    cache = subparsers.add_parser(
        'spotify-cache', help='Transporta enriquecimiento de Spotify sin el historial.')
    cache_acciones = cache.add_subparsers(dest='accion', required=True)
    cache_exportar = cache_acciones.add_parser('exportar')
    cache_exportar.add_argument('--destino', type=Path,
        help='Carpeta privada de salida; por defecto data/spotify.')
    cache_importar = cache_acciones.add_parser('importar')
    cache_importar.add_argument('archivo', type=Path)
    cache_importar.add_argument('--permitir-legacy', action='store_true',
        help='Acepta filas v1 ausentes, sin permitir reemplazar datos recientes.')

    p_imp = subparsers.add_parser(
        'importar', help='Importa JSON de ENTR_DIR a raw y mueve a PROC_DIR.')
    p_imp.add_argument('--lote',
                        type=_entero_positivo,
                        default=BATCH_DEF,
                        help='Tamaño de lote.')
    p_imp.add_argument('--sin-mover',
                        action='store_true',
                        help='No mueve archivos a PROC_DIR.')

    subparsers.add_parser('transformar',
                            help='Ejecuta 3_transformacion.sql hacia analisis.')

    p_pipe = subparsers.add_parser(
        'pipeline', help='Ejecuta importar y después transformar.')
    p_pipe.add_argument('--lote',
                        type=_entero_positivo,
                        default=BATCH_DEF,
                        help='Tamaño de lote.')
    p_pipe.add_argument('--sin-mover',
                        action='store_true',
                        help='No mueve archivos a PROC_DIR.')

    p_gen = subparsers.add_parser('general',
                                    help='Muestra estadísticas generales.')
    p_gen.add_argument('--top',
                        type=_entero_positivo,
                        default=5,
                        help='Límite de elementos en los tops.')

    p_art = subparsers.add_parser('artista',
                                    help='Muestra estadísticas por artista.')
    p_art.add_argument('--id',
                        type=_entero_positivo,
                        required=True,
                        help='ID del artista en el esquema analisis.')
    p_art.add_argument('--top',
                        type=_entero_positivo,
                        default=5,
                        help='Límite de elementos en los tops.')

    p_can = subparsers.add_parser('cancion',
                                    help='Muestra estadísticas por canción.')
    p_can.add_argument('--id',
                        type=_entero_positivo,
                        required=True,
                        help='ID de la canción en el esquema analisis.')

    p_tem = subparsers.add_parser('temporal', help='Analiza un intervalo.')
    p_tem.add_argument('--desde', type=_fecha_iso)
    p_tem.add_argument('--hasta', type=_fecha_iso)
    p_tem.add_argument('--granularidad', choices=('dia', 'mes'), default='mes')
    grupo = p_tem.add_mutually_exclusive_group()
    grupo.add_argument('--id-artista', type=_entero_positivo)
    grupo.add_argument('--id-cancion', type=_entero_positivo)
    p_tem.add_argument('--top', type=_entero_positivo, default=10)

    p_bus = subparsers.add_parser('buscar', help='Busca en el catálogo local.')
    p_bus.add_argument('tipo', choices=('artistas', 'canciones'))
    p_bus.add_argument('texto')
    p_bus.add_argument('--limite', type=_entero_positivo, default=50)
    p_bus.add_argument('--desplazamiento', type=_entero_no_negativo, default=0)
    subparsers.add_parser('calidad', help='Diagnostica datos locales.')
    personales = subparsers.add_parser(
        'personales', help='Calcula estadísticas personales de la versión 1.4.')
    personales.add_argument('bloque', choices=BLOQUES)
    personales.add_argument('--desde', type=_fecha_iso)
    personales.add_argument('--hasta', type=_fecha_iso)
    personales.add_argument('--zona', type=_zona_horaria, default=settings.ZONA_HORARIA)
    personales.add_argument('--zona-origen', type=_zona_horaria, default=settings.ZONA_ORIGEN,
                            help='Zona asumida para marcas sin desplazamiento.')
    personales.add_argument('--limite', type=_entero_positivo, default=20)
    personales.add_argument('--ediciones', type=Path,
                            help='Manifiesto CC0 de listas de pistas por edición.')
    personales.add_argument('--generos', type=Path,
                            help='Jerarquía de géneros CC0 de Wikidata.')
    personales.add_argument('--estado', type=Path,
                            help='Archivo privado de reanudación de este bloque.')
    modo = personales.add_mutually_exclusive_group()
    modo.add_argument('--ultimo', action='store_true',
                      help='Lee el último resultado coherente guardado.')
    modo.add_argument('--recalcular', action='store_true',
                      help='Ignora el punto de reanudación y recalcula todo.')
    _configurar_identidad(subparsers.add_parser(
        'identidad', help='Consulta perfiles, logros y recuerdos personales.'))
    _configurar_panel(subparsers.add_parser(
        'panel', help='Comprueba o genera Mi Wrapped sin importar historial.'))
    _configurar_procesamiento(subparsers.add_parser(
        'procesar', help='Importa y publica resultados locales de forma recuperable.'))
    _configurar_exportacion(subparsers.add_parser(
        'exportar', help='Previsualiza o crea un archivo portátil privado.'))
    return parser


#----| Main
def main(argv: list[str] | None = None) -> int:
    """Punto de entrada principal del CLI."""
    parser = construir_parser()
    args = parser.parse_args(argv)
    if args.comando == 'temporal':
        if args.desde and args.hasta and args.desde > args.hasta:
            parser.error('La fecha inicial debe preceder a la final.')
        if args.granularidad == 'dia' and not (args.desde and args.hasta):
            parser.error('La serie diaria requiere ambas fechas.')
        if args.desde and args.hasta:
            dias = (args.hasta - args.desde).days
            if dias > (365 if args.granularidad == 'dia' else 366 * 20):
                parser.error('El intervalo supera el límite de la granularidad.')
    if args.comando == 'personales':
        if args.desde and args.hasta and args.desde > args.hasta:
            parser.error('La fecha inicial debe preceder a la final.')
        if args.hasta and args.hasta.year < 3:
            parser.error('La fecha final debe ser del año 3 o posterior.')
        if args.ediciones and args.bloque != 'albumes':
            parser.error('--ediciones solo se admite con albumes.')
        if args.generos and args.bloque != 'diversidad':
            parser.error('--generos solo se admite con diversidad.')
        if (args.ultimo or args.recalcular) and not args.estado:
            parser.error('--ultimo y --recalcular requieren --estado.')
        if args.ultimo and (args.desde or args.hasta or args.ediciones or args.generos):
            parser.error('--ultimo usa el periodo y las listas guardados.')

    despacho = {
        'init-db': comando_init_db,
        'spotify-estado': comando_spotify_estado,
        'spotify-reanudar-pausa': comando_spotify_reanudar_pausa,
        'spotify-cache': comando_spotify_cache,
        'importar': comando_importar,
        'transformar': comando_transformar,
        'pipeline': comando_pipeline,
        'general': comando_general,
        'artista': comando_artista,
        'cancion': comando_cancion,
        'temporal': comando_temporal,
        'buscar': comando_buscar,
        'calidad': comando_calidad,
        'personales': comando_personales,
        'identidad': comando_identidad,
        'panel': comando_panel,
        'procesar': comando_procesar,
        'exportar': comando_exportar,
    }

    try:
        if args.comando == 'catalogo':
            return comando_catalogo(args)
        funcion = despacho[args.comando]
        resultado = funcion(args)
        return resultado if isinstance(resultado, int) else 0
    except KeyboardInterrupt:
        if args.comando == 'procesar':
            print('Procesamiento detenido. Los archivos originales se conservan.', file=sys.stderr)
            return 130
        if args.comando == 'catalogo' and args.accion == 'enriquecer':
            print('Enriquecimiento interrumpido. El progreso confirmado se conserva.',
                  file=sys.stderr)
            return 130
        raise
    except ErrorCatalogoBD as e:
        cli_logger.error('[CATALOGO_BD] --> etapa=%s tipo=%s codigo=%s',
                         e.etapa, e.tipo, e.codigo or 'sin_codigo')
        print(f'Error de PostgreSQL en el catálogo ({e}). '
              'El progreso confirmado se conserva.', file=sys.stderr)
        if e.codigo in ('42P01', '42703', '42804'):
            print('Revisa el esquema y las migraciones 6 y 7.',
                  file=sys.stderr)
        elif e.codigo == '42501':
            print('Revisa los permisos del usuario de PostgreSQL.',
                  file=sys.stderr)
        else:
            print('Revisa la disponibilidad de PostgreSQL y repite el comando.',
                  file=sys.stderr)
        return 1
    except Exception as e:  # pylint: disable=broad-exception-caught
        if args.comando in ('procesar', 'exportar'):
            cli_logger.error('[PROCESAMIENTO_ERROR] --> tipo=%s', type(e).__name__)
            if isinstance(e, ValueError):
                print(str(e), file=sys.stderr)
            else:
                print('No se pudo completar la operación. Revisa PostgreSQL, la migración 8 '
                      'y los permisos de archivos. Los originales se conservan.', file=sys.stderr)
            return 1
        if args.comando == 'identidad':
            cli_logger.error('[IDENTIDAD_ERROR] --> tipo=%s', type(e).__name__)
            if isinstance(e, FileNotFoundError):
                print('No se encontró el archivo indicado. --ediciones es opcional.',
                      file=sys.stderr)
                return 1
            if isinstance(e, ValueError):
                print(f'No se pudo completar la operación de identidad. {e}', file=sys.stderr)
                return 1
            print('No se pudo completar la operación de identidad. Revisa los '
                  'parámetros, PostgreSQL y el archivo privado.', file=sys.stderr)
            return 1
        if args.comando == 'personales':
            cli_logger.error('[PERSONALES_ERROR] --> tipo=%s', type(e).__name__)
            print('No se pudo abrir o calcular el bloque. Revisa la conexión, '
                  'las zonas, el manifiesto y el archivo de estado.', file=sys.stderr)
            return 1
        if args.comando == 'catalogo':
            cli_logger.error('[CATALOGO_ERROR] --> tipo=%s', type(e).__name__)
            print('Error de catálogo. Revisa los datos, el acceso y las '
                  'migraciones 6 y 7.', file=sys.stderr)
            return 1
        if args.comando.startswith('spotify-'):
            cli_logger.error('[CLI_SPOTIFY_ERROR] --> tipo=%s', type(e).__name__)
            print('Error en CLI de Spotify. Revisa la configuración local.',
                  file=sys.stderr)
            return 1
        cli_logger.error('[CLI_ERROR] --> %s', e, exc_info=True)
        print(f'Error en CLI: {e}', file=sys.stderr)
        return 1


## -- ## -- ## -- ## --| INICIAR|-- ## -- ## -- ## -- ##
if __name__ == '__main__':
    raise SystemExit(main())
