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

#----| Ejecución con un usuario sin privilegios
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "src.backend.api:app", "--host", "0.0.0.0", "--port", "8000"]
