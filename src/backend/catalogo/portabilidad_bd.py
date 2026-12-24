"""Exporta e importa módulos públicos activos del catálogo instalado."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID

from psycopg2.extras import Json, execute_values

from src.backend.catalogo.almacen import _instalar, _instalar_entidades
from src.backend.catalogo.paquetes import (
    MAX_BYTES, _codificar, verificar_paquete,
)
from src.backend.catalogo.paquetes_entidades import validar_registro
from src.backend.conexdb import gestionar_conexion

_FORMATO_RELACIONES = 'instantwrapped-relaciones-catalogo'
_CAMPOS_RELACIONES = {'formato', 'version', 'fecha', 'cantidad',
                      'relaciones', 'sha256'}
_FORMATO_CONSULTAS = 'instantwrapped-entidades-consulta'
_CAMPOS_CONSULTAS = {'formato', 'version', 'cantidad', 'registros', 'sha256'}


def _paquete(datos: dict) -> bytes:
    """Añade huella y comprueba el mismo contrato que usa la instalación."""
    contenido = {**datos, 'sha256': sha256(_codificar(datos)).hexdigest()}
    serializado = _codificar(contenido)
    if len(serializado) > MAX_BYTES:
        raise ValueError('El módulo supera el tamaño portátil permitido')
    verificar_paquete(serializado)
    return serializado


def _sin_duplicados(pares: list) -> dict:
    """Evita que claves repetidas cambien el sentido del manifiesto JSON."""
    datos = dict(pares)
    if len(datos) != len(pares):
        raise ValueError('Clave JSON repetida')
    return datos


def _fecha_utc(valor: str) -> datetime:
    """Interpreta una fecha con zona y devuelve su instante normalizado."""
    instante = datetime.fromisoformat(valor.replace('Z', '+00:00'))
    if instante.utcoffset() is None:
        raise ValueError('Se requiere una fecha con zona horaria')
    return instante.astimezone(timezone.utc)


def _entero(valor: object) -> bool:
    """Acepta enteros de JSON sin tratar `true` o `false` como números."""
    return isinstance(valor, int) and not isinstance(valor, bool)


def _guardar_nuevo(ruta: Path, contenido: bytes) -> None:
    """Escribe un archivo nuevo y retira cualquier salida incompleta."""
    archivo = ruta.open('xb')
    try:
        with archivo:
            archivo.write(contenido)
    except OSError:
        ruta.unlink(missing_ok=True)
        raise


def exportar_catalogo(destino: Path) -> dict:
    """Exporta módulos CC0 activos y relaciones públicas entre ediciones."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=False)
    exportados = []
    creados = []
    try:
        with gestionar_conexion() as conexion:
            conexion.set_session(isolation_level='REPEATABLE READ', readonly=True)
            with conexion.cursor() as cursor:
                cursor.execute("""
                    SELECT id_paquete, fuente, modulo, version, licencia,
                           fecha::text, cantidad
                    FROM catalogo.paquete WHERE activo
                    ORDER BY fuente, modulo
                """)
                paquetes = cursor.fetchall()
                for (id_paquete, fuente, modulo, version, licencia,
                     fecha, cantidad) in paquetes:
                    cursor.execute("""
                        SELECT tipo, mbid::text, identificador, datos
                        FROM catalogo.entidad
                        WHERE fuente = %s AND modulo = %s
                          AND version = %s AND vigente
                        ORDER BY tipo, identificador
                    """, (fuente, modulo, version))
                    entidades = cursor.fetchall()
                    if entidades:
                        if len(entidades) != cantidad:
                            raise ValueError('El módulo activo está incompleto')
                        tipos = {fila[0] for fila in entidades}
                        if len(tipos) != 1:
                            raise ValueError('El módulo mezcla tipos de entidad')
                        datos = {
                            'formato': 2, 'fuente': fuente, 'tipo': tipos.pop(),
                            'licencia': licencia, 'fecha': fecha, 'modulo': modulo,
                            'version': version, 'cantidad': cantidad,
                            'registros': [
                                {'mbid': mbid, 'identificador': identificador,
                                 'datos': registro}
                                for _, mbid, identificador, registro in entidades
                            ],
                        }
                    else:
                        cursor.execute("""
                            SELECT identificador, mbid::text, datos
                            FROM catalogo.registro WHERE id_paquete = %s
                            ORDER BY identificador
                        """, (id_paquete,))
                        registros = cursor.fetchall()
                        if len(registros) != cantidad:
                            raise ValueError('El módulo activo está incompleto')
                        datos = {
                            'formato': 1, 'fuente': fuente, 'licencia': licencia,
                            'fecha': fecha, 'modulo': modulo, 'version': version,
                            'cantidad': cantidad,
                            'registros': [
                                {**ficha, 'mbid': mbid}
                                for _, mbid, ficha in registros
                            ],
                        }
                    contenido = _paquete(datos)
                    nombre = f'{fuente}-{modulo}-v{version}.iw.json'
                    ruta = destino / nombre
                    _guardar_nuevo(ruta, contenido)
                    exportados.append(str(ruta))
                    creados.append(ruta)

                cursor.execute("""
                    SELECT grabacion::text, edicion::text, datos, fecha::text
                    FROM catalogo.edicion_grabacion WHERE vigente
                    ORDER BY grabacion, edicion
                """)
                relaciones = [
                    {'grabacion': grabacion, 'edicion': edicion,
                     'datos': datos, 'fecha': fecha}
                    for grabacion, edicion, datos, fecha in cursor.fetchall()
                ]
                cursor.execute("""
                    SELECT fuente, tipo, mbid::text, modulo, version,
                           identificador, datos, licencia, fecha::text
                    FROM catalogo.entidad
                    WHERE modulo = 'consulta' AND vigente
                    ORDER BY fuente, tipo, mbid, version
                """)
                consultas = [
                    {'fuente': fuente, 'tipo': tipo, 'mbid': mbid,
                     'modulo': modulo, 'version': version,
                     'identificador': identificador, 'datos': registro,
                     'licencia': licencia, 'fecha': fecha}
                    for (fuente, tipo, mbid, modulo, version, identificador,
                         registro, licencia, fecha) in cursor.fetchall()
                ]
        manifiesto = {
            'formato': _FORMATO_RELACIONES, 'version': 1,
            'fecha': datetime.now(timezone.utc).date().isoformat(),
            'cantidad': len(relaciones), 'relaciones': relaciones,
        }
        manifiesto['sha256'] = sha256(_codificar(manifiesto)).hexdigest()
        ruta_relaciones = destino / 'relaciones.json'
        serializado = _codificar(manifiesto)
        if len(serializado) > MAX_BYTES:
            raise ValueError('El manifiesto de relaciones supera el tamaño permitido')
        _guardar_nuevo(ruta_relaciones, serializado)
        creados.append(ruta_relaciones)
        documento_consultas = {
            'formato': _FORMATO_CONSULTAS, 'version': 1,
            'cantidad': len(consultas), 'registros': consultas,
        }
        documento_consultas['sha256'] = sha256(
            _codificar(documento_consultas)).hexdigest()
        ruta_consultas = destino / 'entidades-consulta.json'
        serializado = _codificar(documento_consultas)
        if len(serializado) > MAX_BYTES:
            raise ValueError('Las entidades consultadas superan el tamaño permitido')
        _guardar_nuevo(ruta_consultas, serializado)
        creados.append(ruta_consultas)
        return {'directorio': str(destino), 'paquetes': len(exportados),
                'entidades_consulta': len(consultas),
                'relaciones': len(relaciones), 'archivos': exportados +
                [str(ruta_relaciones), str(ruta_consultas)]}
    except Exception:
        # La carpeta solo se creó cuando aún no existía. No toca archivos ajenos.
        for ruta in creados:
            if ruta.is_file() and not ruta.is_symlink():
                ruta.unlink(missing_ok=True)
        destino.rmdir()
        raise


def _leer_relaciones(ruta: Path) -> list[dict]:
    """Verifica estructura, huella e identidades antes de escribir en PostgreSQL."""
    if not ruta.exists():
        return []
    if ruta.is_symlink() or not ruta.is_file() or ruta.stat().st_size > MAX_BYTES:
        raise ValueError('Archivo de relaciones no admitido o demasiado grande')
    datos = json.loads(ruta.read_text(encoding='utf-8'),
                       object_pairs_hook=_sin_duplicados)
    if (not isinstance(datos, dict) or set(datos) != _CAMPOS_RELACIONES
            or datos['formato'] != _FORMATO_RELACIONES
            or not _entero(datos['version']) or datos['version'] != 1
            or not _entero(datos['cantidad'])
            or not isinstance(datos['relaciones'], list)
            or datos['cantidad'] != len(datos['relaciones'])):
        raise ValueError('Manifiesto de relaciones inválido')
    huella = datos.pop('sha256')
    if huella != sha256(_codificar(datos)).hexdigest():
        raise ValueError('La huella de las relaciones no coincide')
    vistos = set()
    for relacion in datos['relaciones']:
        if (not isinstance(relacion, dict)
                or set(relacion) != {'grabacion', 'edicion', 'datos', 'fecha'}
                or not isinstance(relacion['datos'], dict)):
            raise ValueError('Relación de edición inválida')
        try:
            grabacion = str(UUID(relacion['grabacion']))
            edicion = str(UUID(relacion['edicion']))
        except (AttributeError, TypeError, ValueError):
            raise ValueError('Identidad de relación inválida') from None
        clave = grabacion, edicion
        if clave in vistos:
            raise ValueError('Relación de edición repetida')
        try:
            datetime.fromisoformat(relacion['fecha'])
        except (TypeError, ValueError):
            raise ValueError('Fecha de relación inválida') from None
        vistos.add(clave)
    return datos['relaciones']


def _leer_consultas(ruta: Path) -> list[dict]:
    """Valida entidades públicas consultadas fuera de paquetes compartidos."""
    if not ruta.exists():
        return []
    if ruta.is_symlink() or not ruta.is_file() or ruta.stat().st_size > MAX_BYTES:
        raise ValueError('Archivo de entidades no admitido o demasiado grande')
    datos = json.loads(ruta.read_text(encoding='utf-8'),
                       object_pairs_hook=_sin_duplicados)
    if (not isinstance(datos, dict) or set(datos) != _CAMPOS_CONSULTAS
            or datos['formato'] != _FORMATO_CONSULTAS
            or not _entero(datos['version']) or datos['version'] != 1
            or not _entero(datos['cantidad'])
            or not isinstance(datos['registros'], list)
            or datos['cantidad'] != len(datos['registros'])):
        raise ValueError('Manifiesto de entidades consultadas inválido')
    huella = datos.pop('sha256')
    if huella != sha256(_codificar(datos)).hexdigest():
        raise ValueError('La huella de las entidades no coincide')
    vistos = set()
    for registro in datos['registros']:
        campos = {'fuente', 'tipo', 'mbid', 'modulo', 'version',
                  'identificador', 'datos', 'licencia', 'fecha'}
        if (not isinstance(registro, dict) or set(registro) != campos
                or registro['modulo'] != 'consulta'
                or not _entero(registro['version']) or registro['version'] < 1
                or registro['licencia'] != 'CC0-1.0'
                or not isinstance(registro['fecha'], str)):
            raise ValueError('Entidad consultada inválida')
        try:
            _fecha_utc(registro['fecha'])
        except ValueError:
            raise ValueError('Fecha de entidad inválida') from None
        validar_registro(registro['fuente'], registro['tipo'], {
            'mbid': registro['mbid'], 'identificador': registro['identificador'],
            'datos': registro['datos'],
        })
        clave = (registro['fuente'], registro['tipo'], registro['mbid'],
                 registro['version'])
        if clave in vistos:
            raise ValueError('Entidad consultada repetida')
        vistos.add(clave)
    return datos['registros']


def _instalar_consultas(cursor, registros: list[dict]) -> tuple[int, int]:
    """Instala consultas válidas y conserva revisiones locales más recientes."""
    instaladas = conservadas = 0
    for registro in registros:
        cursor.execute("""
            SELECT version, datos, vigente, identificador, licencia, fecha::text
            FROM catalogo.entidad
            WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
              AND modulo = 'consulta' AND version = %s
        """, (registro['fuente'], registro['tipo'], registro['mbid'],
              registro['version']))
        exacta = cursor.fetchone()
        if exacta:
            if (exacta[1] != registro['datos']
                    or exacta[3] != registro['identificador']
                    or exacta[4] != registro['licencia']
                    or _fecha_utc(exacta[5]) != _fecha_utc(registro['fecha'])):
                raise ValueError('La misma versión de entidad contiene otros datos')
            if not exacta[2]:
                cursor.execute("""
                    SELECT version FROM catalogo.entidad
                    WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
                      AND modulo = 'consulta' AND vigente
                """, (registro['fuente'], registro['tipo'], registro['mbid']))
                actual = cursor.fetchone()
                if actual is None or actual[0] < registro['version']:
                    cursor.execute("""
                        UPDATE catalogo.entidad SET vigente = FALSE
                        WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
                          AND modulo = 'consulta' AND vigente
                    """, (registro['fuente'], registro['tipo'], registro['mbid']))
                    cursor.execute("""
                        UPDATE catalogo.entidad SET vigente = TRUE
                        WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
                          AND modulo = 'consulta' AND version = %s
                    """, (registro['fuente'], registro['tipo'], registro['mbid'],
                          registro['version']))
                    instaladas += 1
                    continue
            conservadas += 1
            continue
        cursor.execute("""
            SELECT version FROM catalogo.entidad
            WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
              AND modulo = 'consulta' AND vigente
        """, (registro['fuente'], registro['tipo'], registro['mbid']))
        actual = cursor.fetchone()
        vigente = actual is None or actual[0] < registro['version']
        if actual and actual[0] == registro['version']:
            raise ValueError('La misma versión de entidad contiene otros datos')
        if vigente:
            cursor.execute("""
                UPDATE catalogo.entidad SET vigente = FALSE
                WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
                  AND modulo = 'consulta' AND vigente
            """, (registro['fuente'], registro['tipo'], registro['mbid']))
        cursor.execute("""
            INSERT INTO catalogo.entidad
                (fuente, tipo, mbid, modulo, version, identificador, datos,
                 licencia, fecha, vigente)
            VALUES (%s, %s, %s::UUID, 'consulta', %s, %s, %s, %s, %s, %s)
        """, (registro['fuente'], registro['tipo'], registro['mbid'],
              registro['version'], registro['identificador'],
              Json(registro['datos']), registro['licencia'], registro['fecha'],
              vigente))
        instaladas += 1
    return instaladas, conservadas


def instalar_directorio(origen: Path) -> dict:
    """Valida el directorio completo e instala sus datos en una transacción."""
    origen = Path(origen)
    if origen.is_symlink() or not origen.is_dir():
        raise ValueError('Se requiere una carpeta local de exportación')
    archivos = sorted(origen.glob('*.iw.json'))
    paquetes = []
    identidades = set()
    for ruta in archivos:
        if ruta.is_symlink() or not ruta.is_file():
            raise ValueError('El directorio contiene un archivo no admitido')
        with ruta.open('rb') as archivo:
            datos = verificar_paquete(archivo.read(MAX_BYTES + 1))
        identidad = datos['fuente'], datos['modulo']
        if identidad in identidades:
            raise ValueError('Hay más de una versión del mismo módulo')
        identidades.add(identidad)
        paquetes.append(datos)
    relaciones = _leer_relaciones(origen / 'relaciones.json')
    consultas = _leer_consultas(origen / 'entidades-consulta.json')
    if not paquetes and not relaciones and not consultas:
        raise ValueError('La carpeta no contiene módulos ni relaciones válidas')

    resultados = []
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            for datos in paquetes:
                # Las tablas no guardan el orden del archivo original. Al
                # reserializar un módulo idéntico, la huella puede cambiar;
                # compara el contenido antes de tratarlo como reutilización.
                cursor.execute("""
                    SELECT version, sha256 FROM catalogo.paquete
                    WHERE fuente = %s AND modulo = %s AND activo
                """, (datos['fuente'], datos['modulo']))
                anterior = cursor.fetchone()
                if (anterior and anterior[0] == datos['version']
                        and anterior[1].strip() != datos['sha256']):
                    if datos['formato'] == 2:
                        cursor.execute("""
                            SELECT tipo, mbid::text, identificador, datos
                            FROM catalogo.entidad
                            WHERE fuente = %s AND modulo = %s
                              AND version = %s AND vigente
                            ORDER BY tipo, identificador
                        """, (datos['fuente'], datos['modulo'], datos['version']))
                        instalados = [
                            {'tipo': tipo, 'mbid': mbid, 'identificador': identificador,
                             'datos': registro}
                            for tipo, mbid, identificador, registro in cursor.fetchall()
                        ]
                        recibidos = [
                            {'tipo': datos['tipo'], **registro}
                            for registro in datos['registros']
                        ]
                    else:
                        cursor.execute("""
                            SELECT r.identificador, r.mbid::text, r.datos
                            FROM catalogo.registro r
                            JOIN catalogo.paquete p USING (id_paquete)
                            WHERE p.fuente = %s AND p.modulo = %s
                              AND p.version = %s AND p.activo
                            ORDER BY r.identificador
                        """, (datos['fuente'], datos['modulo'], datos['version']))
                        instalados = [
                            {'identificador': identificador, 'mbid': mbid,
                             'datos': registro}
                            for identificador, mbid, registro in cursor.fetchall()
                        ]
                        recibidos = [
                            {'identificador': registro.get('qid', registro['mbid']),
                             'mbid': registro['mbid'], 'datos': registro}
                            for registro in datos['registros']
                        ]
                    if sorted(instalados, key=lambda r: (r.get('tipo', ''),
                                                         r['identificador'])) == sorted(
                            recibidos, key=lambda r: (r.get('tipo', ''),
                                                      r['identificador'])):
                        resultados.append({
                            'fuente': datos['fuente'], 'modulo': datos['modulo'],
                            'version': datos['version'], 'estado': 'vigente'})
                        continue
                if datos['formato'] == 2:
                    resultados.append(_instalar_entidades(cursor, datos))
                else:
                    resultados.append(_instalar(cursor, datos))
            if relaciones:
                execute_values(cursor, """
                    INSERT INTO catalogo.edicion_grabacion
                        (grabacion, edicion, datos, fecha, vigente)
                    VALUES %s
                    ON CONFLICT (grabacion, edicion) DO UPDATE SET
                        datos = EXCLUDED.datos,
                        fecha = EXCLUDED.fecha,
                        vigente = TRUE
                """, [
                    (r['grabacion'], r['edicion'], Json(r['datos']), r['fecha'], True)
                    for r in relaciones
                ], page_size=500)
            instaladas, conservadas = _instalar_consultas(cursor, consultas)
    return {'paquetes': resultados, 'relaciones_instaladas': len(relaciones),
            'entidades_consulta_instaladas': instaladas,
            'entidades_consulta_conservadas': conservadas}
