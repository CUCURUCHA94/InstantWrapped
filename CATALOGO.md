# Catálogo abierto de InstantWrapped · v1.3.0

El catálogo es opcional. Se gestiona desde la CLI. La API y las estadísticas de v1 conservan sus contratos. Los comandos anteriores siguen disponibles sin instalar el catálogo.

## Preparación

En una instalación v1.2.0 solo hace falta [6_catalogo_abierto.sql](sql/6_catalogo_abierto.sql). Ejecuta primero las pruebas sin servicios. Para validar la migración, usa una copia desechable de PostgreSQL con el esquema de v1.2.0 y datos ficticios. El script requiere permisos de creación y acceso a `analisis.dim_cancion`.

```powershell
python -m pytest -q -p no:cacheprovider -m "not ejecucion_real"
psql -X -v ON_ERROR_STOP=1 -d instantwrapped_pruebas -f sql/6_catalogo_abierto.sql
```

El nombre de la base del ejemplo es ficticio. Comprueba que la CLI apunta a la misma base de pruebas. Para instalaciones nuevas, `python -m src.backend.cli init-db` ya incluye el script 6. El script crea el esquema `catalogo`, sus tablas, índices y la vista de procedencia en una transacción. No hay que repetir la importación ni restaurar la caché de Spotify.

## Prueba sin red

Los archivos de [ejemplos/catalogo](ejemplos/catalogo) contienen una grabación y un artista inventados. Usa una instalación de prueba para evitar mezclar esos datos con módulos reales. Los ejemplos no necesitan historial, Premium ni claves de proveedor.

```powershell
python -m src.backend.cli catalogo crear musicbrainz ejemplos/catalogo/grabaciones.jsonl demo-mb.json --modulo demo-mb --version 1
python -m src.backend.cli catalogo crear wikidata ejemplos/catalogo/artistas.jsonl demo-wd.json --modulo demo-wd --version 1
python -m src.backend.cli catalogo instalar demo-mb.json
python -m src.backend.cli catalogo instalar demo-wd.json
python -m src.backend.cli catalogo estado
python -m src.backend.cli catalogo ficha --mbid 10000000-0000-4000-8000-000000000001
```

La ficha debe mostrar la grabación *Luz*, un crédito de *Eco*, la obra, la edición *Sol* y la etiqueta de Wikidata. Los identificadores son sintéticos. No los uses con el comando de red.

## Módulos y actualizaciones

`crear` recibe un archivo UTF-8 con una entidad pública original por línea. Para MusicBrainz usa una selección de grabaciones con `artist-credit` de los [volcados JSON](https://musicbrainz.org/doc/Development/JSON_Data_Dumps). Para Wikidata usa entidades de artista con una declaración P434 inequívoca y etiqueta en español o inglés de los [volcados de entidades](https://www.wikidata.org/wiki/Wikidata:Database_download). Extrae antes los registros de interés. La CLI no descomprime el volcado completo. Elige nombres de módulo públicos sin información del propietario.

Cada módulo JSON admite hasta 16 MiB. El manifiesto de formato 1 incluye fuente, licencia, fecha UTC de preparación, nombre de módulo, versión entera, cantidad y SHA-256 del contenido canónico sin la propia suma. El comando devuelve además `sha256_archivo` sobre el archivo completo. La fecha indica cuándo se preparó la evidencia. La fecha musical de una edición puede tener precisión de año, mes o día.

Para descargar un módulo de confianza, usa una URL HTTPS directa, sin redirecciones ni credenciales, y la suma del archivo recibida por un canal independiente. Sustituye las variables del ejemplo por los valores del distribuidor. Esta entrega no publica ni aloja archivos.

```powershell
python -m src.backend.cli catalogo descargar "$url" modulo-v2.json --sha256 "$huella"
python -m src.backend.cli catalogo instalar modulo-v2.json
```

La integridad no acredita la autoría ni la licencia. Verifica el origen antes de instalar o compartir un archivo. Los destinos deben ser nuevos. Para actualizar, conserva fuente y nombre de módulo, incrementa la versión y entrega el módulo completo. Reinstalar exactamente la misma versión es inocuo. Una versión anterior, una suma distinta para la misma versión o un paquete incompleto se rechazan. Ante un fallo de instalación PostgreSQL revierte la transacción y conserva la versión activa. Las anteriores quedan almacenadas. Para recuperar datos después de una actualización válida pero incorrecta, reconstruye el contenido de confianza con una versión superior. Para volver al código anterior basta con dejar de usar los comandos nuevos y conservar el esquema.

## Vincular las canciones locales

```powershell
python -m src.backend.cli catalogo enriquecer --limite 100
python -m src.backend.cli catalogo ficha --id-cancion 7
python -m src.backend.cli catalogo enriquecer --id-artista 4 --limite 100
python -m src.backend.cli catalogo vincular --id-cancion 7 --mbid "$mbid"
```

Sustituye los IDs por los de la instalación. Repite el lote hasta que `procesadas` sea cero. Los lotes confirmados se conservan. Se revisan títulos y MBID afectados por una nueva versión de MusicBrainz. Wikidata se consulta por el MBID de artista al abrir la ficha. La selección manual queda guardada aunque la grabación deje de estar disponible. Se puede corregir repitiendo `vincular` con otro MBID instalado.

El título y el artista principal de los archivos importados sirven para buscar candidatos locales. Las distintas versiones y los homónimos se mantienen separados. Confiar solo en el nombre único de la dimensión histórica, en una duración máxima de escucha o en un ISRC de la API privada podría producir asociaciones incorrectas. Las ediciones se distinguen por MBID y solo se propone una si su título coincide de forma inequívoca.

| Estado del vínculo | Confianza | Evidencia |
| --- | ---: | --- |
| sin_datos / ambiguo | 0 | Sin coincidencia o varias identidades posibles |
| candidato | 0,5 | Título y crédito compatibles, sin edición coincidente |
| probable | 0,8 | Grabación y artista únicos con álbum compatible |
| manual | 1 | MBID elegido expresamente por el propietario |

Son criterios de selección, sin calibración estadística. En cada metadato, `observado` con confianza 1 significa copia directa del campo de la fuente. Una colección vacía figura como `sin_datos` con confianza 0. Cada elemento de una colección comparte la procedencia del campo. Se muestran evidencias de varios módulos sin sobreescribir discrepancias. La cobertura se marca parcial incluso con todos los registros del módulo instalados.

La prioridad agrupa provisionalmente por nombre de artista principal para ordenar el trabajo. Ordena por nivel, reproducciones, días activos, tiempo no negativo e ID. Los umbrales regulan el detalle y no modifican las estadísticas.

| Reproducciones | Detalle acumulado |
| ---: | --- |
| 1–4 | Identidad, título y créditos |
| 5–24 | Duración e ISRC de MusicBrainz |
| 25–99 | Ediciones y fechas |
| 100–499 | Obras interpretadas |
| 500 o más | Identificadores y etiquetas de Wikidata |

`--id-artista` amplía al máximo nivel las pistas del artista en el puente local, por lotes. La ficha directa por MBID siempre permite inspeccionar todo el detalle disponible.

## Consultas externas opcionales

Solo `descargar` y `obtener` realizan peticiones HTTP. Para `obtener`, proporciona un MBID de grabación o un QID de artista y una URL HTTPS pública de contacto del responsable de la aplicación. La CLI comprueba primero los módulos instalados. Si falta la entidad, el proveedor recibe el identificador público, la versión y la URL de contacto. No recibe historial, nombres locales, recuentos ni respuestas de Spotify.

```powershell
python -m src.backend.cli catalogo obtener musicbrainz "$mbid" --contacto "$contacto" --supervisar
python -m src.backend.cli catalogo obtener wikidata "$qid" --contacto "$contacto"
```

El resultado validado queda disponible localmente como módulo de consulta. La pausa se guarda por proveedor. Ante 429 o 503 la CLI respeta `Retry-After` y usa 60 segundos si falta. `--supervisar` permite una reanudación si quedan como máximo 15 minutos. Si sigue en pausa, revisa `catalogo estado` y repite el comando al vencer. Los códigos de salida de `obtener` son 0 para éxito, 1 para error o ausencia, 3 para pausa o bloqueo y 130 para espera interrumpida.

## Fuentes y privacidad

- [MusicBrainz](https://musicbrainz.org/doc/About/Data_License) permite reutilizar su [núcleo CC0](https://musicbrainz.org/doc/MusicBrainz_Database). Se excluyen etiquetas, asociaciones de género, puntuaciones y anotaciones suplementarias con licencia CC BY-NC-SA 3.0. La [API](https://musicbrainz.org/doc/MusicBrainz_API) es gratuita para uso no comercial. Exige [identificación y como máximo una petición por segundo](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting). Las instalaciones que compartan IP deben coordinar ese límite.
- [Wikidata](https://www.wikidata.org/wiki/Wikidata:Data_access) ofrece datos estructurados CC0 sin coste. Se usa el [identificador P434](https://www.wikidata.org/wiki/Property:P434), sin inferir idiomas de las canciones. Los [límites de Wikimedia](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits) dependen de la identificación del cliente. La CLI espacia las solicitudes de cada fuente al menos 1,1 segundos por instalación.
- [AcoustID](https://acoustid.org/webservice) se evaluó y queda fuera. Requiere registro y huellas o identificadores adicionales. El servicio gratuito es no comercial y limita a tres solicitudes por segundo y usuario. Su [licencia](https://acoustid.org/license) distingue la correspondencia CC0 de la base CC BY-SA 3.0. También quedan fuera portadas y análisis acústico.
- Las [condiciones](https://developer.spotify.com/terms) y la [política de Spotify](https://developer.spotify.com/policy) restringen almacenamiento, visualización, transferencia y análisis. El catálogo no usa su API, sus respuestas ni sus exportaciones privadas. Sus [cuotas](https://developer.spotify.com/personal/documentation/web-api/concepts/rate-limits-personal) se gestionan por separado.

Solo comparte módulos hechos a partir de fuentes públicas verificadas. El generador selecciona campos permitidos, pero no puede acreditar el contenido de texto libre ni detectar si una selección de títulos revela gustos personales. Conserva en privado la base de datos, los archivos de escucha, las respuestas, los registros operativos y la salida de las fichas locales.
