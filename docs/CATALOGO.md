# Catálogo abierto de InstantWrapped

El catálogo es opcional y se gestiona desde la CLI. La API sigue siendo de lectura. El enriquecimiento usa MusicBrainz y Wikidata sin token ni Spotify Premium.

## Preparación

Desde v1.2.0 se necesitan [la migración 6](../sql/6_catalogo_abierto.sql) y [la migración 7](../sql/7_catalogo_trabajos.sql), en ese orden. Si ya tienes la 6, aplica solo la 7. La 7 añade la cola, las evidencias de entidades y las relaciones de ediciones. Conserva las tablas y el progreso de Spotify.

Valida primero en una copia desechable de PostgreSQL con datos ficticios. El nombre de la base del ejemplo es ficticio.

```powershell
python -m pytest -q -p no:cacheprovider -m "not ejecucion_real"
psql -X -v ON_ERROR_STOP=1 -d instantwrapped_pruebas -f sql/6_catalogo_abierto.sql
psql -X -v ON_ERROR_STOP=1 -d instantwrapped_pruebas -f sql/7_catalogo_trabajos.sql
```

Las instalaciones nuevas incluyen ambos scripts en `python -m src.backend.cli init-db`. Evita ejecutar init-db sobre una instalación existente. Comprueba que la CLI apunta a la base prevista antes de utilizarla.

## Tablas y metadatos

El esquema `catalogo` guarda los datos abiertos por separado de las dimensiones
de `analisis`. Muchos campos están dentro de la columna JSONB `datos`. En
pgAdmin se pueden consultar con `->` para obtener JSON y `->>` para obtener texto.

| Tabla o vista | Contenido |
| --- | --- |
| `catalogo.paquete` | Fuente, módulo, versión, licencia, fecha y estado de cada paquete. |
| `catalogo.registro` | Metadatos de grabaciones MusicBrainz y de módulos antiguos de Wikidata, en `datos`. Se une a `paquete` por `id_paquete`. |
| `catalogo.entidad` | Datos de artistas, obras, ediciones y entidades de Wikidata, con fuente, tipo, versión y fecha. Filtra por `vigente` para ver la versión actual. |
| `catalogo.edicion_grabacion` | Ediciones encontradas al recorrer las páginas de una grabación pública. |
| `catalogo.v_metadato` y `catalogo.v_metadato_entidad` | Vistas con una fila por campo y su procedencia. La primera lee `registro` y la segunda lee `entidad`. |
| `catalogo.vinculo` | Correspondencia local entre una canción de `analisis` y una grabación pública. Conserva el estado, los candidatos y la confianza. Es información privada. |
| `catalogo.trabajo` y `catalogo.pausa` | Cola de enriquecimiento, reintentos y pausas por proveedor. No contienen el catálogo musical consultable. |

La duración de una grabación se guarda en `registro.datos.duracion_ms`.
En artistas de MusicBrainz, `entidad.datos` puede incluir `alias`, `pais` y
`vida`, con fechas `begin` y `end` si existen. En Wikidata puede incluir
`nacimiento`, `fallecimiento`, `fundacion` y `generos`. Los géneros son
identificadores de Wikidata. Los campos opcionales ausentes no se rellenan.

Estas consultas son de solo lectura y muestran los datos que haya guardados.

```sql
SELECT r.datos->>'titulo' AS cancion,
       r.datos->>'duracion_ms' AS duracion_ms,
       p.fuente, p.modulo, p.version, p.fecha
FROM catalogo.registro r
JOIN catalogo.paquete p USING (id_paquete)
WHERE p.activo AND p.fuente = 'musicbrainz'
LIMIT 50;

SELECT e.fuente, e.mbid,
       COALESCE(e.datos->>'nombre', e.datos->'etiqueta'->>'texto') AS artista,
       e.datos->'alias' AS nombres_alternativos,
       e.datos->>'pais' AS pais,
       e.datos->'vida' AS fechas_musicbrainz,
       e.datos->'nacimiento' AS nacimiento,
       e.datos->'generos' AS generos,
       e.fecha
FROM catalogo.entidad e
WHERE e.vigente AND e.tipo = 'artista'
LIMIT 50;
```

Para ver los datos asociados a una canción local, usa
`python -m src.backend.cli catalogo ficha --id-cancion 7 --completa`.
La ficha distingue vínculos probables o manuales de los metadatos de
candidatos. Puede estar vacía si aún no hay datos o un vínculo.

### Relación con las dimensiones

`analisis.dim_cancion`, `analisis.dim_artista` y `analisis.dim_album` siguen
siendo las dimensiones locales. El enriquecimiento abierto no las sobrescribe.
`catalogo.vinculo` enlaza canciones con grabaciones, y los créditos y las
ediciones del catálogo abierto contienen identificadores públicos de sus
entidades relacionadas. No hay un vínculo verificado directo entre cada
`id_artista` o `id_album` local y su identificador de MusicBrainz.

Para facilitar las consultas, se pueden añadir vistas de lectura que combinen
las dimensiones con el catálogo y conserven la fuente y el estado del vínculo.
Antes de ofrecer datos por artista o álbum local habría que resolver sus
identidades. Un artista puede compartir nombre con otro y un álbum puede
corresponder a varias ediciones. Conviene conservar las dimensiones y los datos
de origen para revisar esas correspondencias y sus cambios.

Para consultar ambos conjuntos desde SQL se pueden unir los vínculos vigentes
con los registros activos. Una canción puede tener más de un registro si hay
varios módulos activos que contienen la misma grabación.

```sql
SELECT v.id_cancion, v.estado, v.confianza,
       r.datos->>'titulo' AS titulo,
       r.datos->>'duracion_ms' AS duracion_ms,
       p.fuente, p.modulo, p.version, p.fecha
FROM catalogo.vinculo v
JOIN catalogo.registro r ON r.mbid = v.grabacion
JOIN catalogo.paquete p USING (id_paquete)
WHERE v.vigente AND p.activo AND p.fuente = 'musicbrainz'
LIMIT 50;
```

## Nombres de géneros

El diccionario `src/backend/catalogo/generos.json` usa etiquetas de Wikidata
(CC0) y equivalencias revisadas. La primera entrada es el nombre visible.
Las demás son alias. Los nombres de MusicBrainz se comparan ignorando
mayúsculas, guiones y espacios repetidos. Los alias ambiguos permanecen
separados. La unificación precede al reparto de escuchas, la diversidad y los logros.

Con `--supervisar` y acceso a la red, el enriquecimiento general consulta
hasta 45 identificadores de género nuevos al inicio y cada 250 trabajos.
Guarda las etiquetas en `data/nombres-generos.json`. El análisis local funciona
sin red. Regenera el panel para reflejar los cambios en las dos webs.

## Enriquecimiento automático

Configura una URL HTTPS pública de contacto de la aplicación. MusicBrainz exige identificar al cliente. Sustituye el ejemplo por la URL pública de tu proyecto. No se necesita una clave.

```powershell
$env:CATALOGO_CONTACTO = "https://github.com/TU_USUARIO/InstantWrapped"
python -m src.backend.cli catalogo enriquecer --supervisar
python -m src.backend.cli catalogo estado
python -m src.backend.cli catalogo diagnostico
python -m src.backend.cli catalogo ficha --id-cancion 7 --completa
```

El comando utiliza primero los módulos instalados. Puede trabajar con el historial
importado sin usar la API de Spotify. Si la pista tiene ISRC, consulta ese código
en MusicBrainz. Si falta o no hay resultados compatibles, busca título y artista
en otro turno. Puede omitir un crédito final como `(feat. Invitado)`, conservando
indicaciones de versión como `(Remix)`. Una coincidencia ambigua exige revisión.

Los artistas se buscan también por separado. Si ya hay un identificador de
artista de Spotify, se consulta en Wikidata mediante [P1902](https://www.wikidata.org/wiki/Property:P1902).
La alternativa por nombre exige una coincidencia exacta y única en una respuesta
completa de MusicBrainz. Sirve para completar atributos y se indica con el sufijo
`:nombre` en la procedencia. No reasigna la grabación ni los créditos.

Al actualizar la CLI, cierra los supervisores antiguos antes de iniciar la nueva
versión sobre la misma base. La cola usa claves adicionales en la etapa `buscar`.
El resumen separa `buscar_nombre`, `buscar_spotify`, `buscar_artist`,
`buscar_recording`, `buscar_release` y `buscar_wikigenero`. Las búsquedas sin
datos de las etapas `buscar` y `wikidata` se reabren al ejecutar el comando una
vez transcurridos 90 días. No se instala ningún proceso periódico.

Las reproducciones determinan la prioridad. Incluso una pista escuchada una
sola vez puede alcanzar el nivel 4. En la resolución local se atiende primero
a los artistas más escuchados y se desempata por días y tiempo. Las consultas
de entidades relacionadas suman las reproducciones de las pistas vinculadas.
Las referencias vigentes pueden generar trabajos de artistas, ediciones,
obras y Wikidata sin alcanzar un mínimo de reproducciones.

La cola conserva las consultas ya resueltas y respeta las pausas de los
proveedores. `catalogo diagnostico` muestra los trabajos aplazados cuando
faltan referencias vigentes. La prioridad no garantiza que el proveedor
tenga datos ni resuelve coincidencias ambiguas. Usa `--solo-local` para
recalcular los vínculos y preparar la cola sin consultar la red.

Las consultas pueden incluir el nombre del artista, el título, el ISRC y los identificadores públicos de artista, grabación y edición. No se envían reproducciones, fechas de escucha ni respuestas de Spotify. La biblioteca local de canciones debe existir previamente en `analisis`. Para consultar una grabación pública sin biblioteca, usa `catalogo ficha --mbid "$mbid" --completa` después de obtenerla o instalarla.

Sin contacto, el comando resuelve lo disponible localmente y prepara la cola. `--solo-local` impide la red aunque exista contacto. `--limite` controla el tamaño del lote local. `--max-peticiones 25` limita el número de trabajos externos de una ejecución. `--id-artista 4` restringe el alcance al artista local. El comando continúa hasta agotar el trabajo disponible o encontrar una espera larga. Con `--supervisar` espera hasta quince minutos por una pausa. Si el proveedor pide más tiempo, repite el comando después. El progreso confirmado se conserva al interrumpir con Ctrl+C.

El comando se ejecuta cuando lo invocas. Después de importar y transformar nuevas canciones, vuelve a ejecutarlo. No se inicia un servicio en segundo plano.

El diagnóstico agrupa trabajos por etapa, estado y error, e informa de las
pausas y los vínculos pendientes de revisión. Las descargas se confirman por
trabajo y los vínculos se revisan por lotes. Tras una interrupción, vuelve a
ejecutar el comando para continuar. Los fallos temporales de PostgreSQL
se reintentan hasta cinco intentos con conexiones nuevas. Un fallo de esquema
o permisos muestra su código cuando PostgreSQL lo proporciona.

### Cobertura de géneros

Se priorizan la grabación, la edición y finalmente los artistas. En cada nivel
se consulta Wikidata y, si faltan géneros, se usan los de la
[API de MusicBrainz](https://musicbrainz.org/doc/MusicBrainz_API) con voto neto
positivo. Estos últimos se guardan en la cola local con el prefijo `mb:` y no se
incluyen en los módulos CC0. Un género puede tener etiquetas distintas entre
fuentes. Las bases independientes conservan su propia cola.

Para corregir un artista puedes crear `data/artistas-locales.json` en la
instalación que calcula el informe. Este archivo privado está excluido de Git.
La clave es `local:` seguida del ID numérico de artista de esa base, o una URI
de artista de Spotify. Indica el país con dos letras mayúsculas y los géneros
con identificadores de Wikidata. Ambos campos son opcionales. Ejemplo ficticio.

```json
{"local:7": {"pais": "ES", "generos": ["Q37073"]}}
```

Las correcciones se aplican al artista local. Si la pista usa créditos de
MusicBrainz, la corrección requiere que el artista local esté identificado
con el mismo MBID. Una corrección de artista no sustituye un género específico
de la grabación o de la edición.

Ejecuta estas consultas en el servicio que genera el panel. Para el entorno
de desarrollo de TakeChi, iniciado con `npm run dev:local`, usa lo siguiente.

```sh
docker exec instantwrapped-api-1 python -m src.backend.cli catalogo estado
docker exec instantwrapped-api-1 python -m src.backend.cli catalogo diagnostico
```

`estado` muestra módulos, vínculos y trabajos. `diagnostico` distingue pausas,
errores y trabajos aplazados. Una cola vacía por sí sola no acredita que el
catálogo esté completo. Si faltan también los módulos y los vínculos, comprueba
primero la [base de datos elegida](../README.md#qué-instalación-elegir).
Tras actualizar los metadatos, vuelve a [generar el informe](API_PRIVADA.md#mi-wrapped).

## Identidades y revisión

Una coincidencia de título y artista puede quedar como candidata. Un álbum compatible e inequívoco permite el estado probable. Los homónimos y versiones se mantienen separados. Las puntuaciones representan reglas de coincidencia sin calibración estadística.

| Estado | Confianza | Evidencia |
| --- | ---: | --- |
| sin_datos / ambiguo | 0 | Sin coincidencia o varias identidades posibles |
| candidato | 0,5 | Título y crédito compatibles, sin edición coincidente |
| probable | 0,8 | Grabación y artista únicos con álbum compatible o ISRC verificado |
| manual | 1 | MBID elegido expresamente |

La ficha completa muestra los metadatos disponibles y su fuente, módulo, versión, licencia, fecha y confianza de transcripción. La sección de búsqueda conserva los MBID candidatos cuando no hay una decisión automática. La cobertura depende de los proveedores y de sus datos disponibles. Las relaciones de edición paginadas se muestran como observaciones separadas.

Para confirmar una grabación, instala el módulo que la contiene o solicítala por su MBID público y luego vincúlala.

```powershell
python -m src.backend.cli catalogo obtener musicbrainz "$mbid" --contacto "$env:CATALOGO_CONTACTO"
python -m src.backend.cli catalogo vincular --id-cancion 7 --mbid "$mbid"
python -m src.backend.cli catalogo enriquecer --id-artista 4 --supervisar
```

Para reabrir errores o búsquedas sin resultado, usa `catalogo reintentar` con `--estado error`, `sin_datos` o `ambiguo`. Puedes limitarlo con `--tipo` y `--clave`. Las pausas del proveedor permanecen vigentes. `--estado ok --tipo ediciones` vuelve a recorrer las páginas de ediciones.

## Módulos portátiles

Los módulos contienen únicamente proyecciones permitidas de datos públicos. La CLI verifica el manifiesto y SHA-256 antes de instalar. Los módulos de grabaciones de formato 1 y artistas Wikidata anteriores siguen funcionando.

```powershell
python -m src.backend.cli catalogo crear musicbrainz ejemplos/catalogo/grabaciones.jsonl demo-mb.json --modulo demo-mb --version 1
python -m src.backend.cli catalogo crear wikidata ejemplos/catalogo/artistas.jsonl demo-wd.json --modulo demo-wd --version 1
python -m src.backend.cli catalogo instalar demo-mb.json
python -m src.backend.cli catalogo instalar demo-wd.json
python -m src.backend.cli catalogo ficha --mbid 10000000-0000-4000-8000-000000000001
```

Los ejemplos son sintéticos y deben usarse en una base de pruebas. Para módulos de entidades relacionadas, el formato 2 admite artistas, obras y ediciones de MusicBrainz, y los cuatro tipos de Wikidata. Para una grabación MusicBrainz usa el formato 1. Cada línea de MusicBrainz es una entidad JSON pública original. Cada línea de Wikidata tiene las claves `mbid` y `entidad`, con el MBID explícito y la entidad JSON original.

```powershell
python -m src.backend.cli catalogo crear-entidades musicbrainz obra ejemplos/catalogo/obras_musicbrainz.jsonl demo-obras-mb.json --modulo demo --version 1
python -m src.backend.cli catalogo crear-entidades wikidata obra ejemplos/catalogo/obras_wikidata.jsonl demo-obras-wd.json --modulo demo --version 1
python -m src.backend.cli catalogo instalar demo-obras-mb.json
python -m src.backend.cli catalogo instalar demo-obras-wd.json
```

Para actualizar, conserva fuente y módulo e incrementa la versión. Una versión anterior o reutilizada con otro contenido se rechaza. Los datos de versiones anteriores se conservan. Los destinos de archivos deben ser nuevos. Un módulo admite hasta 16 MiB.

Para descargar un módulo de confianza, usa una URL HTTPS directa y la suma del archivo recibida por un canal independiente.

```powershell
python -m src.backend.cli catalogo descargar "$url" modulo-v2.json --sha256 "$huella"
python -m src.backend.cli catalogo instalar modulo-v2.json
```

La suma verifica integridad, pero no acredita autoría ni licencia. Esta entrega no aloja ni publica módulos. No compartas la base, los historiales, las respuestas privadas ni las fichas locales.

### Exportar e importar el enriquecimiento local

Para Docker, consulta los [comandos de traslado del catálogo y la caché de Spotify](PROCESAMIENTO.md#transportar-el-enriquecimiento).

Una carpeta exportada reúne los módulos CC0 activos, las relaciones públicas
entre grabaciones y ediciones, y las entidades públicas obtenidas por consultas
locales. No incluye `catalogo.vinculo`, la cola de trabajos ni las respuestas
privadas de Spotify: los vínculos se recalculan con las dimensiones de destino.
Cada manifiesto y paquete se valida antes de abrir la transacción; si algún
archivo no es válido, no se instala nada. Las repeticiones son idempotentes y
las entidades de consulta más recientes que ya existan se conservan.

```powershell
python -m src.backend.cli catalogo exportar --destino .\data\catalogo-portatil
python -m src.backend.cli catalogo instalar-carpeta .\data\catalogo-portatil
python -m src.backend.cli catalogo enriquecer --solo-local
```

El destino de exportación debe ser una carpeta nueva. Mantén la carpeta fuera
del repositorio: aunque el catálogo sea CC0, puede revelar qué entidades se
consultaron. `--solo-local` vuelve a vincular canciones contra los módulos
instalados sin contactar con proveedores externos.

## Fuentes y límites

- [Licencia de MusicBrainz](https://musicbrainz.org/doc/About/Data_License) y [núcleo de la base](https://musicbrainz.org/doc/MusicBrainz_Database). Los módulos portátiles excluyen etiquetas comunitarias, puntuaciones, anotaciones, portadas y otros datos fuera de la selección CC0. La [API](https://musicbrainz.org/doc/MusicBrainz_API) requiere identificación y [limita las solicitudes](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) a una por segundo para uso público gratuito no comercial. Las instalaciones que compartan IP deben coordinarse.
- [Wikidata](https://www.wikidata.org/wiki/Wikidata:Data_access) ofrece datos estructurados CC0. La correspondencia usa [P434](https://www.wikidata.org/wiki/Property:P434), [P4404](https://www.wikidata.org/wiki/Property:P4404), [P435](https://www.wikidata.org/wiki/Property:P435) y [P5813](https://www.wikidata.org/wiki/Property:P5813). Se respetan las [pausas de Wikimedia](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits) y Retry-After.
- Las peticiones se espacian al menos 1,1 segundos por fuente e instalación. Una colección grande puede tardar mucho, especialmente con numerosas ediciones. Los reintentos y las pausas quedan guardados.
- [AcoustID](https://acoustid.org/webservice) queda fuera. Requiere registro y huellas o identificadores adicionales. Su [licencia](https://acoustid.org/license) distingue la correspondencia y la base de datos.
- Las [condiciones de Spotify](https://developer.spotify.com/terms) y su [política](https://developer.spotify.com/policy) restringen almacenamiento y divulgación. Este catálogo no usa su API ni redistribuye sus respuestas privadas.
