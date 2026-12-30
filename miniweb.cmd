@echo off
setlocal
set "COMPOSE_PROFILES=miniweb"
pushd "%~dp0" || exit /b 1
if /i "%~1"=="ayuda" goto ayuda
if /i "%~1"=="parar" goto parar
if /i "%~1"=="estado" goto estado
if not "%~1"=="" if /i not "%~1"=="actualizar" goto ayuda
if not exist ".env" (
  echo Falta .env. Sigue la primera instalacion de docs\INSTALACION.md.
  goto fallo
)
docker compose version >nul 2>&1
if errorlevel 1 (
  echo Necesitas Docker Desktop con Docker Compose.
  goto fallo
)
docker compose config --environment | findstr /i /x "IW_MINIWEB_LOCAL=true" >nul
if errorlevel 1 (
  echo Revisa .env. Para usar la miniweb local configura IW_MINIWEB_LOCAL=true.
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
for /f "delims=" %%P in ('docker compose port miniweb 8000 ^| findstr /r /x "127[.]0[.]0[.]1:[0-9][0-9]*"') do (
  echo Abriendo http://%%P/miniweb/
  start "" "http://%%P/miniweb/"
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
