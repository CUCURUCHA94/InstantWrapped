# Decisiones de la versión 1.6

## Confirmado

- Los días usan `Europe/Madrid` por defecto. Las fechas sin zona se interpretan
  como `UTC`. Ambas opciones son configurables con `IW_ZONA` e
  `IW_ZONA_ORIGEN` o mediante `--zona` y `--zona-origen`.
- El rol previsto es `takechi_reader` y la base indicada es `takechi_iw`.
  La red de estadísticas indicada es `takechi_net`. Los nombres están
  configurados en los ejemplos de entorno. El rol y sus permisos efectivos
  deben existir en PostgreSQL.
- El propietario autoriza la lectura pública de los datos del historial
  extendido, incluidos horarios, país, plataforma y marcas de incógnito.
  Se excluyen direcciones IP, contraseñas, tokens, credenciales y datos de
  acceso a otras bases. La publicación y el visor completo corresponden a
  la versión 1.7. La API actual ofrece estadísticas y detalles, no una descarga
  completa de los eventos originales.
- Se autoriza la autenticación entre servicios. Los visitantes de la vista
  pública no necesitan iniciar sesión. La configuración local usa tokens
  independientes para salud, la pasarela pública y el proxy privado.

## Pendiente en el entorno de despliegue

Configurar los mismos valores privados en el servidor y arrancar la API con
el Compose privado y TakeChi con la pasarela pública. Comprobar que
`takechi_reader` puede leer las tablas necesarias, carece de permisos de
escritura y que el puerto de la API no está publicado. Verificar una consulta
pública y el rechazo de una petición directa sin token. No se ha modificado
ninguna base de datos ni se ha iniciado un despliegue.
