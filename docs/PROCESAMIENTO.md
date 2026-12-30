# Procesamiento y exportación

Elige primero [la conexión y el modo de ejecución](../README.md#qué-instalación-elegir).
Los ejemplos usan el servicio `api` del Compose normal con un rol que puede
escribir en la base de procesamiento. Para Python directo omite `docker compose exec api`
y cambia `/app/data/` por `./data/`. Comprueba qué base utiliza cada entorno.

## Historial de un propietario

En una base vacía, `init-db` crea los esquemas. Para una instalación anterior
con las migraciones 0 a 7 ya aplicadas, haz una copia de seguridad antes de
ejecutar `docker compose exec api python -m src.backend.cli procesar preparar`.
Se aplican las migraciones 8 a 11 sobre los esquemas anteriores, incluidos
los de catálogo. Arrancar Compose no las ejecuta.

La migración 11 crea `analisis.v_reproduccion_efectiva` y la vista materializada
`analisis.reparto_tiempo`. Conserva los eventos originales. Limita la duración
al dato de pista verificado de Spotify o a la duración inequívoca de la grabación
vinculada en MusicBrainz. Sin referencia disponible usa la duración registrada.
Cada intervalo simultáneo se divide por igual entre sus reproducciones activas.
Los milisegundos se redondean sobre el acumulado para conservar el tiempo total.
La validez y las pausas se calculan antes del reparto.

La publicación de nuevos eventos actualiza el reparto. Tras enriquecer la
duración de pistas existentes, ejecuta `python -m src.backend.cli procesar preparar`
para actualizar las vistas y regenera el panel. El rol de consulta necesita
lectura de `analisis.v_reproduccion_efectiva`. Calidad conserva el tiempo original.

```powershell
docker compose exec api python -m src.backend.cli procesar ejecutar --panel
docker compose exec api python -m src.backend.cli procesar estado
docker compose exec api python -m src.backend.cli procesar resumen --desde 2026-01-01 --hasta 2026-01-31
```

`procesar ejecutar` lee archivos JSON de música de hasta 256 MiB en
`data/entrante`, sin subdirectorios. Espera al menos diez segundos tras
copiarlos y mueve los archivos publicados a `data/procesado`. Revisa los
contadores de archivos inválidos o inestables. La repetición de una carga ya
publicada no duplica eventos. Usa `--sin-mover` para conservar los originales
en entrada.

Para observar la entrada usa `procesar vigilar --intervalo 30`; también mueve
los archivos publicados. Para detener la vigilancia pulsa Ctrl+C. Las zonas
proceden de `IW_ZONA` e `IW_ZONA_ORIGEN`. Si cambias esos valores, revisa las
fechas y reconstruye los datos derivados con `procesar ejecutar --reconstruir`.

## Panel o archivo portátil

- `procesar ejecutar --panel` actualiza el informe en
  `data/panel/musica-v1.json` cuando cambian los datos o la copia queda obsoleta.
  [TakeChi local](../README.md#desarrollo-local) usa el mismo informe.
  `panel estado` permite comprobar su vigencia. La API verifica la base, los
  totales y el catálogo. Consulta [Mi Wrapped](API_PRIVADA.md#mi-wrapped).
- `exportar` requiere una publicación de `procesar ejecutar` sin correcciones
  pendientes. La salida debe ser un archivo nuevo en una carpeta existente.

```powershell
docker compose exec api iw exportar
```

La primera opción para descargar **Tu Wrapped** es **Exportar perfil** en la
[miniweb](INSTALACION.md#miniweb-local-de-referencia). El comando anterior
crea el mismo JSON con fecha y hora de generación en el nombre dentro de
`data/`. Si solo ejecutas la miniweb sustituye `api` por `miniweb`.
Puedes indicar `--salida /app/data/resumen.json` para elegir un nombre,
`--vista-previa` para inspeccionarlo sin guardarlo o acotar la selección con
`--desde` y `--hasta` (AAAA-MM-DD, ambos inclusive). `--ediciones` permite
aportar el manifiesto local para los logros de álbumes completos.

La exportación v3 es única. En scripts anteriores, elimina `--nivel`,
`--incluir-plataformas`, `--incluir-incognito` y `--incluir-logros-privados`
del comando `exportar`. Las opciones de `identidad compartir` son independientes.
Se incluyen las categorías de plataforma, se excluyen las escuchas de
incógnito y los logros privados. Revisa los nombres musicales antes de compartir.

El catálogo contiene las etiquetas de artistas, canciones y álbumes. Cada
trimestre natural guarda por categoría filas de tres números, en orden de
posición en el catálogo (desde cero), reproducciones y milisegundos. La suma
de trimestres produce el ranking global, las tendencias anuales y los tops
de las tarjetas. Los tres cuentan todas las reproducciones exportadas y desempatan
por tiempo y posición en el catálogo. Las colaboraciones cuentan para cada artista.
El perfil y los logros requieren escuchas válidas. Los meses solo contienen totales y días activos. El día más escuchado
(0 es lunes) y la hora (0 a 23) se obtienen por número de reproducciones en
la zona de la publicación. En caso de empate gana el primero. No se exportan
eventos individuales, direcciones ni identificadores de Spotify.

## Transportar el enriquecimiento

Ejecuta estas órdenes en el origen. El catálogo requiere una carpeta nueva.
El segundo comando indica el nombre del archivo privado de Spotify.

```powershell
docker compose exec api python -m src.backend.cli catalogo exportar --destino /app/data/catalogo-portatil
docker compose exec api python -m src.backend.cli spotify-cache exportar
```

En otra instalación, copia la carpeta completa y el JSONL al directorio
`data` correspondiente. Con el historial del destino ya procesado, sustituye
el nombre de ejemplo por el que obtuviste al exportar. Estas órdenes escriben
en el destino. Si sigues usando la misma base, cambiar de rama no requiere
importar de nuevo.

```powershell
docker compose exec api python -m src.backend.cli spotify-cache importar /app/data/spotify/cache_FECHA_HORA_ID.jsonl
docker compose exec api python -m src.backend.cli catalogo instalar-carpeta /app/data/catalogo-portatil
docker compose exec api python -m src.backend.cli catalogo enriquecer --solo-local
docker compose exec api python -m src.backend.cli procesar ejecutar --panel
```

La caché de Spotify se aplica localmente. El [catálogo abierto](CATALOGO.md)
recalcula los vínculos con las canciones de destino. Si solo tienes una de las
dos exportaciones, ejecuta las órdenes correspondientes. Ninguna sustituye una
copia de seguridad de PostgreSQL. Consulta [respaldo y restauración](INSTALACION.md#respaldo-y-restauración).
