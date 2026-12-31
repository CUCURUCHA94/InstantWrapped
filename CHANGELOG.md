# Historial de cambios de InstantWrapped

## v1.9.14 - Simplifica el control local en Windows

- InstantWrapped.pyw ejecuta directamente las acciones de la miniweb. Se elimina el lanzador por lotes duplicado.
- Abrir demo muestra la copia local de TakeChi. Se retiran las acciones para actualizar, reiniciar o detener TakeChi desde este panel.

## v1.9.13 — Control local en Windows

- Nuevo panel de escritorio para abrir la miniweb o la demo, aplicar el código local, traer cambios de Git, importar el historial y comprobar Mi Wrapped.
- La guía de la API de lectura explica cómo preparar la demo completa de TakeChi con el informe y su detalle.

## v1.9.12 — Miniweb y privacidad del historial

- Acceso directo con `.\miniweb.cmd exportar`, guía de descarga y enlace a Tu Wrapped en takechi.duckdns.org.
- La miniweb abre cada sección con su propia URL, carga el resumen ligero solo cuando se necesita y permite reintentar consultas. La navegación móvil y los rankings admiten textos largos.
- Resumen, tendencias, logros y exportación tienen módulos separados. Compose comparte la configuración común de la API y la miniweb.
- El modo local queda aislado del arranque normal de Python. La API privada solo monta el panel en modo lectura dentro de los datos personales. Se desactivan los registros de acceso de Uvicorn y la caché de respuestas de la API.

## v1.9.11 — Comprobación de configuración de la miniweb

- Corregida la detección de IW_MINIWEB_LOCAL=true en miniweb.cmd. El verificador anterior rechazaba el valor válido de .env.
- Documentada la diferencia entre listas de pistas automáticas de Spotify y listas MusicBrainz aportadas mediante --ediciones.

## v1.9.10 — Álbumes completos y criterios de Tu Wrapped

- Los ocho niveles de álbumes escuchados llegan a 500 y los de colaboraciones a 5.000. El panel detecta cambios de metas y de posiciones de pista.
- Los logros y el informe de álbumes verifican las pistas de cada edición con el catálogo de Spotify disponible en local. Se mantienen los manifiestos opcionales.
- Las tarjetas anuales reutilizan los totales trimestrales del ranking. Los logros y el perfil siguen usando escuchas válidas.

## v1.9.9 — Exportación de Tu Wrapped y miniweb local

- La miniweb descarga un archivo único con perfiles, logros, rankings y agregados mensuales y trimestrales, sin eventos individuales.
- La exportación excluye las escuchas de incógnito y los logros privados. La miniweb resume rasgos, géneros, países y décadas.
- En Windows se puede abrir la miniweb con doble clic. Las imágenes de Docker incluyen el comando corto `iw`.

## v1.9.8 — Auditoría y consolidación del catálogo

- Se consolidan las funciones de etiquetas con las validaciones de fuentes y las consultas de atributos con el cliente de fuentes remotas. Se mantienen los alias de importación usados por el código existente.
- Se documentan riesgos de rendimiento de la validación del panel, límites de API por proceso y reproducibilidad de dependencias en [la revisión del repositorio](docs/REVISION_V1.9.8.md).
- Mi Wrapped mantiene el informe v1 y precarga lo esencial; sesiones, recuerdos y colaboraciones se consultan bajo demanda.
- Tendencias usa una comparación conjunta por identidad, calcula cambios antes de limitar y valida la revisión del informe.
- Se trasladan las etiquetas de Wikidata de géneros al backend sin modificar los alias ni las equivalencias de cálculo.
- El análisis conserva el instante original de reproducción y los valores nulos originales de `skipped` y `shuffle`.

## v1.9.7 — Supervisión del catálogo y actualización de Mi Wrapped

- El supervisor respeta las pausas largas y vuelve a conectar tras errores temporales de PostgreSQL.
- El diagnóstico reúne las colas de catálogo y Spotify, los reintentos y las coincidencias que necesitan revisión.
- Las consultas de géneros avanzan aunque un lote carezca de etiquetas. Se reconoce el idioma principal de obras sin lista de idiomas.
- La opción `--actualizar-panel` recalcula el tiempo efectivo y genera el informe al terminar el lote.

## v1.9.6 · Perfiles anuales en la miniweb

- El resumen permite elegir año, consultar similitudes e intensidades y descargar las tres tarjetas en PNG.
- Los totales temporales consultan las asociaciones de álbum una vez por pista para evitar esperas en historiales extensos.

## v1.9.5 · Personalidades y tiempo efectivo

- Las doce personalidades combinan seis intensidades y conservan las mediciones originales.
- La migración 11 reparte el tiempo solapado entre pistas y conserva las escuchas válidas.
- Se ajustan los niveles de orígenes y géneros.

## v1.9.4 · Enriquecimiento del catálogo abierto

- La búsqueda de artistas funciona con el historial importado sin requerir
  acceso a la API de Spotify. Si hay un ISRC, se usa para buscar la grabación.
- Los géneros pueden proceder de Wikidata o de MusicBrainz. Se admiten
  correcciones locales de género y país por artista.
- Las búsquedas sin resultados se revisan después de 90 días al ejecutar
  el enriquecimiento. Los casos ambiguos siguen sujetos a revisión.

## v1.9.3 · Cápsula del tiempo y calendario

- El informe incluye hitos diarios para elegir un recuerdo por fecha.
- El calendario descuenta los solapamientos sin alterar las reproducciones.
- El catálogo prioriza lo más escuchado y admite también pistas poco frecuentes.

## v1.9.2 · Días destacados

- Los récords diarios cuentan una sola vez el tiempo simultáneo y reparten
  las escuchas entre días locales. Se conservan los totales del calendario.
- El panel incluye los cinco días con más artistas nuevos y explica cada criterio.

## v1.9.1 · Personalidades musicales

- La CLI y el informe anual comparten doce combinaciones de seis indicadores
  y calculan su similitud de 0 a 100. Constancia aporta hasta 8 puntos
  y nostalgia hasta 12. Se mantienen los rankings de afinidad.
- El informe incluye puntuaciones, descripciones y colores opcionales.
  Regenera el panel con `python -m src.backend.generar_panel` en la API
  para actualizar informes existentes. Consulta [Identidad](docs/IDENTIDAD.md).

## v1.9.0 · Mi Wrapped y calendario

- El calendario incluye sesiones diarias agregadas para TakeChi y conserva el
  límite del informe omitiendo los detalles más antiguos cuando sea necesario.
- El entorno de desarrollo usa un panel independiente de la miniweb.

## v1.8.1 · Consultas de análisis compartidas

- Las fichas y los análisis por periodo comparten los cálculos de artistas,
  canciones y álbumes. Los rankings por reproducciones y tiempo reutilizan
  los datos agrupados y conservan sus propios límites y desempates.
- Las tendencias consultan solo la categoría solicitada. La validación de
  Mi Wrapped lee el total de reproducciones, el tiempo y las fechas del
  historial sin calcular todos los rankings.
- Se conservan la API v1, la importación y la generación del panel.

## v1.8.0 · Miniweb local

- Se añade una miniweb de referencia para consultar las estadísticas
  locales y un perfil opcional de Docker Compose para ejecutarla.

## v1.7.4 · Procesamiento unificado

- `procesar ejecutar` concentra la importación y la transformación incremental.
  Retira los comandos CLI `importar`, `transformar` y `pipeline`; las funciones
  internas de importación siguen disponibles para el backend.
- `ejecutar --panel` actualiza Mi Wrapped tras cambios o cuando la copia está
  obsoleta. `panel` conserva `estado` como consulta de diagnóstico.
- La CLI mueve los archivos publicados a `data/procesado` por defecto;
  `--sin-mover` permite mantenerlos en `data/entrante`. Los directorios y
  zonas de procesamiento se toman de la configuración del entorno.
- Se actualizan las guías y pruebas de la CLI.

## v1.7.3 · CLI y Docker Compose

- Se retiran `artista`, `cancion`, `temporal` y `buscar` de la CLI. TakeChi y
  las rutas de lectura v1 conservan esas consultas. `general --top` resume
  el historial y los favoritos por tiempo. `--version` muestra la versión.
- Siguen disponibles `personales` e `identidad`, incluidos filtros avanzados,
  archivos propios y preferencias que la web solo cubre parcialmente.
- El Compose normal toma la conexión de `DB_*` y admite el perfil opcional
  `web`. Revisa `DB_HOST` y `DB_PORT` al actualizar. La API recibe únicamente
  su configuración. Para integraciones opcionales usa la CLI de Python
  con el entorno del propietario.
- La copia de desarrollo y el servidor de lectura conservan sus propios
  ajustes. No se crean bases ni se aplican migraciones al arrancar.
- Se actualizan las guías de procesamiento y configuración del servidor.

## v1.7.2 · Refactorización del backend

- Se agrupan las consultas comunes y se reúnen el catálogo de logros,
  las reglas privadas y su evaluación en un módulo. El backend pasa de
  59 a 43 archivos Python. Cambian rutas internas de importación.
- Las fichas y los resúmenes cuentan como finalizadas las reproducciones
  con `trackdone` sin salto marcado. Los bucles en fichas exigen una pausa
  máxima de 60 segundos y tiempo reproducido disponible.
- Mi Wrapped conserva el umbral del 90 % con duración conocida. Los favoritos
  del perfil suman solo tiempos positivos. La API lee y valida una sola
  copia del panel por petición.
- Se mantienen los comandos de la CLI y el formato de la API v1.

## v1.7.1 · Explorar datos y perfil anual

- TakeChi puede consultar álbumes confirmados por Spotify, ver sus estadísticas
  y filtrar la actividad temporal por un único artista, canción o álbum.
- Mi Wrapped organiza perfil, favoritos, tendencias, calendario y logros. Añade
  perfiles por año con cobertura explícita y conserva la lectura de informes
  v1 anteriores que no contienen esos perfiles.
- Los favoritos muestran sus nueve rankings con una lista de hasta 100
  candidatos; las tendencias comparan subidas y bajadas en ventanas de 7, 30,
  90 y 365 días. Los récords personales incluyen sesiones ordenadas por tiempo
  de escucha de todo el historial.
- Las nuevas rutas siguen siendo GET, respetan los permisos y proxies Caddy
  existentes, y no cambian el formato de exportación portátil ni la versión de
  la API.
- `/analisis/afinidad` devuelve rankings de afinidad del intervalo elegido con
  la misma fórmula de Favoritos y una lectura acotada a esas fechas.
- Los logros usan ocho niveles equilibrados e IDs estables. Mi Wrapped separa
  máximos, progreso y extras, y conserva iconos y explicaciones para cada logro.


## v1.6.0

- La API admite clientes privados con permisos por operación y oculta su
  documentación interactiva cuando se configura la autenticación. El modo
  anterior se conserva durante la migración de clientes.
- Los identificadores y desplazamientos de la API se limitan al rango BIGINT
  de PostgreSQL. Consulta la [guía de acceso privado](docs/API_PRIVADA.md).
- Las consultas privadas disponen de límites de concurrencia, frecuencia y
  tiempo SQL, con conexiones de solo lectura.
- La CLI procesa archivos estables, recupera importaciones interrumpidas y
  publica agregados diarios incrementales. Incluye exportaciones portátiles
  versionadas con vistas previas y opciones de privacidad. Consulta la
  [guía de procesamiento](docs/PROCESAMIENTO.md).
- Las publicaciones de una misma grabación se agrupan con ISRC válido y
  metadatos de título, créditos y duración compatibles, sin cambiar sus
  relaciones de álbum ni el número de escuchas.
- Las fichas de artista distinguen canciones principales y colaboraciones a
  partir del orden de créditos de Spotify. El resumen global cuenta cada
  reproducción una sola vez.
- Se pueden transportar respuestas de Spotify privadas y catálogo CC0 público
  entre entornos mediante comandos locales validados. La caché no se consulta
  en Spotify durante la importación.

## Logros avanzados · En desarrollo

- Se admiten catálogos locales de logros con metas por día, sesión, mes, año e
  historial. Las reglas locales quedan excluidas de Git.
- Las metas avanzadas descartan intervalos solapados y duraciones anómalas.
  Los logros locales permanecen ocultos hasta desbloquearse por defecto.

## v1.4.1 · Logros ampliados

- La colección pasa de 15 a 64 logros con hitos de escucha, descubrimiento,
  constancia, sesiones y reencuentros.
- Se separan las pistas por edición al comprobar álbumes completos y se
  limitan duraciones anómalas al calcular horas de escucha.
- Se conservan los identificadores y las recompensas de los logros anteriores.

## v1.4.0 · Estadísticas personales

- Se incorporan bloques de sesiones, álbumes, tendencias, rankings, diversidad y
  récordes personales, con reglas y cobertura separadas de las métricas v1.
- La CLI permite conservar un estado privado de secuencia y recalcular tras
  importaciones tardías. Las listas de edición completas son opcionales.
- Se admiten jerarquías de géneros con procedencia y comparaciones de sesiones
  en ventanas de igual duración.
- Consulta [la guía de estadísticas personales](docs/PERSONALES.md) para ver criterios,
  límites de evidencia y opciones de reanudación.

## v1.3.0 · Sin publicar

- El enriquecimiento combina módulos locales con búsquedas automáticas de MusicBrainz y Wikidata. No requiere Spotify Premium ni tokens de estas fuentes.
- La cola persistente reanuda búsquedas, consultas de entidades y páginas de ediciones. Los vínculos ambiguos quedan para revisión y los errores pueden reabrirse desde la CLI.
- Se amplían los metadatos de artistas, grabaciones, obras y ediciones. Los módulos de entidades de formato 2 conservan fuente, licencia, fecha y versión.
- La [migración 7](sql/7_catalogo_trabajos.sql) añade la cola y las evidencias relacionadas sin modificar las tablas de Spotify. La CLI muestra el progreso y permite limitar las consultas.
- Catálogo local opcional de grabaciones, ediciones, obras y créditos de MusicBrainz. Wikidata aporta identificadores y etiquetas de artistas. Funciona sin Spotify Premium y sin conexión con los módulos instalados.
- La CLI permite crear, descargar, verificar e instalar módulos CC0 por versiones. Una actualización fallida conserva la versión activa.
- Las fichas muestran procedencia, licencia, fecha, confianza y estado. Los vínculos privados distinguen candidatos, homónimos y selecciones manuales.
- El enriquecimiento local avanza por lotes y prioriza artistas según su actividad. Las consultas externas por identificador público son opcionales y respetan pausas independientes.
- Se añade [la migración 6](sql/6_catalogo_abierto.sql). Se conservan las siete rutas de lectura, las métricas históricas y la caché de Spotify. Consulta la [guía del catálogo](docs/CATALOGO.md).

## v1.2.0 · Análisis y CLI

- Nuevos comandos `temporal`, `buscar` y `calidad`. La CLI valida identificadores, fechas, lotes y límites.
- Se muestran días activos, tiempo medio diario, mes con más tiempo y detalles de los rankings por artista. Los empates tienen un orden estable y los álbumes homónimos se separan por identificador.
- Se comparten cálculos y secuencias entre análisis. Se mantienen las fórmulas históricas de repetición y finalización.
- El diagnóstico distingue duraciones nulas, negativas y cero. Compara el máximo exacto con una duración independiente cuando existe, sin excluir eventos automáticamente.

## v1.1.0 · Progreso y reanudación de Spotify

- Los comandos `spotify-estado` y `spotify-reanudar-pausa` permiten revisar la cola, la cobertura y las pausas locales.
- Se priorizan las pistas escuchadas y se deja la discografía completa como opción. El supervisor en segundo plano reanuda esperas con fecha y señala cuándo hace falta intervención.
- La [migración 5](sql/5_spotify_reanudacion.sql) separa las pausas de las respuestas. El formato privado JSONL v2 conserva fechas y estado de aplicación. La lectura del formato anterior requiere activación explícita.

## v1.0.1 · Estabilidad y privacidad

- El enriquecimiento reutiliza respuestas disponibles, conserva el progreso al interrumpirse y limita reintentos ante errores de cuota o permisos.
- Se valida la paginación y se evita marcar como aplicadas respuestas incompletas o sin destino.
- La importación conserva archivos incompletos y evita sobrescribir originales homónimos. Los lotes confirmados se pueden reintentar sin duplicar registros.
- Se aíslan los servicios y la configuración privada en las pruebas, se comprueban los contratos HTTP y se sanea la información de error.

## v1.0.0 · Versión inicial

- Importación de historiales JSON, deduplicación y transformación a dimensiones y reproducciones en PostgreSQL.
- CLI para preparar la base, importar y consultar estadísticas generales, de artistas y de canciones.
- Análisis temporal, búsquedas paginadas y API de solo lectura con comprobación de disponibilidad.
- Enriquecimiento y caché local de Spotify, ejecución con Docker y pruebas de los módulos principales.
