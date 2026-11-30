# InstantWrapped

InstantWrapped importa historiales de Spotify en PostgreSQL y calcula analiticas
de reproducciones. La API web permite probar en modo de solo lectura los
analisis existentes desde TakeChi.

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

4. Abre `http://localhost:4321/instantwrapped`. La beta consulta la API en
   `http://127.0.0.1:8000`; su documentacion esta en
   `http://127.0.0.1:8000/docs`.

La API escucha por defecto solo en `127.0.0.1:8000` y permite los origenes de
desarrollo de Astro (`localhost:4321` y `127.0.0.1:4321`). Al alojar una
instancia para otras personas, configura `API_HOST`, `API_PORT` y
`API_CORS_ORIGINS` para el origen exacto de su web. No compartas el archivo
`.env`: contiene credenciales de la base de datos. La beta no tiene
autenticacion: CORS no protege el acceso a la API. Si se publica, sus
estadisticas seran visibles para cualquiera que conozca la direccion del
servicio, tal como se ha decidido para esta beta.

Rutas de analisis:

- `GET /api/v1/health`
- `GET /api/v1/analisis/general`
- `GET /api/v1/artistas` y `GET /api/v1/artistas/{id}/estadisticas`
- `GET /api/v1/canciones` y `GET /api/v1/canciones/{id}/estadisticas`

Los catalogos aceptan `buscar`, `limite` y `desplazamiento`; los rankings
aceptan `limite_top`. Los endpoints no permiten importar, modificar ni borrar
datos.
