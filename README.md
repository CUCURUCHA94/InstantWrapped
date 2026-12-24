# InstantWrapped

InstantWrapped importa historiales de Spotify en PostgreSQL y calcula analiticas
de reproducciones. La API web permite probar en modo de solo lectura los
analisis existentes desde TakeChi.

El [catálogo abierto opcional](docs/CATALOGO.md) permite consultar MusicBrainz y
Wikidata sin Spotify Premium. Consulta el [historial de cambios](CHANGELOG.md)
para ver las novedades de cada versión.

La guía del catálogo incluye el [mapa de tablas y metadatos](docs/CATALOGO.md#tablas-y-metadatos)
y ejemplos de consulta en PostgreSQL.

Los bloques de [estadísticas personales](docs/PERSONALES.md) se consultan desde la CLI.
La guía de [identidad musical](docs/IDENTIDAD.md) explica los perfiles, logros y recuerdos.

## Procesamiento local y exportación

La versión 1.6 incorpora procesamiento recuperable, agregados diarios y archivos
portátiles con distintos niveles de detalle. Consulta la
[guía de procesamiento](docs/PROCESAMIENTO_V1_6.md) para preparar la migración,
procesar historiales y revisar una exportación antes de compartirla.
Las [decisiones de despliegue pendientes](docs/PENDIENTES_V1_6.md) se mantienen
por separado.

La API agrupa publicaciones de una misma grabación solo cuando convergen ISRC,
título, créditos y duración; conserva cada publicación para sus estadísticas de
álbum. Las fichas de artista muestran canciones principales y colaboraciones.
La [guía privada de API](docs/API_PRIVADA.md) documenta sus métricas y permisos;
la guía del [catálogo](docs/CATALOGO.md#exportar-e-importar-el-enriquecimiento-local)
incluye el transporte del catálogo local.

## Beta web local

1. Copia `.env.example` a `.env` y configura la conexion PostgreSQL. Las
   credenciales de Spotify y Telegram no son necesarias para iniciar la API de
   analisis.
2. Instala las dependencias e inicia la API:

   ```powershell
   pip install -r requirements.txt
   python -m src.backend.api
   ```

3. En TakeChi, copia su `.env.example` a `.env` y ejecuta:

   ```powershell
   npm install
   npm run dev
   ```

4. Abre `http://localhost:4321/instantwrapped`. Astro reenvía las consultas a
   `http://127.0.0.1:8000` con el token privado de su servidor. La documentación está en
   `http://127.0.0.1:8000/docs` cuando activas `API_DOCUMENTACION_LOCAL=true`
   en desarrollo y la autenticación está desactivada.

La API escucha por defecto solo en `127.0.0.1:8000` y permite los origenes de
desarrollo de Astro (`localhost:4321` y `127.0.0.1:4321`). Al alojar una
instancia para otras personas, configura `API_HOST`, `API_PORT` y
`API_CORS_ORIGINS` para el origen exacto de su web. No compartas el archivo
`.env`: contiene credenciales de la base de datos. Configura los clientes y el
token de salud siguiendo la [guía de acceso privado](docs/API_PRIVADA.md).
El modo sin autenticación sigue disponible para migraciones locales. CORS no
protege la API.

## API con Docker

1. Copia `.env.example` a `.env` y configura las credenciales de tu PostgreSQL
   y los clientes HTTP de la [guía de acceso privado](docs/API_PRIVADA.md).
   `DB_HOST` debe ser un hostname o una IP accesible desde el
   contenedor; `localhost` apunta al propio contenedor. Compose no crea ni
   publica la base de datos.
2. Construye la imagen e inicia la API:

   ```powershell
   docker compose build api
   docker compose up -d api
   ```

La API local queda disponible en `http://localhost:8000` y Compose comprueba
`/api/v1/health`. Para detener el servicio ejecuta `docker compose down`.

Para desplegar la API privada conectada a TakeChi, usa el archivo de la raíz
`docker-compose.private.yml`. Requiere el usuario PostgreSQL de lectura, los
clientes HTTP y las redes descritos en la [guía privada](docs/API_PRIVADA.md).
Desde la raíz de InstantWrapped, usando el nombre de proyecto existente:

```sh
docker compose --env-file .env -p instantwrapped -f docker-compose.private.yml config --quiet
docker compose --env-file .env -p instantwrapped -f docker-compose.private.yml up -d --build --no-deps api
```

Rutas de analisis:

- `GET /api/v1/health`
- `GET /api/v1/analisis/general`
- `GET /api/v1/analisis/temporal`
- `GET /api/v1/artistas` y `GET /api/v1/artistas/{id}/estadisticas`
- `GET /api/v1/canciones` y `GET /api/v1/canciones/{id}/estadisticas`

Los catalogos aceptan `buscar`, `limite` y `desplazamiento`; los rankings
aceptan `limite_top`. El analisis temporal acepta `desde`, `hasta`,
`granularidad` (`mes` o `dia`) e `id_artista` o `id_cancion` (no ambos); el agrupamiento diario requiere
ambas fechas y admite intervalos de hasta 366 dias; el mensual admite hasta 20
anos. Devuelve tendencias, rankings del intervalo y reproducciones por dia de
la semana/hora, ademas de totales, tiempos, momentos y patrones de escucha
calculados solo dentro del rango seleccionado. Si se indica `id_artista`, estas
metricas y rankings se limitan a las reproducciones asociadas al artista, e
incluye sus porcentajes frente al total del mismo intervalo, mejores canciones
y albumes, tasas de escucha y cobertura del catalogo en ese rango. Los endpoints
no permiten importar, modificar ni borrar datos. Con `id_cancion`, las series,
rankings, momentos, patrones y mapa de calor se limitan a esa canción; la
respuesta incluye además sus métricas de reproducciones, racha, bucles, saltos,
tiempos y mes principal del intervalo.
