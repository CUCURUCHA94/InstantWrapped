"""Lanza comandos desde la consola para probar el funcionamiento manualmente"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import argparse
import sys
#--| Mis imports
from src.backend.conexdb import ejecutar_archivo_sql
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.analisis.artistas import obtener_estadisticas_artistas
from src.backend.analisis.canciones import obtener_estadisticas_cancion
from src.backend.importar import BATCH_DEF, importar_json_entrante
from src.backend.logs import logger_personalizado
from src.backend.spotify.estado import obtener_diagnostico, reanudar_pausa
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
    total_seg: int = int(ms // 1000)
    dias: int = total_seg // 86400
    horas: int = (total_seg % 86400) // 3600
    minutos: int = (total_seg % 3600) // 60
    segundos: int = total_seg % 60
    return f'{dias}d {horas}h {minutos}m {segundos}s'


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
    print(f"Porcentaje en bucle    : {totales['porcentaje_bucle']}%")

    print('\n=== TIEMPO DE ESCUCHA ===')
    print(f"Tiempo total           : {formatear_ms(tiempos['total'])}")
    print(
        f"Duración promedio      : {round(tiempos['promedio'] / 60000, 2)} min"
    )
    print(f"Duración máxima        : {formatear_ms(tiempos['maximo'])}")
    print(f"Duración mínima        : {formatear_ms(tiempos['minimo'])}")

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
    print(f"Duración promedio       : {round(tiempos['promedio'] / 60000, 2)} min")
    print(f"Duración máxima         : {formatear_ms(tiempos['maximo'])}")
    print(f"Duración mínima         : {formatear_ms(tiempos['minimo'])}")

    print('\n=== DESTACADOS (TOPS) ===')
    top_c = tops['cancion_mas_escuchada']
    if top_c['nombre']:
        print(f"Canción top             : {top_c['nombre']} ({top_c['reproducciones']} rep | Dominación: {top_c['dominacion_porcentaje']}%)")
    top_a = tops['album_mas_escuchado']
    if top_a['nombre']:
        print(f"Álbum top               : {top_a['nombre']} ({top_a['reproducciones']} rep)")

    print(f"\n=== TOP {limite_top} CANCIONES DEL ARTISTA ===")
    columnas = ('nombre', 'reproducciones', 'tiempo_ms', 'bucles', 'saltos')
    for idx, fila in enumerate(tops['ranking_canciones'], 1):
        datos = dict(zip(columnas, fila))
        print(f'  {idx}. {datos["nombre"]} - {datos["reproducciones"]} rep ({formatear_ms(datos["tiempo_ms"])})')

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
                       '4_spotify_cache.sql', '5_spotify_reanudacion.sql'):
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


#----| Parser principal de argumentos
def construir_parser() -> argparse.ArgumentParser:
    """Crea y configura el parser principal del CLI."""
    parser = argparse.ArgumentParser(description='CLI de InstantWrapped.')
    subparsers = parser.add_subparsers(dest='comando', required=True)

    subparsers.add_parser(
        'init-db', help='Inicializa los esquemas base y de Spotify.')
    subparsers.add_parser(
        'spotify-estado', help='Muestra el diagnóstico local de Spotify.')
    subparsers.add_parser(
        'spotify-reanudar-pausa',
        help='Retira una pausa manual tras revisar el acceso o la cuota.')

    p_imp = subparsers.add_parser(
        'importar', help='Importa JSON de ENTR_DIR a raw y mueve a PROC_DIR.')
    p_imp.add_argument('--lote',
                        type=int,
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
                        type=int,
                        default=BATCH_DEF,
                        help='Tamaño de lote.')
    p_pipe.add_argument('--sin-mover',
                        action='store_true',
                        help='No mueve archivos a PROC_DIR.')

    p_gen = subparsers.add_parser('general',
                                    help='Muestra estadísticas generales.')
    p_gen.add_argument('--top',
                        type=int,
                        default=5,
                        help='Límite de elementos en los tops.')

    p_art = subparsers.add_parser('artista',
                                    help='Muestra estadísticas por artista.')
    p_art.add_argument('--id',
                        type=str,
                        required=True,
                        help='ID del artista en el esquema analisis.')
    p_art.add_argument('--top',
                        type=int,
                        default=5,
                        help='Límite de elementos en los tops.')

    p_can = subparsers.add_parser('cancion',
                                    help='Muestra estadísticas por canción.')
    p_can.add_argument('--id',
                        type=int,
                        required=True,
                        help='ID de la canción en el esquema analisis.')

    return parser


#----| Main
def main(argv: list[str] | None = None) -> int:
    """Punto de entrada principal del CLI."""
    parser = construir_parser()
    args = parser.parse_args(argv)

    despacho = {
        'init-db': comando_init_db,
        'spotify-estado': comando_spotify_estado,
        'spotify-reanudar-pausa': comando_spotify_reanudar_pausa,
        'importar': comando_importar,
        'transformar': comando_transformar,
        'pipeline': comando_pipeline,
        'general': comando_general,
        'artista': comando_artista,
        'cancion': comando_cancion,
    }

    try:
        funcion = despacho[args.comando]
        funcion(args)
        return 0
    except Exception as e:  # pylint: disable=broad-exception-caught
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
