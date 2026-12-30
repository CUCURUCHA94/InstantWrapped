@echo off
setlocal
set "COMPOSE_PROFILES=miniweb"
pushd "%~dp0" || exit /b 1
if /i "%~1"=="ayuda" goto ayuda
if /i "%~1"=="parar" goto parar
if /i "%~1"=="estado" goto estado
set "SECCION="
if /i "%~1"=="exportar" set "SECCION=#exportar"
if not defined SECCION if not "%~1"=="" if /i not "%~1"=="abrir" if /i not "%~1"=="actualizar" goto ayuda
if not exist ".env" (
  echo Falta .env. Sigue la primera instalacion de docs\INSTALACION.md.
  goto fallo
)
docker compose version >nul 2>&1
if errorlevel 1 (
  echo Necesitas Docker Desktop con Docker Compose.
  goto fallo
)
docker compose config --quiet
if errorlevel 1 goto fallo
set "ACCESO_LOCAL="
for /f "tokens=1,* delims==" %%A in ('docker compose config --environment ^| findstr /b /c:"IW_MINIWEB_LOCAL="') do set "ACCESO_LOCAL=%%B"
if /i not "%ACCESO_LOCAL%"=="true" (
  echo En .env cambia IW_MINIWEB_LOCAL a true y guarda el archivo.
  goto fallo
)
docker info --format "{{.ServerVersion}}" >nul
if errorlevel 1 (
  echo No se puede acceder al motor de Docker. Abre Docker Desktop y espera a que inicie.
  echo Si ya esta activo, comprueba los permisos con docker info.
  goto fallo
)
echo Preparando la miniweb local...
docker compose up -d --build --wait --wait-timeout 90 miniweb
if errorlevel 1 (
  echo Comprueba que Docker Desktop y PostgreSQL esten activos y revisa .env.
  goto fallo
)
if /i "%~1"=="actualizar" (
  echo Procesando el historial y actualizando el informe...
  docker compose exec -T miniweb iw procesar ejecutar --panel
  if errorlevel 1 goto fallo
)
for /f "tokens=1,2 delims=:" %%A in ('docker compose port miniweb 8000') do if "%%A"=="127.0.0.1" if not "%%B"=="" (
  echo Abriendo http://127.0.0.1:%%B/miniweb/%SECCION%
  start "" "http://127.0.0.1:%%B/miniweb/%SECCION%"
  goto fin
)
echo No se pudo obtener la direccion local. Revisa el puerto con docker compose port miniweb 8000.
goto fallo

:estado
docker compose ps miniweb
if errorlevel 1 goto fallo
docker compose exec -T miniweb iw panel estado
if errorlevel 1 goto fallo
goto fin

:parar
docker compose stop miniweb
if errorlevel 1 goto fallo
goto fin

:ayuda
echo miniweb.cmd             Compila y abre la miniweb local.
echo miniweb.cmd exportar    Abre directamente la descarga de Tu Wrapped.
echo miniweb.cmd actualizar  Importa los JSON de data\entrante, actualiza el panel y abre la web.
echo miniweb.cmd estado      Muestra el estado del servicio y del panel.
echo miniweb.cmd parar       Detiene la miniweb.
:fin
popd
exit /b 0

:fallo
echo Consulta docs\INSTALACION.md para revisar la configuracion.
if /i "%~1"=="" pause
popd
exit /b 1
