FROM node:20-alpine AS miniweb-build
WORKDIR /miniweb
COPY src/frontend/miniweb/package.json ./
RUN npm install
COPY src/frontend/miniweb/ ./
RUN npm run build

#----| Imagen base ligera para la API
FROM python:3.12-slim

#----| Directorio de trabajo de la aplicación
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

#----| Instalación de dependencias
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

#----| Copia del código necesario para la API
COPY config ./config
COPY src ./src
COPY sql ./sql
COPY --from=miniweb-build /miniweb/dist ./src/frontend/miniweb/dist

#----| Ejecución con un usuario sin privilegios
RUN printf '%s\n' '#!/bin/sh' 'exec python -m src.backend.cli "$@"' > /usr/local/bin/iw \
    && chmod 755 /usr/local/bin/iw \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data/panel /app/logs \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "src.backend.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
