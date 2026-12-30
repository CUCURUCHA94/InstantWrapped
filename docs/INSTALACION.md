# Primera instalación y mantenimiento

InstantWrapped requiere **una base PostgreSQL ya preparada**. Este repositorio
no instala el servidor, no crea la base ni aplica migraciones al arrancar. Si
todavía no tienes PostgreSQL, elige tu sistema en la
[página oficial de descargas](https://www.postgresql.org/download/) y sigue
las instrucciones de esa plataforma. Esta guía empieza cuando el servidor ya
está en marcha.

Para crear la base y el rol puedes consultar la documentación oficial de
[`CREATE DATABASE`](https://www.postgresql.org/docs/current/sql-createdatabase.html),
[`CREATE ROLE`](https://www.postgresql.org/docs/current/sql-createrole.html) y
[`GRANT`](https://www.postgresql.org/docs/current/sql-grant.html). Para la
primera inicialización, el rol configurado en `DB_USER` debe poder crear los
esquemas y objetos de InstantWrapped dentro de la base elegida. También debe
tener los permisos de escritura que necesitan la importación y el procesamiento.
Un rol de solo lectura sirve para la API de un servidor ya preparado; no sirve
para inicializar ni procesar el historial. En ese despliegue usa una conexión
de procesamiento con permisos de escritura y sigue la
[guía de API privada](API_PRIVADA.md).

## Conectar Compose con PostgreSQL

Prepara en PostgreSQL el nombre de la base, el usuario y la contraseña. Desde
la carpeta de InstantWrapped, copia `.env.example` a `.env` y completa
`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` y `DB_PASSWORD`.

El host debe ser accesible **desde el contenedor `api`**:

- PostgreSQL está en otra pila Docker: conecta ambas pilas a una red Docker
  compartida. Pon en `DB_HOST` el nombre del servicio PostgreSQL y en
  `DB_PORT` su puerto interno. Configura `IW_DB_NETWORK` con el nombre de esa
  red y conserva `IW_DB_EXTERNA=true`.
- PostgreSQL está instalado directamente en el mismo equipo: usa
  `DB_HOST=host.docker.internal`, el puerto que publica PostgreSQL,
  `IW_DB_EXTERNA=false` y un nombre de red libre en `IW_DB_NETWORK`.
- PostgreSQL está en otro servidor: usa su nombre o dirección y puerto, y
  verifica que el servidor, el firewall y las reglas de acceso acepten la
  conexión desde Docker. La red de Compose también debe poder salir a ese
  servidor.

Dentro de `api`, `localhost` apunta al contenedor de InstantWrapped, no al
equipo ni al servidor PostgreSQL. Revisa los valores con la configuración de
Compose antes de iniciar la API:

```powershell
docker compose config --quiet
docker compose up -d --build --wait api
docker compose exec api python -m src.backend.cli --version
docker compose exec api python -c "from config.settings import settings as s; print(s.DB_HOST, s.DB_PORT, s.DB_NAME, s.DB_USER)"
```

El último comando muestra el destino sin imprimir la contraseña. No compartas
la salida completa de `docker compose config`: puede contener secretos.

## Preparar una base vacía

Configura primero los tokens de API según la sección
[Primera instalación con Docker](API_PRIVADA.md#primera-instalación-con-docker).
Después, solo si `DB_NAME` identifica una base nueva y vacía, inicializa sus
esquemas:

```powershell
docker compose exec api python -m src.backend.cli init-db
```

No ejecutes `init-db` como sustituto de las migraciones de una instalación
existente. Para actualizar una base que ya tenía las migraciones 0 a 7, haz
primero una copia de seguridad y aplica las migraciones locales:

```powershell
docker compose exec api python -m src.backend.cli procesar preparar
```

Compose no inicializa PostgreSQL ni ejecuta estos comandos por su cuenta.

## Importar el historial y abrir Mi Wrapped

Coloca los archivos JSON de música de un solo propietario directamente en
`data/entrante/`. No hace falta importar el archivo de imagen de Spotify ni
otros datos que no sean JSON de música. Espera diez segundos desde que termine
la copia y ejecuta:

```powershell
docker compose exec api python -m src.backend.cli procesar ejecutar --panel
docker compose exec api python -m src.backend.cli procesar estado
docker compose exec api python -m src.backend.cli panel estado
```

La primera orden importa, transforma, publica y mueve los JSON aceptados a
`data/procesado`. También actualiza Mi Wrapped. `--sin-mover` conserva los
originales en `data/entrante`.

Para servir TakeChi con el perfil opcional `web`, define `IW_TAKECHI_DIR` e
`INSTANTWRAPPED_PRIVATE_TOKEN`, y revisa `IW_PANEL_WEB` y los permisos de la
API. El panel contiene estadísticas personales: activa su lectura solo para
clientes a los que hayas decidido mostrárselas. Consulta la
[configuración privada de la API](API_PRIVADA.md).

## Miniweb local de referencia

La miniweb incluye Resumen, Tendencias, Logros y Exportar perfil. Usa el panel
generado y las rutas de análisis existentes. TakeChi conserva la interfaz
completa de **Explorar datos**; la miniweb no ofrece calendario, fichas ni
exploración avanzada. No necesita el repositorio de TakeChi.

Con PostgreSQL y el historial configurados, ajusta estas líneas en `.env` una vez.

```dotenv
IW_MINIWEB_LOCAL=true
IW_MINIWEB_PANEL_WEB=true
IW_MINIWEB_PORT=8001
```

### Panel de Windows

Con Python 3 y Tk instalados, haz doble clic en **InstantWrapped.pyw** en la raíz.
Los controles funcionan en tu PC. Cerrar la ventana deja activos los servicios.

| Quiero… | Qué pulsar |
| --- | --- |
| Ver la miniweb con el código local | **Abrir miniweb** |
| Conseguir el archivo para Tu Wrapped | **Exportar perfil** y después **Descargar Tu Wrapped (.json)** |
| Añadir escuchas | **Carpeta de entrada**, copiar los JSON de música de una sola cuenta, esperar diez segundos y pulsar **Importar historial**. Los aceptados se mueven a `data/procesado/`. |
| Ver la web completa | **Abrir demo** y luego **Explorar datos** |
| Comprobar qué código tengo en el PC | **Ver versiones** muestra la etiqueta, el commit y si hay cambios locales en los archivos de Git. |
| Ver los cambios que ya están en estas carpetas | **Aplicar cambios** reconstruye la API y reinicia Astro. Conserva el historial. |
| Revisar un informe desactualizado | **Actualizar Mi Wrapped** lo genera si hace falta. Después pulsa **Actualizar** en la web. |
| Traer código publicado en Git | **Traer TakeChi** o **Traer InstantWrapped** consulta la misma rama en `origin`. Requiere la copia limpia y solo admite avance directo. Después aplica los cambios. |
| Cerrar servicios | **Detener web** detiene Astro, incluida una sesión iniciada por terminal. **Detener miniweb** para su contenedor. La API sigue en Docker Desktop. |

Los botones de TakeChi aparecen cuando existe la carpeta hermana `TakeChi`.
Necesitas las dependencias de la web y los dos archivos `.env` preparados igual
que para `npm run dev:local`. Los botones de Git solo aparecen en copias con Git.
Ninguna de estas acciones sube el historial o publica la web en el servidor.

### Miniweb sin el panel de Windows

En Windows también puedes hacer doble clic en `miniweb.cmd` dentro de InstantWrapped.
Compila la versión local, espera a que el servicio esté listo y abre el
navegador en el puerto configurado. También funciona desde PowerShell.

| Tarea | Comando en PowerShell |
| --- | --- |
| Abrir o aplicar cambios de código | `.\miniweb.cmd` |
| Ir directamente a la descarga de Tu Wrapped | `.\miniweb.cmd exportar` |
| Importar archivos y actualizar el informe | `.\miniweb.cmd actualizar` |
| Consultar el estado del informe | `.\miniweb.cmd estado` |
| Detener solo la miniweb | `.\miniweb.cmd parar` |

La acción `actualizar` procesa los JSON de `data/entrante` y mueve los
aceptados a `data/procesado`. Para ver cambios de interfaz basta con abrir.

**Otros sistemas**. Desde la raíz de InstantWrapped ejecuta

```sh
docker compose up -d --build --wait miniweb
```

Abre [http://127.0.0.1:8001/miniweb/](http://127.0.0.1:8001/miniweb/). El perfil
usa el `DB_*` y la carpeta `data/` ya configurados, y escucha solo en el equipo
local. `IW_MINIWEB_LOCAL=true` desactiva la autenticación únicamente dentro de
ese servicio para que el navegador no necesite ni reciba un token. Compose
convierte esa opción en `IW_SERVICIO_MINIWEB` solo en el contenedor de la miniweb.
Deja esa variable interna fuera de tu `.env`. La miniweb se abre con
`127.0.0.1` o `localhost` y solo admite consultas desde su propio origen en el navegador. No actives
esta opción para publicar la API en una red ni cambies el puerto enlazado a
`127.0.0.1`. El servicio `api` normal conserva su autenticación configurada y
el perfil `web` existente de TakeChi no cambia. Si otra API ya ocupa el puerto
8001, elige otro `IW_MINIWEB_PORT` local.

La miniweb y [TakeChi local](../README.md#desarrollo-local) comparten
`data/panel/musica-v1.json`. Para actualizar el informe, ejecuta

```powershell
docker compose exec miniweb iw procesar ejecutar --panel
```

En **Exportar perfil** pulsa **Descargar Tu Wrapped (.json)**. El navegador
guarda `tu-wrapped.json` en la carpeta de descargas que hayas elegido.
El archivo incluye nombres musicales y estadísticas agregadas. Quedan fuera
el detalle de cada reproducción, las escuchas de incógnito y los logros privados.

**Abrir Tu Wrapped** abre [TakeChi](https://takechi.duckdns.org/instantwrapped/#instantwrapped-tu-wrapped) sin transferir el JSON. Arrástralo allí para
consultar el informe y descargar las tarjetas PNG. Al salir de la sección o
recargar se borra el informe. Los archivos descargados siguen en tu equipo.
Si superas los 128 MiB, [exporta un periodo más corto](PROCESAMIENTO.md#panel-o-archivo-portátil).

Para detener la miniweb ejecuta `docker compose stop miniweb`.
La descarga se inicia al pulsar el botón. El acceso directo abre la sección sin consultar el panel.
Si la web pública aún no está disponible, puedes abrir el mismo archivo en
[TakeChi local](http://127.0.0.1:4321/instantwrapped/#instantwrapped-tu-wrapped) con TakeChi en marcha.

Para desarrollo sin Docker, ejecuta `npm install` y `npm run build` desde
`src/frontend/miniweb/` con Node.js 20 o posterior. FastAPI sirve el resultado
de `src/frontend/miniweb/dist/` bajo `/miniweb/`.

## Respaldo y restauración

La base PostgreSQL es la copia principal del historial y las estadísticas.
Guarda también `data/` para conservar los JSON originales/procesados, archivos
de identidad, cachés y exportaciones que no estén en la base. Guarda `.env`
por separado en un lugar privado; contiene contraseñas y tokens. `logs/` no es
necesario para reconstruir las estadísticas.

Ejecuta `pg_dump` desde un equipo que pueda conectarse a PostgreSQL y tenga las
herramientas cliente instaladas. Sustituye los valores entre `< >` por los de
tu `.env`; `pg_dump` te pedirá la contraseña:

```text
pg_dump -Fc --no-owner --no-acl -h <DB_HOST> -p <DB_PORT> -U <DB_USER> -d <DB_NAME> -f instantwrapped.dump
```

Conserva el `.dump`, una copia de `data/` y la configuración privada. La
[documentación de PostgreSQL sobre respaldos](https://www.postgresql.org/docs/current/backup.html)
describe otros formatos y respaldos de todo el servidor.

Para restaurar en otra base, prepara PostgreSQL, crea un usuario y una base
vacía, restaura el archivo con ese usuario y recupera `data/` y `.env`:

```text
pg_restore --no-owner --no-acl -h <DB_HOST> -p <DB_PORT> -U <DB_USER> -d <DB_NAME_VACIA> instantwrapped.dump
```

`pg_dump` respalda una base, no las cuentas globales del servidor. Crea antes
el rol de destino y usa una base vacía. La guía oficial explica
[restauración de volcados SQL](https://www.postgresql.org/docs/current/backup-dump.html).
Tras restaurar, inicia la API con el `.env` correspondiente y comprueba:

```powershell
docker compose up -d --build --wait api
docker compose exec api python -m src.backend.cli procesar estado
docker compose exec api python -m src.backend.cli panel estado
```

El archivo `data/panel/musica-v1.json` puede regenerarse con
`procesar ejecutar --panel` cuando la base restaurada sea la fuente que la API
debe usar.

## Alcance de privacidad

Cada base corresponde a un propietario. La API y Mi Wrapped no separan los
datos de varias personas, y la web no permite subir historiales. No publiques
una instancia compartida con historiales de usuarios distintos. El propietario
debe controlar el acceso a PostgreSQL, al `.env`, a `data/` y a los clientes
autorizados de la API.
