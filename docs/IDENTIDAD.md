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

### Qué mide cada rasgo

| Rasgo | Cálculo sobre las escuchas válidas |
| --- | --- |
| Exploración | Porcentaje de artistas del periodo que aparecen por primera vez en tu historial durante ese intervalo. |
| Fidelidad | Proporción del peso de escucha que concentra el artista principal del ranking. |
| Diversidad | Uno menos la suma de las cuotas de cada artista al cuadrado. Aumenta al repartir la escucha entre más artistas y se puede medir sin géneros. |
| Nostalgia | Porcentaje de escuchas de canciones cuya primera escucha válida ocurrió al menos 365 días antes de cada reproducción. |
| Constancia | Porcentaje de días observables con al menos una escucha válida. La puntuación de personalidad ajusta este dato por minutos. |
| Repetición | Porcentaje de escuchas válidas que repiten la misma grabación de forma consecutiva, con hasta 60 segundos de pausa. |

En fidelidad y diversidad, una colaboración reparte su peso entre los artistas
acreditados. En nostalgia, cinco escuchas de una canción que ya supera el
umbral suman cinco al numerador. El Calendario marca un reencuentro cuando
han pasado al menos 180 días desde la última escucha válida de esa canción.

## Personalidades musicales

La CLI y Mi Wrapped comparan los seis indicadores con doce combinaciones.
Cada combinación recibe de 0 a 100 puntos de similitud. La puntuación
describe un hábito musical y no representa una probabilidad. El catálogo
es una elección de diseño, sin entrenamiento sobre otros oyentes.

| Personalidad | Exploración | Fidelidad | Diversidad | Nostalgia | Constancia | Repetición |
|---|---:|---:|---:|---:|---:|---:|
| Peso máximo con datos completos | 20 | 20 | 20 | 12 | 8 | 20 |
| Distancia máxima en puntos porcentuales | 80 | 55 | 50 | 65 | 100 | 35 |
| Aventurero | 82 | 8 | 98 | 8 | 75 | 4 |
| Coleccionista | 45 | 28 | 90 | 22 | 65 | 8 |
| Viajero temporal | 58 | 18 | 94 | 44 | 80 | 14 |
| En bucle | 18 | 68 | 46 | 15 | 72 | 48 |
| Guardián de recuerdos | 12 | 45 | 72 | 70 | 85 | 24 |
| Melómano | 46 | 16 | 95 | 10 | 95 | 7 |
| Espíritu libre | 76 | 11 | 96 | 14 | 28 | 1 |
| Primera fila | 25 | 55 | 62 | 18 | 82 | 6 |
| Cazador de himnos | 72 | 22 | 92 | 10 | 62 | 30 |
| Selector | 32 | 34 | 81 | 14 | 43 | 3 |
| Archivista | 18 | 12 | 96 | 65 | 67 | 5 |
| DJ de guardia | 35 | 18 | 94 | 21 | 86 | 28 |

Cada fila de personalidad indica objetivos en porcentaje. Cada eje aporta
`peso × max(0, 1 − |porcentaje observado − objetivo| / distancia máxima)`.
Por ejemplo, 7 % de repetición frente a un objetivo del 14 % aporta
16 de 20 puntos. Se suman los componentes, se redondea a una décima
y se desempata por nombre. Los dos primeros puestos dan el perfil principal
y secundario. El ranking de favoritos por afinidad sigue usando sus propios pesos.

Solo al puntuar, la constancia usa los minutos de escuchas válidas de cada
día, con un máximo de 30. Quince minutos cuentan como medio día. Se divide
la suma de días equivalentes por los días observables. El radar conserva
el porcentaje de días con al menos una escucha válida.

Se necesitan cinco escuchas válidas, tres días activos y créditos de artista.
Exploración requiere 90 días de historial anterior al periodo con al menos
cinco escuchas válidas en tres días. En el perfil histórico se omite porque
no hay un periodo anterior. Nostalgia exige un año de historial al cierre.
Si falta un indicador se excluyen las personalidades que lo requieren
y se reparte su peso entre exploración, fidelidad, diversidad y repetición
cuando estén disponibles. Constancia mantiene 8 puntos y nostalgia, cuando
se puede medir, 12.

El [catálogo](../src/backend/analisis/personalidades.py) define los objetivos,
colores y requisitos. Para actualizar un panel anterior con la nueva fórmula,
ejecuta `python -m src.backend.generar_panel` en el mismo entorno que su API.

## Logros y personalización

La CLI conserva las preferencias y las recompensas equipables en local.
TakeChi muestra los logros y su progreso sin controles para equipar objetos.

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

Hay hitos de canciones, artistas, álbumes, géneros, décadas,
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

Los niveles de géneros y orígenes cuentan valores distintos en escuchas válidas.
Los códigos ISO de país y las entidades equivalentes de Wikidata se agrupan
cuando existe una correspondencia conocida.

| Familia | I | II | III | IV | V | VI | VII | VIII |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Géneros | 1 | 10 | 35 | 75 | 110 | 150 | 200 | 250 |
| Orígenes | 1 | 5 | 10 | 20 | 30 | 45 | 60 | 80 |

Si cambia el umbral de un nivel de estas familias, se recalcula con el
historial disponible. Una evidencia anterior puede adelantar la fecha del logro.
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
por semana. El aniversario corresponde a la primera escucha válida registrada
de la canción elegida. Puede ser posterior al inicio de tu historial.

En TakeChi, la cápsula muestra un solo recuerdo por fecha. Prioriza récords,
logros ya conseguidos y curiosidades como un reencuentro tras al menos un año.
Después considera aniversarios, descubrimientos de canciones, artistas o álbumes,
otros reencuentros y rachas en curso. Los empates se resuelven de forma estable
por fecha. Si faltan hitos, se indica la fecha real del recuerdo anterior.
El selector no cambia los filtros del resumen ni el año del perfil.

### Tarjetas PNG de TakeChi

En **Mi Wrapped → Perfil**, el año seleccionado determina el periodo de la
imagen de 1080 × 1920 píxeles. **Mi año** y **Resumen completo** usan los
tops por reproducciones de `/analisis/temporal`. El tiempo desempata cuando
coincide el número de reproducciones. **Identidad musical** usa el perfil y
los seis rasgos. El navegador genera el PNG localmente.

### Cartas JSON de la CLI

```powershell
python -m src.backend.cli identidad compartir
python -m src.backend.cli identidad compartir --anio 2024 --nivel basico
python -m src.backend.cli identidad compartir --nivel completo --incluir-declarados
```

La salida JSON de una carta se imprime localmente. El nivel social es el predeterminado.
El básico contiene el arquetipo y la personalización. El social añade nombres de
favoritos calculados por [afinidad](PERSONALES.md#bloques). El completo añade indicadores y evidencia agregada. Los
favoritos declarados solo se incluyen con `--incluir-declarados`. Ningún nivel
incluye identificadores, eventos de escucha ni fechas individuales. Revisa los
nombres y la personalización antes de compartir la carta. Ningún comando la envía.

## Pruebas

```powershell
python -m pytest -q test/test_identidad.py
python -m pytest -q
```
