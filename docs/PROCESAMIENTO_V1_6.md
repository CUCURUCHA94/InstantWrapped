# Procesamiento y exportación local de la versión 1.6

La CLI importa historiales JSON de Spotify, conserva los originales y publica una
versión coherente de los resultados locales. El procesador no contacta con
Spotify, MusicBrainz ni Wikidata. El enriquecimiento del catálogo sigue siendo
una operación opcional y separada.

## Preparación

Instala las dependencias y configura PostgreSQL en el entorno privado. En una
instalación existente, haz una copia de seguridad antes de aplicar la migración
aditiva. Una instalación nueva puede usar `init-db`, que incluye la migración.

```powershell
python -m pip install -r requirements.txt
python -m src.backend.cli procesar preparar
python -m src.backend.cli procesar ejecutar --entrada .\data\entrante --zona Europe/Madrid --zona-origen UTC
python -m src.backend.cli procesar estado
python -m src.backend.cli procesar resumen --desde 2026-01-01 --hasta 2026-01-31
```

`--zona` determina los días publicados. `--zona-origen` se aplica a fechas
sin desplazamiento horario. Los valores predeterminados son `Europe/Madrid`
y `UTC`. Cámbialos con `IW_ZONA` e `IW_ZONA_ORIGEN` en el entorno.
Las opciones de la CLI tienen prioridad sobre esos valores.
Un cambio posterior requiere `procesar ejecutar --reconstruir` con las zonas
deseadas. La reconstrucción regenera los derivados locales y conserva los
historiales y las tablas de origen.

## Procesamiento

```powershell
python -m src.backend.cli procesar vigilar --entrada .\data\entrante --intervalo 30 --estabilidad 10
python -m src.backend.cli procesar ejecutar --entrada .\data\entrante --lote 5000
```

La vigilancia es opcional y se detiene con Ctrl+C. Solo considera archivos
`*.json` regulares del directorio indicado, sin recorrer subdirectorios ni
seguir enlaces simbólicos. Espera al menos el tiempo de estabilidad, comprueba
el tamaño y la fecha de modificación antes y después de leer y admite hasta
256 MiB por archivo. Un JSON incompleto o inválido queda sin publicar. Una
nueva versión del archivo se identifica por su SHA-256. Los archivos nunca se
mueven ni se borran.

Un bloqueo de PostgreSQL permite un solo procesador de esta versión a la vez.
La importación confirma lotes idempotentes. Si el proceso se interrumpe, se
puede repetir la orden. La transformación, los días afectados y el registro de
publicación se confirman juntos. Los lectores conservan la última publicación
durante los reintentos. Los cambios tardíos también recalculan el día del
evento siguiente cuando pueden alterar el inicio de una sesión. El detector
compara la historia para localizar cambios y solo vuelve a agregar los días
afectados. Si no hay filas nuevas ni correcciones pendientes, la pasada evita
reconstruir la historia temporal. No ejecutes simultáneamente el importador o
transformador anterior
contra la misma base, ya que no participa en este bloqueo.

La identidad de una escucha usa fecha original, URI, duración y plataforma.
Cuando coincide, se incorporan los campos no nulos corregidos. La marca de
incógnito es conservadora y no se rebaja al reimportar datos antiguos. Si una
corrección cambia la identidad, se trata como una escucha distinta. No se
pueden inferir automáticamente borrados o sustituciones a partir de esos campos.
Las correcciones pendientes impiden exportar hasta que se publiquen.

Los días muestran reproducciones musicales con duración positiva y excluyen
las escuchas breves de plataforma `unknown`. Una sesión comienza tras más
de cinco minutos de pausa, descontando la duración de la escucha actual. Los
empates de instante se ordenan por la huella del evento.

## Archivos portátiles

```powershell
python -m src.backend.cli exportar --vista-previa
python -m src.backend.cli exportar --nivel basico --salida .\resumen.json
python -m src.backend.cli exportar --nivel social --desde 2026-01-01 --hasta 2026-01-31 --salida .\enero.json
python -m src.backend.cli exportar --nivel completo --vista-previa
python -m src.backend.cli exportar --nivel completo --incluir-plataformas --salida .\detalle.json
```

El formato `instantwrapped-portatil`, versión 1, ofrece tres niveles.

| Nivel | Contenido |
| --- | --- |
| `basico` | Resumen y 20 canciones y artistas principales |
| `social` | Lo anterior y agregados diarios. Es el nivel predeterminado |
| `completo` | Lo anterior y eventos individuales con fecha y hora |

Las fechas son inclusivas. `--incluir-plataformas` añade categorías de
plataforma, sin cadenas de dispositivo. `--incluir-incognito` incluye
explícitamente esas escuchas. Por defecto se excluyen las marcadas como
incógnito. La vista previa muestra el contenido agregado y hasta tres eventos
del nivel completo. La salida requiere una ruta nueva y nunca sobrescribe un
archivo existente.

Solo se proyectan campos permitidos. Los nombres proceden del historial local y
se descartan valores con patrones evidentes de contacto, credenciales o
infraestructura. No se exportan identificadores internos, URI de Spotify,
direcciones IP, país, credenciales ni datos del catálogo enriquecido. Los
archivos no se cifran y pueden revelar hábitos personales. Revisa la vista
previa, los derechos aplicables y el destinatario antes de compartirlos. El
nivel completo contiene horarios precisos y requiere especial cuidado.

La API no ofrece operaciones administrativas ni publica estos archivos. La
lectura de archivos en la web y la demostración pública pertenecen a la versión
1.7.

## Identidad de grabación y colaboraciones en la API

Las estadísticas agrupan publicaciones solo con un ISRC válido compartido,
título normalizado y conjunto de artistas acreditados idéntico. Las duraciones
deben diferir como máximo 2.000 ms o el 1,5 % de la media, lo que sea mayor.
Sin ISRC válido, título vacío, créditos compatibles o duración positiva, cada
registro permanece independiente. El grupo no cambia `reproduccion.id_cancion`
ni las relaciones de álbum; las publicaciones conservan sus IDs y procedencia.
Los rankings de canciones y los recuentos de canciones únicas usan el grupo.
El detalle de canción informa cuántas publicaciones lo forman.

La tabla de créditos guarda el orden de Spotify y su procedencia. El historial
solo aporta el artista principal de su campo `master_metadata_album_artist_name`.
La respuesta aplicada de Spotify completa artistas secundarios y colaboradores.
El API marca principal el crédito de orden cero y contabiliza colaboradores en
la ficha de cada artista. Una reproducción sigue siendo un único evento en los
totales globales.

## Transportar enriquecimiento entre entornos

Exporta en el entorno local al que apunta el `.env` y guarda ambas salidas fuera
del repositorio. La exportación de Spotify incluye respuestas cacheadas y es
privada; la del catálogo incluye módulos CC0, entidades públicas consultadas y
relaciones de ediciones.

```powershell
python -m src.backend.cli spotify-cache exportar
python -m src.backend.cli catalogo exportar --destino .\data\catalogo-portatil
```

El primer comando imprime la ruta exacta bajo `data\spotify\cache_*.jsonl`.
El segundo requiere que `data\catalogo-portatil` aún no exista. Si PostgreSQL
no responde, no se crea una exportación completa; revisa la conexión antes de
transportar archivos.

En el entorno de destino, copia el JSONL privado a una ruta local ignorada por
Git y copia la carpeta del catálogo. Ejecuta los comandos en este orden:

```powershell
python -m src.backend.cli procesar preparar
python -m src.backend.cli catalogo instalar-carpeta .\data\catalogo-portatil
python -m src.backend.cli spotify-cache importar .\data\spotify\cache_YYYYMMDD_HHMMSS_ID.jsonl
python -m src.backend.cli catalogo enriquecer --solo-local
```

Sustituye el nombre de ejemplo por la ruta que imprimió `spotify-cache exportar`.
La importación valida el JSONL y los paquetes antes de aplicarlos, conserva la
caché existente y no llama a Spotify. El enriquecimiento local recalcula
vínculos usando los datos públicos instalados y no consulta la red. No copies
los historiales originales, el `.env`, credenciales ni datos de usuario al
repositorio.

Las migraciones 9 y 10 añaden la identidad conservadora de grabaciones y el
orden/procedencia de créditos. `procesar preparar` las aplica a una instalación
existente; `init-db` las incluye en una base nueva. Concede al usuario de API
lectura sobre `analisis.v_cancion_identidad` como se indica en
[`API_PRIVADA.md`](API_PRIVADA.md). El API expone el resumen general, series y
rankings temporales, fichas de artista con créditos y colaboraciones, y fichas
de canción con publicaciones equivalentes. Los bloques personales de v1.4
siguen siendo CLI: recalculan la secuencia completa y algunos aceptan archivos
privados, así que no tienen un coste acotado para servirlos en una petición HTTP.
