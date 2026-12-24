# Acceso privado a la API

La API conserva sus rutas GET y respuestas de lectura. Por defecto exige
`API_CLIENTES_JSON` y detiene el arranque si falta. Para una migración local
se puede desactivar explícitamente con `API_AUTH_REQUERIDA=false` y sin clientes.
Ese modo permite consultar las estadísticas a cualquiera que pueda alcanzar la
API. Mantén el servicio en una red privada con HTTPS en el punto de entrada.

Con la vista pública de TakeChi, el servidor envía el token y los visitantes
pueden consultar las estadísticas sin iniciar sesión. La configuración privada
de Compose exige los clientes y no publica el puerto de la API. Su despliegue
requiere las redes y el rol PostgreSQL indicados en la guía de TakeChi.

## Despliegue con Docker Compose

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

El archivo privado no publica el puerto 8000. `docker-compose.yml` sigue siendo
la configuración local. No uses `config` sin `--quiet` para compartir resultados,
ya que puede mostrar secretos.

## Configuración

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
| `analisis:general` | `/analisis/general` |
| `analisis:temporal` | `/analisis/temporal` |
| `artistas:listar` | `/artistas` |
| `artistas:estadisticas` | `/artistas/{id}/estadisticas` |
| `canciones:listar` | `/canciones` |
| `canciones:estadisticas` | `/canciones/{id}/estadisticas` |

## Métricas disponibles

`/analisis/general` devuelve totales de reproducciones, canciones, artistas y
álbumes, tiempo de escucha, promedios, máximos, actividad, rankings, momentos y
patrones de escucha. `/analisis/temporal` añade la serie por día o mes, el mapa
de calor por hora y día de semana, rankings del periodo y el detalle temporal
cuando se filtra por canción o artista.

Las fichas de artista informan reproducciones, tiempo, actividad, tops,
patrones, cobertura del catálogo y recuentos de canciones principales y
colaboraciones. Las fichas de canción incluyen reproducciones y tiempo,
artistas participantes con su rol, publicaciones en álbumes y la cantidad y
criterio de publicaciones equivalentes. Las métricas globales cuentan cada
escucha una sola vez.

### Mi Wrapped

Con clientes de API configurados e `IW_PANEL_WEB=true`, `GET /api/v1/analisis/general`
puede incluir el campo opcional `panel`. Comparte el permiso `analisis:general`.
**Todos los lectores del resumen podrán ver el informe**, incluso los visitantes
de una pasarela pública que use el token del servicio. Actívalo solo si ese grupo
está autorizado. El Compose privado lo desactiva por defecto. El local lo activa.

1. En un entorno de procesamiento con el historial completo y el catálogo, ejecuta
   `python -m src.backend.generar_panel`. Reemplaza de forma atómica el archivo
   privado `data/panel/musica-v1.json`. La cuenta web no necesita acceso a `raw`.
2. Si el servidor usa otra máquina, transfiere el archivo por un canal privado
   al mismo directorio bajo el volumen `data`. Nunca lo copies al sitio estático.
3. En una instalación privada, habilita la variable y recrea la API. Despliega
   también la versión de TakeChi que admite el panel. Caddy conserva las rutas.
4. Genera el informe de nuevo tras actualizar el historial o sus metadatos.
   La API descarta el archivo si supera 1 500 000 bytes, falla el contrato
   `PanelMusical` o su total difiere del resumen. Un total idéntico no garantiza
   que se trate de la misma biblioteca. Usa siempre la misma fuente de datos.

La versión 1 incluye periodo, zona, fecha de generación, perfil, destacados,
calendario y secciones con series. Las filas tienen nombre, valor, unidad,
detalles y una referencia anterior opcional. Hay clasificaciones acotadas,
comparaciones de 7, 30, 90 y 365 días, sesiones, álbumes, colaboraciones,
diversidad, récords, logros y actividad mensual. Las fechas del resumen y
`limite_top` no modifican este informe. Las clasificaciones usan hasta 15
resultados por defecto, 8 en tendencias y 50 en álbumes. El calendario conserva
hasta 3660 días con actividad y los resúmenes hasta 100 meses.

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
`127.0.0.1`. Para el despliegue usa el archivo adicional de Compose privado,
que elimina esa publicación. Comprueba el alcance real de red y HTTPS antes de
utilizar la API fuera del equipo. Los orígenes CORS deben indicarse explícitamente.

Como propietario de la base, concede acceso al rol de lectura elegido. El
ejemplo usa `takechi_reader` como nombre de un rol existente.

```sql
GRANT USAGE ON SCHEMA analisis, cache_spotify TO takechi_reader;
GRANT SELECT ON analisis.reproduccion, analisis.dim_cancion,
    analisis.dim_artista, analisis.dim_album, analisis.dim_contexto,
    analisis.artista_cancion, analisis.v_cancion_identidad,
    cache_spotify.peticion TO takechi_reader;
```

Revisa los permisos heredados y de `PUBLIC`. El rol de la API no necesita
propiedad de tablas, permisos de escritura ni acceso al historial `raw`.
