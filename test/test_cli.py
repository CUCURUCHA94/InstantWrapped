"""Test de ejecucion del cli"""
# pylint: disable=duplicate-code
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import argparse
import sys
#--| Mis imports
from src.backend.importar import BATCH_DEF, importar_json_entrante
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.conexdb import ejecutar_archivo_sql
from src.backend.logs import logger_personalizado
from config.settings import settings

#Logger específico para el CLI sin interacción humana
cli_logger = logger_personalizado('CLI', 'cli.log')


#----| Comprobación previa de existencia del archivo SQL
def _resolver_sql(nombre_archivo: str) -> Path:
    """Resuelve y valida la existencia de un script SQL dentro de SQL_DIR.

    Args:
        nombre_archivo (str): Nombre del archivo .sql.

    Returns:
        Path: Ruta completa validada al archivo SQL.
    """
    ruta_sql = settings.SQL_DIR / nombre_archivo
    if not ruta_sql.exists():
        raise FileNotFoundError(f'No se encontró el script SQL: {ruta_sql}')
    return ruta_sql


#----| Formateo de milisegundos legible en consola
def formatear_ms(ms: float | int) -> str:
    """Convierte milisegundos a formato legible 'Xd Yh Zm Ss'.

    Args:
        ms (float | int): Cantidad de milisegundos.

    Returns:
        str: Cadena formateada en días, horas, minutos y segundos.
    """
    total_seg: int = int(ms // 1000)
    dias: int = total_seg // 86400
    horas: int = (total_seg % 86400) // 3600
    minutos: int = (total_seg % 3600) // 60
    segundos: int = total_seg % 60
    return f'{dias}d {horas}h {minutos}m {segundos}s'


#----| Impresión no interactiva de estadísticas generales
def imprimir_estadisticas_generales(limite_top: int = 5) -> None:
    """Consulta e imprime por consola las estadísticas generales.

    Args:
        limite_top (int): Número de elementos a mostrar en cada top.

    Returns:
        None: Escribe el resumen directamente en stdout.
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


#----| Comandos no interactivos
def comando_init_db(_args: argparse.Namespace) -> None:
    """Ejecuta en orden 0_logs.sql, 2_analisis.sql y 1_raw.sql."""
    for nombre_sql in ('0_logs.sql', '2_analisis.sql', '1_raw.sql'):
        ruta = _resolver_sql(nombre_sql)
        ejecutar_archivo_sql(ruta)
        cli_logger.info('[SQL_INIT_OK] --> %s', nombre_sql)


def comando_importar(args: argparse.Namespace) -> None:
    """Importa JSON de ENTR_DIR a raw.reproducciones y mueve a PROC_DIR."""
    total = importar_json_entrante(
        mover_procesados=not args.sin_mover,
        tamano_lote=args.lote,
    )
    cli_logger.info('[CLI_IMPORTAR_OK] --> Total insertadas: %s', total)
    print('Reproducciones insertadas en raw.reproducciones: %s', total)


def comando_transformar(_args: argparse.Namespace) -> None:
    """Ejecuta 3_transformacion.sql para poblar el esquema analisis."""
    ruta = _resolver_sql('3_transformacion.sql')
    ejecutar_archivo_sql(ruta)
    cli_logger.info('[SQL_TRANSFORM_OK] --> 3_transformacion.sql')
    print('Transformación completada en el esquema analisis.')


def comando_pipeline(args: argparse.Namespace) -> None:
    """Ejecuta de forma secuencial importar y transformar."""
    comando_importar(args)
    comando_transformar(args)


def comando_general(args: argparse.Namespace) -> None:
    """Imprime las estadísticas generales desde el esquema analisis."""
    imprimir_estadisticas_generales(limite_top=args.top)


#----| Parser de argumentos
def construir_parser() -> argparse.ArgumentParser:
    """Construye el parser CLI de InstantWrapped."""
    parser = argparse.ArgumentParser(
        description=
        'CLI no interactivo de InstantWrapped (init-db, importar, transformar, pipeline, general).'
    )
    subparsers = parser.add_subparsers(dest='comando', required=True)

    subparsers.add_parser(
        'init-db',
        help='Ejecuta 0_logs.sql, 2_analisis.sql y 1_raw.sql en orden.')

    p_imp = subparsers.add_parser(
        'importar', help='Importa JSON a raw y mueve a PROC_DIR.')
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
        'pipeline', help='Ejecuta importar seguido de transformar.')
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
                       help='Cantidad de elementos en los tops.')

    return parser


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada principal del CLI."""
    parser = construir_parser()
    args = parser.parse_args(argv)

    despacho = {
        'init-db': comando_init_db,
        'importar': comando_importar,
        'transformar': comando_transformar,
        'pipeline': comando_pipeline,
        'general': comando_general,
    }

    try:
        despacho[args.comando](args)
        return 0
    except Exception as e:
        cli_logger.error('[CLI_ERROR] --> %s', e)
        print('Error en CLI:  %s', e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
