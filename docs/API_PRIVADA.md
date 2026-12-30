# Acceso privado a la API

La API conserva sus rutas GET y respuestas de lectura. Por defecto exige
`API_CLIENTES_JSON` y detiene el arranque si falta. Para una migración local
se puede desactivar explícitamente con `API_AUTH_REQUERIDA=false` y sin clientes.
Ese modo permite consultar las estadísticas a cualquiera que pueda alcanzar la
API. Mantén el servicio en una red privada con HTTPS en el punto de entrada.

Con la extensión opcional de estadísticas públicas de TakeChi, el servidor envía el token y los visitantes
pueden consultar las estadísticas sin iniciar sesión. La configuración privada
de Compose exige los clientes y no publica el puerto de la API. Su despliegue
requiere las redes y el rol PostgreSQL indicados en la guía de TakeChi.

## Despliegue con Docker Compose

La preparación de PostgreSQL, la conexión inicial y las copias de seguridad
están en la [guía de instalación](INSTALACION.md). Este Compose privado también
requiere una base y un rol ya preparados; no crea el servidor PostgreSQL.

La demo de TakeChi ofrece el mismo historial y Mi Wrapped que `dev:local`.
Configura **`IW_PANEL_WEB=true`** en el entorno privado de este servidor y
prepara el informe desde la misma base, host, puerto y zona horaria. Conserva
`musica-v1.json` y su `detalle-*.json` juntos. Revisa con `iw panel estado`
que el informe esté listo y la verificación sea `comprobada`. La generación
se hace en el entorno de mantenimiento con permisos para escribir el informe.

TakeChi usa `compose.public.yml` junto a `compose.public-stats.yml`. Los visitantes
pueden consultar también las estadísticas por URL, incluidos fechas, horarios
y hábitos de escucha. Tu Wrapped procesa en el navegador los archivos de los
visitantes. La variante estática de TakeChi funciona sin API y solo ofrece Tu Wrapped.

El servicio de lectura monta `data/panel/` como solo lectura, junto con los
registros de la aplicación en `logs/`. Mantén los JSON originales, la caché y las
exportaciones fuera de esas carpetas. Prepara los permisos del directorio del
panel para el proceso que lo genera y deja acceso de lectura al usuario del
contenedor. La importación y el enriquecimiento se ejecutan en el entorno local.
Las consultas se sirven a través del proxy del mismo origen. El Compose privado
desactiva CORS y Uvicorn omite el registro de acceso.

Desde la raíz de InstantWrapped, `docker-compose.private.yml` define la API
completa. Usa el nombre del proyecto existente que muestre `docker compose ls`
para evitar crear otro contenedor.

```sh
docker compose --env-file .env -p instantwrapped -f docker-compose.private.yml config --quiet
docker compose --env-file .env -p instantwrapped -f docker-compose.private.yml up -d --build --no-deps api
docker compose --env-file .env -p instantwrapped -f docker-compose.private.yml ps
```

El `.env` necesita `IW_READONLY_USER`, `IW_READONLY_PASSWORD`,
`IW_READONLY_DB_NAME`, la conexión a PostgreSQL y las redes existentes.
`API_CLIENTES_JSON` y `API_HEALTH_TOKEN` contienen los clientes HTTP y el token
de salud. Por compatibilidad se aceptan `IW_API_CLIENTES_JSON` e
`IW_API_HEALTH_TOKEN`. Si están definidas, conservan prioridad para que los
despliegues existentes mantengan sus tokens. Usa una sola pareja de variables.
Conserva el mismo token de la pasarela en TakeChi.

El archivo privado no publica el puerto 8000. Usa `IW_DB_HOST` como nombre
del servicio PostgreSQL, `IW_DB_PORT` como puerto interno e `IW_DB_NETWORK`
como red Docker externa. Los valores habituales son `postgres_db`, `5432`
y `postgres_dbnet`. El nombre de la base se indica por separado en
`IW_READONLY_DB_NAME`. La red del proxy es `TAKECHI_STATS_NETWORK`
(por defecto `takechi_net`). Desde ella, el destino es
`instantwrapped-api:8000`. No es necesario que el proxy tenga acceso a PostgreSQL.

Al volver al servidor, comprueba los nombres con `docker compose ls` y
`docker network ls`. Verifica la existencia del rol de lectura, sus permisos,
las migraciones y la copia de seguridad. Conserva el entorno del servidor.
Si el origen cambia, regenera el informe con la misma dirección, puerto y
base que usará la API. Cambiar solo el nombre de la red no mueve datos.

`docker-compose.yml` sirve para el uso local. No uses `config` sin `--quiet` para compartir resultados,
ya que puede mostrar secretos.

## Configuración

### Primera instalación con Docker

Si ya tienes clientes válidos, conserva sus tokens. Para una instalación nueva,
configura primero la conexión PostgreSQL en `.env` y ejecuta desde la raíz de
InstantWrapped en PowerShell. Este comando genera valores aleatorios localmente
y los imprime en tu terminal. No escribe en la base ni en tus archivos.
No compartas la salida.

```powershell
@'
import hashlib, json, secrets
salud, web = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
def cliente(token, permisos):
    return {'token_sha256': hashlib.sha256(token.encode()).hexdigest(), 'permisos': permisos}
permisos = ['health', 'analisis:general', 'analisis:temporal',
            'artistas:listar', 'artistas:estadisticas', 'canciones:listar',
            'canciones:estadisticas', 'albumes:listar', 'albumes:estadisticas']
clientes = {'salud': cliente(salud, ['health']), 'web': cliente(web, permisos)}
print("API_CLIENTES_JSON='" + json.dumps(clientes) + "'")
print('API_HEALTH_TOKEN=' + salud)
print('INSTANTWRAPPED_PRIVATE_TOKEN=' + web)
'@ | docker run --rm -i python:3.12-slim python -
```

Sustituye las tres entradas en tu `.env`. El perfil opcional `web` usa el
token de lectura desde Caddy, incluido el permiso de salud. La API recibe
los hashes y el token de su propia comprobación. Si ejecutas TakeChi por
separado, configura su `INSTANTWRAPPED_PRIVATE_TOKEN` en el entorno de TakeChi.
No uses el prefijo `PUBLIC_` para ese token. Para una pasarela pública, limita
los permisos y revisa quién puede ver el panel antes de activarlo.

### Añadir un cliente con permisos limitados

Cada cliente usa un token aleatorio independiente. Genera uno en un entorno
privado y conserva el token para el cliente y su hash para la API.

```powershell
python -c "import secrets,hashlib; t=secrets.token_urlsafe(32); print('Token:',t); print('SHA-256:',hashlib.sha256(t.encode()).hexdigest())"
```

En `.env`, sustituye el hash de ejemplo por el generado. La configuración debe
ser un objeto JSON no vacío. Los hashes deben ser SHA-256 hexadecimales en
minúsculas y únicos. Una configuración inválida impide el arranque.

```dotenv
API_CLIENTES_JSON='{"lector":{"token_sha256":"0000000000000000000000000000000000000000000000000000000000000000","permisos":["analisis:general","analisis:temporal"]}}'
```

El valor anterior es un marcador de ejemplo. Añade solo los permisos necesarios
para cada cliente. Envía el token mediante `Authorization: Bearer <token>`.
Los tokens ausentes o incorrectos reciben 401. Un cliente autenticado sin el
permiso requerido recibe 403. La comprobación ocurre antes de consultar la base.

| Permiso | Ruta bajo `/api/v1` |
| --- | --- |
| `health` | `/health` |
| `analisis:general` | `/analisis/general` y `/analisis/tendencias` |
| `analisis:temporal` | `/analisis/temporal` y `/analisis/afinidad` |
| `artistas:listar` | `/artistas` |
| `artistas:estadisticas` | `/artistas/{id}/estadisticas` |
| `canciones:listar` | `/canciones` |
| `canciones:estadisticas` | `/canciones/{id}/estadisticas` |
| `albumes:listar` | `/albumes` |
| `albumes:estadisticas` | `/albumes/{id}/estadisticas` |

## Métricas disponibles

`/analisis/general` devuelve totales de reproducciones, canciones, artistas y
álbumes, tiempo de escucha, promedios, máximos, actividad, rankings, momentos y
patrones de escucha. `/analisis/temporal` añade la serie por día o mes, el mapa
de calor por hora y día de semana, rankings del periodo y el detalle temporal
cuando se filtra por canción, artista o álbum. El filtro acepta solo uno de
esos identificadores. El catálogo y las fichas de álbum usan únicamente
relaciones confirmadas por Spotify.

`/analisis/afinidad` recibe `categoria`, `desde`, `hasta` y un `limite` de 1 a
100. Devuelve nombres y puntuaciones del mismo cálculo ponderado que los
rankings de Favoritos, limitado a ese intervalo. No incluye IDs ni eventos.

Las fichas de artista informan reproducciones, tiempo, actividad, tops,
patrones, cobertura del catálogo y recuentos de canciones principales y
colaboraciones. Las fichas de canción incluyen reproducciones y tiempo,
artistas participantes con su rol, publicaciones en álbumes y la cantidad y
criterio de publicaciones equivalentes. Las métricas globales cuentan cada
escucha una sola vez.

Una reproducción cuenta como finalizada si termina con `trackdone` y no tiene
un salto marcado. En Mi Wrapped, una escucha completa mide otro aspecto,
haber oído al menos el 90 % de una duración conocida.

Las fichas y sus rankings cuentan un bucle cuando dos escuchas consecutivas
de la misma grabación tienen tiempos registrados y la pausa es de 60 segundos
o menos. Se resta la duración reproducida de la segunda escucha al intervalo
entre finales. La primera puede preceder al periodo consultado. No se exige
una duración mínima. Mi Wrapped exige además dos escuchas válidas.
El porcentaje histórico de repetición sigue usando canciones distintas y
reproducciones totales.

### Mi Wrapped

Con clientes de API configurados e `IW_PANEL_WEB=true`, `GET /api/v1/analisis/general`
puede incluir el campo opcional `panel`. Comparte el permiso `analisis:general`.
**Todos los lectores del resumen podrán ver el informe**, incluso los visitantes
de una pasarela pública que use el token del servicio. Actívalo solo si ese grupo
está autorizado. El Compose privado y el normal lo desactivan por defecto. La extensión de
desarrollo lo activa salvo que indiques `IW_LOCAL_PANEL_WEB=false`.

1. En un entorno de procesamiento con el historial completo y el catálogo, ejecuta
   `python -m src.backend.generar_panel`. Reemplaza de forma atómica el archivo
   privado `data/panel/musica-v1.json`. La cuenta web no necesita acceso a `raw`.
2. Si el servidor usa otra máquina, transfiere por un canal privado el complemento
   `detalle-*.json` de la misma revisión cuando exista y después `musica-v1.json`.
   Ambos se leen desde `data/panel/`. Nunca los copies al sitio estático.
3. En una instalación privada, habilita la variable y recrea la API. Despliega
   también la versión de TakeChi que admite el panel. Caddy conserva las rutas.
4. Genera el informe de nuevo tras actualizar el historial o sus metadatos.
   La API lo descarta si supera 1 500 000 bytes, falla el contrato
   `PanelMusical`, cambia el total, el tiempo, el rango, la base o la huella del
   catálogo. Los campos internos de origen y catálogo no se incluyen en la
   respuesta web. Si falta o caduca, `/analisis/general` devuelve `panel_estado`
   con un motivo breve para que TakeChi muestre el reintento.

Para revisar o generar el informe sin consultar eventos desde la web:

```sh
python -m src.backend.cli panel estado
python -m src.backend.cli procesar ejecutar --panel
```

`procesar ejecutar --panel` actualiza el informe después de una publicación
correcta si no coincide con los datos actuales. `panel estado` informa el estado
sin imprimir nombres ni métricas personales.

El contrato continúa en la versión 1 e incluye periodo, zona, fecha de
generación, perfil, calendario y series. `perfiles_anuales` es opcional, por lo
que los informes v1 anteriores siguen siendo válidos. El JSON contiene
Perfil, Favoritos, Tendencias, Calendario y Logros. TakeChi integra las series
de Favoritos en Tendencias y presenta cuatro pestañas. El perfil anual expone
indicadores y cobertura agregados, sin eventos individuales.
Los campos anuales opcionales `personalidades` y `constancia_ponderada` se
incorporan en v1.9.1. Cada personalidad incluye nombre, descripción, color
hexadecimal y puntos de similitud. La lista se ordena de mayor a menor
y puede estar vacía si falta muestra. Consulta [cómo se calcula](IDENTIDAD.md#personalidades-musicales).

El campo anual opcional `intensidades` contiene los seis valores normalizados
del radar. `indicadores` conserva los valores medidos. Ambos usan fracciones
entre 0 y 1 y admiten valores nulos por falta de historial. Los cálculos de
tiempo efectivo requieren la [migración 11](PROCESAMIENTO.md).

Desde v1.9.2, Perfil incluye los cinco días con más artistas nuevos y
los [récords diarios sin solapes](PERSONALES.md#bloques). En un informe
anterior, TakeChi identifica la serie antigua como **Tiempo acumulado**.
Para aplicar el cambio sin una nueva importación, vuelve a generar el informe
con `python -m src.backend.generar_panel` en el entorno de procesamiento.

Las nueve series de favoritos calculan todos sus candidatos y conservan hasta
100 filas: Artistas, Canciones y Álbumes, cada uno por Afinidad, Escuchas y
Tiempo. Las comparaciones de 7, 30, 90 y 365 días muestran hasta cinco filas
por sentido. Los máximos mensuales se preparan por separado para cada categoría
y conservan hasta 100 filas; los primeros artistas registrados también conservan
hasta 100. Las fechas del resumen y `limite_top` no modifican este informe. El
calendario diario conserva hasta 3660 días y la actividad mensual hasta 100 meses.
El campo opcional `calendario[].sesiones` resume cada tramo del día con hora
local de inicio estimada y fin, tiempo musical, pausas, escuchas válidas y
bucles. Cada escucha se atribuye al día en que acaba. Si el informe supera el
límite, se omite primero el detalle de sesiones de los días más antiguos.
Quienes tengan acceso al panel podrán ver las franjas horarias de escucha.
El campo opcional `calendario[].recuerdos` contiene hasta seis hitos diarios,
cada uno con clase, nombre y valor. Puede revelar el día de descubrimiento de
una canción, artista o álbum. El calendario descuenta los solapamientos y
divide el tiempo en cada medianoche local. Las sesiones mantienen las duraciones
acumuladas de las reproducciones que terminan ese día.
La API de desarrollo y la miniweb comparten la conexión de Compose y el informe de `data/panel`.

Las tarjetas de logro usan `familia`, `nivel`, `clase`, `icono` y, para un
especial ya obtenido, una `figura` de la lista cerrada de símbolos SVG locales.
No se publica el identificador interno. Un secreto pendiente contiene solo un
candado neutro y «Por descubrir»; no incluye su título, meta, familia, nivel ni
pista. Los ultrasecretos aparecen solo al obtenerse y no cuentan en el progreso
normal de la colección. El navegador admite informes v1 anteriores sin estos
metadatos y usa una insignia genérica para esas tarjetas.

`GET /api/v1/analisis/tendencias?categoria=artistas&dias=30&hasta=2026-01-31`
compara las dos ventanas inclusivas que terminan en la fecha elegida. Admite
artistas, canciones y álbumes confirmados por Spotify. Solo devuelve cambios
agregados, sin identificadores. Si falta historial para cubrir ambas ventanas,
marca la cobertura como incompleta y no presenta subidas ni bajadas.

El informe usa las reglas de [estadísticas personales](PERSONALES.md) y el
catálogo enriquecido. Por ello, los artistas acreditados y las escuchas válidas
pueden diferir de los totales del resumen. En **Perfil → Cobertura del catálogo**
se cuentan publicaciones individuales para medir cuántas disponen de créditos,
datos de Spotify o vínculos con MusicBrainz. Los logros se recalculan a partir del
historial, sin cargar preferencias, archivos privados, ediciones manuales ni
logros personalizados. Los parámetros de recalibración, diagnósticos internos
y eventos individuales permanecen en la CLI.

### Acceso a la documentación

Con autenticación activa, `/docs`, `/redoc` y `/openapi.json` quedan deshabilitados.
También se deshabilitan por defecto sin autenticación. Para consultarlos en
desarrollo local, usa `API_DOCUMENTACION_LOCAL=true`,
`ENVIRONMENT=development` y desactiva explícitamente la autenticación. El
servidor debe permanecer en una interfaz privada.
Después de migrar los clientes, establece `API_AUTH_REQUERIDA=true` para
impedir que la API arranque si falta la configuración de clientes privados. El
valor predeterminado es `true`. La presencia de
clientes activa la autenticación independientemente de ese valor.
El healthcheck de Compose necesita `API_HEALTH_TOKEN` con el token de un cliente
que tenga únicamente el permiso `health`. Este token queda en el entorno del
contenedor. Para el healthcheck local usa también la cabecera Bearer.

## Migración de clientes

1. Prepara los tokens y configura los clientes privados antes de activar la
   autenticación en la API. Guarda los tokens fuera del repositorio.
2. Actualiza los clientes para enviar la cabecera. Una web estática pública no
   puede guardar un token privado. La pasarela pública de TakeChi limita las
   rutas, operaciones y datos que expone. Para una vista privada, protege además
   el acceso del usuario al intermediario. No incluyas tokens privados en
   variables públicas de Astro ni en archivos compilados.
3. Configura `API_CLIENTES_JSON` y el healthcheck, reinicia la API y comprueba
   una consulta autorizada y otra sin token. CORS solo controla qué orígenes
   pueden leer respuestas desde un navegador.
4. Para revocar o rotar un token, actualiza su hash y reinicia la API. Usa una
   cuenta PostgreSQL de solo lectura y revisa los permisos efectivos del
   despliegue. Esta configuración no configura HTTPS ni protege el puerto por sí
   sola.

La paginación mantiene `limite` entre 1 y 100. Los identificadores y
desplazamientos deben caber en un entero BIGINT de PostgreSQL. Los límites de
fechas y rankings se conservan según el contrato de lectura existente.

## Límites y permisos de base de datos

| Variable | Valor predeterminado | Efecto |
| --- | --- | --- |
| `API_CONCURRENCIA` | 4 | Consultas simultáneas por proceso |
| `API_CONSULTAS_POR_MINUTO` | 120 | Consultas por minuto y proceso |
| `API_TIMEOUT_SQL_MS` | 10000 | Tiempo máximo por sentencia SQL |

El exceso de concurrencia devuelve 503 y el de frecuencia devuelve 429.
`health` no consume la cuota de frecuencia y comparte el límite de concurrencia.
Cada consulta usa una transacción de solo lectura con una instantánea coherente.
Los límites se aplican por proceso. Un despliegue con varias réplicas necesita
límites adicionales en su punto de entrada si requiere una cuota global.

Configura un usuario de PostgreSQL con acceso de lectura a las tablas necesarias
para los análisis. El modo de solo lectura de la aplicación complementa los
permisos de PostgreSQL. El Compose local publica el puerto 8000 solo en
`127.0.0.1`. Para el despliegue usa solo `docker-compose.private.yml`,
que no publica el puerto. Comprueba el alcance real de red y HTTPS antes de
utilizar la API fuera del equipo. Los orígenes CORS deben indicarse explícitamente.

Como propietario de la base, concede acceso al rol de lectura elegido. El
ejemplo usa `takechi_reader` como nombre de un rol existente.

```sql
GRANT USAGE ON SCHEMA analisis, cache_spotify TO takechi_reader;
GRANT SELECT ON analisis.reproduccion, analisis.dim_cancion,
    analisis.dim_artista, analisis.dim_album, analisis.dim_contexto,
    analisis.artista_cancion, analisis.album_artista,
    analisis.v_cancion_identidad, analisis.v_reproduccion_efectiva TO takechi_reader;
GRANT SELECT (clave, tipo, estado, aplicada, spotify_id, respuesta)
    ON cache_spotify.peticion TO takechi_reader;
```

Revisa los permisos heredados y de `PUBLIC`. El rol de la API no necesita
propiedad de tablas, permisos de escritura ni acceso al historial `raw`.
