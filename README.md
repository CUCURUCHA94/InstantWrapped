# InstantWrapped

InstantWrapped analiza un historial extendido de Spotify guardado en PostgreSQL.
[TakeChi](docs/API_PRIVADA.md) presenta las estadísticas y Mi Wrapped. La CLI
importa, procesa, exporta y ofrece consultas avanzadas. La versión **1.9.13**
mantiene la API v1 de lectura. Consulta el [historial de cambios](CHANGELOG.md).

**Una base corresponde a un propietario.** Los clientes de la API controlan
permisos de lectura. No separan historiales. Tu Wrapped lee el JSON localmente en el navegador.

## Uso diario en Windows

Con Docker y PostgreSQL preparados, haz doble clic en **InstantWrapped.pyw**.
Necesitas Python 3 con Tk. Puedes abrir la miniweb, importar el historial y
acceder a la descarga de Tu Wrapped. Si también tienes TakeChi instalado en
la carpeta de al lado, **Abrir demo** muestra la web completa y **Aplicar cambios**
reinicia la web con el código que ya tienes. Consulta la [guía de botones](docs/INSTALACION.md#panel-de-windows).

## Abrir Tu Wrapped

Si ya tienes el JSON, arrástralo a [Tu Wrapped en TakeChi](https://takechi.duckdns.org/instantwrapped/#instantwrapped-tu-wrapped).
Si ya tienes el historial procesado, configura `IW_MINIWEB_LOCAL=true` en
`.env`. En Windows abre **miniweb.cmd** con doble clic. En otros sistemas usa
`docker compose up -d --build --wait miniweb` y abre la
[miniweb](http://127.0.0.1:8001/miniweb/).

En Windows, `.\miniweb.cmd exportar` abre directamente **Exportar perfil**.
Pulsa **Descargar Tu Wrapped (.json)**. Abre TakeChi
y arrastra el archivo para ver tus estadísticas y descargar tarjetas.
Consulta la [guía de la miniweb](docs/INSTALACION.md#miniweb-local-de-referencia)
para actualizar el historial o detener el servicio.

## Qué instalación elegir

| Uso | Compose | Host y puerto de PostgreSQL | Base de datos |
| --- | --- | --- | --- |
| API, CLI y web opcional | `docker-compose.yml` | `DB_HOST`, `DB_PORT` | `DB_NAME` |
| Desarrollo con Astro | Base y `docker-compose.local.yml` | `DB_HOST`, `DB_PORT` | `DB_NAME` |
| Servidor de lectura | Solo `docker-compose.private.yml` | `IW_DB_HOST`, `IW_DB_PORT` | `IW_READONLY_DB_NAME` |

Los dos primeros modos usan `DB_USER` y `DB_PASSWORD`. El privado usa
`IW_READONLY_USER` e `IW_READONLY_PASSWORD`. Python directo usa `DB_*`.
Cada equipo conserva su propio `.env`. Cambiar de rama no sincroniza bases,
archivos privados ni paneles. No subas el `.env` ni los datos a Git.

## Inicio rápido con Docker Compose

Necesitas Docker Compose v2 y una base PostgreSQL ya creada y accesible.
InstantWrapped no instala PostgreSQL, crea la base ni ejecuta migraciones al
arrancar. Si aún no tienes PostgreSQL, sigue primero la
[guía oficial de instalación](https://www.postgresql.org/download/) para tu
sistema operativo y después la [guía de primera instalación](docs/INSTALACION.md).

1. Si todavía no hay un `.env`, copia [la plantilla](.env.example).
   En PowerShell ejecuta `if (!(Test-Path .env)) { Copy-Item .env.example .env }`.
2. Prepara la base y el usuario de PostgreSQL siguiendo la
   [guía de instalación](docs/INSTALACION.md). El rol de la primera
   inicialización debe poder crear los esquemas y objetos de InstantWrapped.
3. Elige la conexión. Si PostgreSQL está en otra pila Docker, usa el nombre
   de su servicio como `DB_HOST`, su puerto interno y la red existente
   `IW_DB_NETWORK`. Por defecto se usa `postgres_dbnet`. Para PostgreSQL en
   el propio equipo usa `DB_HOST=host.docker.internal`, el puerto accesible
   desde Docker, `IW_DB_EXTERNA=false` e `IW_DB_NETWORK=instantwrapped_host`
   con un nombre de red libre. Para la CLI nativa en ese equipo, añade
   `PGHOSTADDR=127.0.0.1` al archivo `.env` si usas el mismo puerto publicado. Dentro del contenedor, `localhost` es la API.
4. Completa `DB_NAME`, `DB_USER` y `DB_PASSWORD`. Si ya tenías una instalación,
   revisa `DB_HOST` y `DB_PORT`. Antes Compose imponía `postgres_db:5432`.
5. Configura los [tokens de lectura y salud](docs/API_PRIVADA.md#primera-instalación-con-docker).
   Activa `IW_PANEL_WEB=true` solo si todos los lectores del resumen pueden ver
   tu informe personal. Tras cambiar el entorno, vuelve a ejecutar `up`.

```powershell
docker compose config --quiet
docker compose up -d --build --wait api
docker compose exec api iw --version
docker compose exec api python -c "from config.settings import settings as s; print(s.DB_HOST, s.DB_PORT, s.DB_NAME, s.DB_USER)"
```

En una imagen recompilada, `iw` equivale a `python -m src.backend.cli`.
La última orden muestra el destino sin imprimir la contraseña. Compruébalo
antes de cualquier escritura. La salud comprueba la conexión. Si el usuario de
PostgreSQL solo tiene permiso de lectura, importa en el entorno de procesamiento.

### Preparar datos

**Solo en una base nueva y vacía**, con el rol de inicialización preparado,
ejecuta `docker compose exec api iw init-db`.
En una instalación anterior, revisa las migraciones y haz una copia de seguridad
antes de aplicar las pendientes. `procesar preparar` aplica las migraciones
8 a 11 sobre las anteriores.

Para importar, descomprime el historial extendido y coloca los JSON de música de
un solo propietario directamente en `data/entrante/`. Espera diez segundos
desde la última escritura y ejecuta lo siguiente.

```powershell
docker compose exec api iw procesar ejecutar --panel
docker compose exec api iw procesar estado
docker compose exec api iw panel estado
docker compose exec api iw general --top 5
```

Si tu historial ya está procesado, `procesar ejecutar --panel` comprueba
los cambios y actualiza el archivo `data/panel/musica-v1.json` cuando hace falta.
`panel estado` muestra su vigencia. El mismo comando sirve para una instalación
nueva y para regenerar una copia obsoleta después de cambiar datos o catálogo.

### Abrir la web opcional

Para servir TakeChi con Docker, coloca su repositorio en `../TakeChi` o ajusta
`IW_TAKECHI_DIR`. Usa el token del proxy en `INSTANTWRAPPED_PRIVATE_TOKEN`.

```powershell
docker compose --profile web up -d --build --wait
```

Abre [Mi Wrapped](http://127.0.0.1:4321/instantwrapped/#instantwrapped-beta).
La API y la web se publican en el equipo local. Puedes cambiar los puertos
con `API_PORT` e `IW_PUERTO_WEB`. Si usas Astro en el 4321, elige otro puerto
o usa el modo de desarrollo. Para detener esta instalación ejecuta
`docker compose --profile web down`. Los datos y los registros quedan en
`data/` y `logs/`.

## Desarrollo local

Desde la carpeta de TakeChi, `npm run dev:local` usa el Compose de desarrollo
de la carpeta hermana InstantWrapped y arranca Astro. Requiere la red externa
`IW_DB_NETWORK` y la misma base que la miniweb. El panel se activa
por defecto en este modo y se puede desactivar con `IW_LOCAL_PANEL_WEB=false`.

Para iniciar solo esa API desde InstantWrapped, usa el mismo proyecto y archivos
en todas las órdenes. No ejecutes simultáneamente dos API en el mismo puerto.

```powershell
$iw = @('compose','--env-file','.env','-p','instantwrapped','-f','docker-compose.yml','-f','docker-compose.local.yml')
docker @iw up -d --build --wait api
docker @iw exec api iw procesar ejecutar --panel
docker @iw exec api iw panel estado
```

La API, la miniweb y la CLI comparten `data/panel/musica-v1.json`. Si cambian las fórmulas o las secciones del
informe sin cambiar el historial, usa
`docker @iw exec api python -m src.backend.generar_panel` para regenerar
el informe compartido y pulsa **Actualizar** en TakeChi.
Consulta los [formatos del informe y las tarjetas](docs/IDENTIDAD.md#recuerdos-y-cartas).

También puedes ejecutar la API con Python mediante `python -m pip install -r requirements.txt` y `python -m src.backend.api`. Usa una dirección de PostgreSQL
accesible desde ese proceso. En TakeChi, `npm run dev` usa su proxy configurado
sin iniciar Compose.

## Servidor existente

Sigue la [guía del Compose privado](docs/API_PRIVADA.md#despliegue-con-docker-compose).
El servidor mantiene su propio entorno, su red PostgreSQL y el rol de lectura.
TakeChi se conecta al alias interno `instantwrapped-api:8000` por la red de
estadísticas. El Compose privado no publica ningún puerto.
Para la demo completa de TakeChi configura `IW_PANEL_WEB=true` en la instalación
de lectura del servidor. Cualquiera que visite la demo podrá consultar Mi Wrapped.
Usa el mismo nombre de proyecto que antes. No lances el perfil local `web`
como sustituto del proxy de producción. Revisa las migraciones y permisos antes
de actualizar. Regenera el panel con el mismo origen de datos que valida la API.

## Referencia rápida de la CLI

Añade cada comando a `docker compose exec api python -m src.backend.cli` o a
`python -m src.backend.cli` fuera de Docker. Usa `--help` para ver las opciones.

| Tarea | Comando |
| --- | --- |
| [Instalación, PostgreSQL y copias](docs/INSTALACION.md) | requisitos, primer inicio, respaldo y restauración |
| Resumen y comprobaciones | `general --top 5`, `calidad`, `panel estado` |
| [Importación y archivos portátiles](docs/PROCESAMIENTO.md) | `procesar ejecutar --panel`, `exportar --vista-previa` |
| [Catálogo abierto](docs/CATALOGO.md#exportar-e-importar-el-enriquecimiento-local) | `catalogo exportar`, `catalogo instalar-carpeta`, `catalogo enriquecer --solo-local` |
| Caché privada de Spotify | `spotify-cache exportar`, `spotify-cache importar`, `spotify-estado`, `spotify-reanudar-pausa` |
| [Bloques avanzados](docs/PERSONALES.md) | `personales sesiones`, `personales rankings`, `personales diversidad` |
| [Identidad y preferencias](docs/IDENTIDAD.md) | `identidad perfil`, `identidad actualizar`, `identidad equipar` |

Desde 1.7.3, `buscar`, `artista` y `cancion` se consultan en **Explorar datos**
de TakeChi. Para sustituir `temporal` selecciona un periodo en la web. Los
scripts pueden usar las [rutas GET de la API](docs/API_PRIVADA.md#configuración).
El resumen de consola conserva `--top` y muestra los favoritos por tiempo.
Las consultas avanzadas mantienen sus filtros, archivos privados y resultados JSON.


### Supervisión y diagnóstico local

`python -m src.backend.cli catalogo diagnostico` consulta las colas sin llamar
a proveedores. El diagnóstico distingue los trabajos aplazados de los activos.
Un posible estancamiento indica trabajo vencido sin actividad durante 30 minutos.
Comprueba que el supervisor sigue activo antes de iniciar otro. Los resultados
ambiguos y los errores definitivos requieren revisión. Los negativos de búsqueda
y Wikidata se reconsideran tras 90 días durante la sincronización.

Con el contacto público configurado, usa
`python -m src.backend.cli catalogo enriquecer --supervisar --actualizar-panel`.
El supervisor espera las pausas programadas y termina al agotar el trabajo
habilitado o alcanzar el límite solicitado. Puedes interrumpirlo con Ctrl+C.
La opción `--actualizar-panel` también está disponible en
`python -m src.backend.spotify.enriquecimiento`. Actívala solo en el proceso
administrativo que comparte la configuración de origen y el directorio de
informes con la API. Requiere permisos para refrescar la vista materializada.
El informe anterior se conserva si hay otro generador, el origen difiere o
falla la generación. Comprueba el resultado con
`python -m src.backend.cli panel estado`. No se regenera en consultas web.
