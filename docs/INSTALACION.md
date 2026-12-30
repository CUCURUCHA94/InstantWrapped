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

Para compilar los archivos estáticos fuera de Docker, instala Node.js 20 o
posterior y ejecuta desde `src/frontend/miniweb/`:

```powershell
npm install
npm run build
```

El resultado queda en `src/frontend/miniweb/dist/`; FastAPI lo sirve bajo `/miniweb/`. Para
compilar la misma web dentro de la imagen y levantar el perfil local, añade a
`.env`:

```dotenv
IW_MINIWEB_LOCAL=true
IW_MINIWEB_PANEL_WEB=true
IW_MINIWEB_PORT=8001
```

Después ejecuta desde la raíz de InstantWrapped:

```powershell
docker compose config --quiet
docker compose --profile miniweb up -d --build miniweb
```

Abre [http://127.0.0.1:8001/miniweb/](http://127.0.0.1:8001/miniweb/). El perfil
usa el `DB_*` y la carpeta `data/` ya configurados, y escucha solo en el equipo
local. `IW_MINIWEB_LOCAL=true` desactiva la autenticación únicamente dentro de
ese servicio para que el navegador no necesite ni reciba un token. No actives
esta opción para publicar la API en una red ni cambies el puerto enlazado a
`127.0.0.1`. El servicio `api` normal conserva su autenticación configurada y
el perfil `web` existente de TakeChi no cambia. Si otra API ya ocupa el puerto
8001, elige otro `IW_MINIWEB_PORT` local.

La miniweb y [TakeChi local](../README.md#desarrollo-local) comparten
`data/panel/musica-v1.json`. Para actualizar el informe, ejecuta

```powershell
docker compose exec miniweb python -m src.backend.cli procesar ejecutar --panel
```

En **Exportar perfil** selecciona Básico, Social o Completo y pulsa
**Descargar Tu Wrapped (.json)**. La instancia local genera el archivo a partir
de la publicación procesada y el navegador lo guarda según sus ajustes de
descarga. El límite es de 128 MiB. Básico viene seleccionado y excluye las
fechas de escucha. Completo contiene cada reproducción con fecha y hora.
La miniweb excluye las escuchas de incógnito en todos los niveles.

**Abrir Tu Wrapped** abre la web de TakeChi sin transferir el JSON. Arrástralo
allí para ver el informe detallado y descargar imágenes. El informe se elimina
al salir de la sección o recargar. Los archivos descargados siguen en el equipo.

Para detener el perfil ejecuta `docker compose --profile miniweb stop miniweb`.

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
