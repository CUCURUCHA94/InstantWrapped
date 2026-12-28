# Identidad musical

La identidad se calcula localmente sobre las [escuchas válidas](PERSONALES.md).
La CLI conserva los cortes históricos, las ediciones y la personalización local.
No requiere Spotify Premium ni consultas externas. La CLI utiliza PostgreSQL en
modo de lectura y mantiene las preferencias y recompensas en un archivo privado.

## Consultas

```powershell
python -m src.backend.cli identidad perfil
python -m src.backend.cli identidad perfil --anio 2026
python -m src.backend.cli identidad perfil --fecha 2026-06-30
python -m src.backend.cli identidad logros
python -m src.backend.cli identidad capsula --fecha 2026-02-28
python -m src.backend.cli identidad calendario --anio 2026
```

Ejecuta cada comando en su propia línea de PowerShell. El 29 de febrero solo
existe en años bisiestos y la fecha de consulta no puede ser futura.

`--fecha` fija el último día visible. El perfil anual termina el 31 de diciembre
o en la fecha de corte si el año sigue en curso. Los perfiles comparan el año
anterior hasta el mismo día y mes, o dos ventanas consecutivas de 365 días en
el perfil general. Los cambios se omiten cuando falta muestra suficiente.
Las consultas históricas excluyen escuchas y preferencias posteriores al corte.
El catálogo refleja los metadatos vigentes al consultar y carece de versiones
históricas de esos metadatos. La zona predeterminada es `Europe/Madrid`.
Se puede cambiar con `--zona` y fijar la zona de marcas sin desplazamiento
mediante `--zona-origen`. Conviene conservar ambas al comparar resultados.

Exploración mide la proporción de artistas descubiertos durante el periodo.
Fidelidad mide el peso del artista más escuchado. Diversidad usa la distribución
proporcional de artistas. Nostalgia mide las escuchas de canciones conocidas
desde hace al menos 365 días. Constancia divide días activos entre días
observables y repetición usa los bucles de 1.4. Los arquetipos se ordenan por
estos indicadores y requieren cinco escuchas válidas en tres días distintos.
Los favoritos calculados usan la estimación de 1.4. Los declarados son una
lista independiente elegida por el propietario.

## Logros y personalización

```powershell
python -m src.backend.cli identidad actualizar
python -m src.backend.cli identidad personalizacion
python -m src.backend.cli identidad equipar --ranura avatar --opcion corchea
python -m src.backend.cli identidad declarar --tipo artistas --valor "Artista A" --valor "Artista B"
python -m src.backend.cli identidad declarar --tipo artistas --vaciar
```

`actualizar` guarda los logros encontrados y sus recompensas. El manifiesto de
ediciones es opcional y sigue el formato de [PERSONALES.md](PERSONALES.md).
Si dispones de un manifiesto propio, añade `--ediciones ruta/al/archivo.json`.
Los logros de álbum solo cuentan lanzamientos clasificados como `album` en Spotify.
El logro de álbum completo exige una lista completa de grabaciones distintas y
escuchas válidas vinculadas a esa edición. Las listas incompletas no lo conceden.
Los logros normales muestran progreso, los secretos muestran pistas y los
ultrasecretos aparecen al desbloquearse. Estos últimos quedan fuera del total
de la colección. Las fechas corresponden a la evidencia observada.

La colección de la versión 1.4.1 contiene 64 logros, incluidos dos
ultrasecretos. Hay hitos de canciones, artistas, álbumes, géneros, décadas,
orígenes y colaboraciones. También se reconocen días y meses activos, rachas,
sesiones con canciones distintas, reencuentros y escuchas en determinadas
franjas horarias. Los reencuentros requieren al menos 180 días entre
escuchas válidas de una canción. Los días se calculan en la zona elegida.

Las horas se suman sobre escuchas válidas. Cada escucha se limita a la
duración conocida de la canción, o a 30 minutos si se desconoce.
Una canción o artista solo suma un día por fecha local. Los álbumes completos
requieren una lista completa y grabaciones distintas de la misma edición.
La consulta `logros` calcula la colección sin escribir. Ejecuta `actualizar`
para guardar los nuevos premios y poder equiparlos.

Las recompensas concedidas se conservan al actualizar el catálogo o importar
historial anterior. Una evidencia anterior puede adelantar la fecha del logro.
Los datos regenerables se calculan de nuevo en cada consulta. Las preferencias
fechadas y recompensas se guardan por separado en
`data/identidad/propietario.json`. `--archivo` permite elegir otra ruta.
Solo `actualizar`, `equipar` y `declarar` escriben ese archivo. Una lectura
corrupta o un cambio concurrente impiden sobrescribirlo. Conserva una copia
privada del archivo para poder recuperarlo si se daña. El archivo no está cifrado.

## Logros locales avanzados

El catálogo opcional se guarda en `config/logros_privados.json` y Git lo ignora.
Sus logros permanecen ocultos hasta desbloquearse. Los ultrasecretos quedan
además fuera del total de la colección. `logros` y `actualizar` incorporan el
catálogo cuando el archivo está presente. Conserva una copia privada si cambias
de equipo.

El archivo contiene un objeto con `formato` igual a 1 y una lista `logros`.
Cada entrada declara `id`, `titulo`, `clase`, `metrica`, `periodo`, `unidad`,
`meta` y `recompensas`. La unidad `periodos` requiere también `umbral`.
La clase `secreto` requiere una `pista`. Las entradas se ocultan por defecto.
Para mostrar una entrada pendiente se puede indicar `oculto` con valor
`false`. Los ultrasecretos siempre se ocultan hasta desbloquearse.

Los periodos admitidos son `dia`, `sesion`, `mes`, `anio` e `historial`.
Las métricas disponibles se definen en
[identidad_logros.py](../src/backend/analisis/identidad_logros.py).
Las métricas históricas de rachas, ausencias y días por identidad requieren
`historial`. Los cálculos avanzados descartan intervalos solapados y duraciones
anómalas. Cada escucha se atribuye al día local de su final.

Git ignora el archivo local y sus reglas no se distribuyen con el repositorio.
Cualquier persona con acceso al archivo puede leerlo o modificarlo. Para impedir
manipulaciones entre usuarios haría falta una evaluación en un servicio fiable.

## Recuerdos y cartas

El calendario resume días y meses observados. La cápsula elige recuerdos de forma
determinista entre aniversarios, retornos, récords y cambios de artista en ventanas
de 30 días con muestra suficiente. El 29 de febrero se recuerda el 28 en años no
bisiestos. Si solo existe un recuerdo antiguo, se muestra como máximo una vez
por semana.

```powershell
python -m src.backend.cli identidad compartir
python -m src.backend.cli identidad compartir --anio 2024 --nivel basico
python -m src.backend.cli identidad compartir --nivel completo --incluir-declarados
```

La salida JSON de una carta se imprime localmente. El nivel social es el predeterminado.
El básico contiene el arquetipo y la personalización. El social añade nombres de
favoritos calculados. El completo añade indicadores y evidencia agregada. Los
favoritos declarados solo se incluyen con `--incluir-declarados`. Ningún nivel
incluye identificadores, eventos de escucha ni fechas individuales. Revisa los
nombres y la personalización antes de compartir la carta. Ningún comando la envía.

## Pruebas

```powershell
python -m pytest -q test/test_identidad.py
python -m pytest -q
```
