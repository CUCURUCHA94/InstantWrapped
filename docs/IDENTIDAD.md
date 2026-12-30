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
| Exploración | Porcentaje de artistas nuevos entre los que aparecen en tres o más escuchas válidas del periodo. Cada participante en una colaboración suma una aparición. |
| Fidelidad | Cuota conjunta de los cinco artistas más escuchados. Cada escucha reparte su peso entre los artistas acreditados. La intensidad duplica la cuota hasta un máximo del 100 %. |
| Diversidad | Entropía de Shannon de las cuotas de artista dividida por el logaritmo del número de artistas. Un solo artista da cero. La intensidad usa al menos 20 artistas en el denominador. |
| Nostalgia | Escuchas de canciones conocidas desde hace al menos 365 días o recuperadas tras una pausa de al menos 180 días. Si coinciden ambas condiciones, la escucha cuenta una sola vez. |
| Constancia | Proporción de días activos. La intensidad usa días equivalentes según el tiempo efectivo de escucha válida, con un máximo diario de dos horas. |
| Repetición | Porcentaje de escuchas que repiten la misma grabación inmediatamente después de otra válida, con hasta 60 segundos de pausa. La intensidad multiplica el porcentaje por cuatro hasta el 100 %. |

El radar y las tarjetas muestran intensidades. Los desplegables conservan los
valores medidos. Exploración y nostalgia usan el mismo porcentaje en ambas escalas.
Las intensidades se calculan antes de redondear.

## Personalidades musicales

La CLI y Mi Wrapped comparan los seis indicadores con doce combinaciones.
Cada combinación recibe de 0 a 100 puntos de similitud. La puntuación
describe un hábito musical y no representa una probabilidad. El catálogo
es una elección de diseño, sin entrenamiento sobre otros oyentes.

| Personalidad | Exploración | Fidelidad | Diversidad | Nostalgia | Constancia | Repetición |
|---|---:|---:|---:|---:|---:|---:|
| Peso máximo con datos completos | 18 | 15 | 15 | 18 | 16 | 18 |
| Distancia máxima en puntos porcentuales | 100 | 100 | 100 | 100 | 100 | 100 |
| Aventurero | 75 | 25 | 90 | 10 | 75 | 15 |
| Coleccionista | 40 | 75 | 65 | 20 | 65 | 25 |
| Viajero temporal | 55 | 45 | 75 | 50 | 80 | 40 |
| En bucle | 20 | 85 | 40 | 15 | 72 | 100 |
| Guardián de recuerdos | 12 | 88 | 52 | 75 | 85 | 65 |
| Melómano | 45 | 40 | 85 | 10 | 95 | 25 |
| Espíritu libre | 70 | 30 | 85 | 15 | 28 | 5 |
| Primera fila | 20 | 100 | 35 | 20 | 82 | 10 |
| Cazador de himnos | 70 | 55 | 70 | 10 | 62 | 90 |
| Selector | 32 | 65 | 60 | 15 | 43 | 12 |
| Archivista | 18 | 30 | 85 | 70 | 67 | 15 |
| DJ de guardia | 35 | 55 | 75 | 20 | 86 | 80 |

Cada fila indica objetivos de intensidad. Cada eje aporta su peso multiplicado
por la similitud, que equivale a uno menos la distancia absoluta entre ambas
intensidades en escala de cero a uno. La suma se redondea a una décima y los
empates se resuelven por nombre. Los dos primeros puestos dan el perfil principal
y el secundario. El ranking de favoritos por afinidad conserva su propia fórmula.

Se necesitan cinco escuchas válidas, tres días activos y créditos de artista.
Exploración requiere 90 días de historial anterior al periodo con al menos
cinco escuchas válidas en tres días. En el perfil histórico se omite porque
no hay un periodo anterior. Nostalgia exige un año de historial al cierre.
Si falta un indicador se excluyen las personalidades que lo requieren
y se reparte su peso entre exploración, fidelidad, diversidad y repetición
cuando estén disponibles. Constancia mantiene 16 puntos y nostalgia, cuando
se puede medir, 18.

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
requieren una escucha válida de cada pista distinta de la misma edición.
La verificación automática usa el total, los discos y las posiciones del álbum
de Spotify guardados en local. Las repeticiones no cubren huecos. También se
puede usar una lista explícita de MusicBrainz con el manifiesto opcional y la
opción --ediciones. El catálogo MusicBrainz local relaciona grabaciones y
ediciones, pero aún no conserva su lista ordenada de pistas. Por eso esas
relaciones por sí solas no bastan para declarar un álbum completo en Mi Wrapped
o Tu Wrapped.
Una colaboración es una canción distinta con dos o más artistas acreditados.
La consulta `logros` calcula la colección sin escribir. Ejecuta `actualizar`
para guardar los nuevos premios y poder equiparlos.

Los niveles de géneros y orígenes cuentan valores distintos en escuchas válidas.
Los códigos ISO de país y las entidades equivalentes de Wikidata se agrupan
cuando existe una correspondencia conocida.

| Familia | I | II | III | IV | V | VI | VII | VIII |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Álbumes escuchados | 15 | 30 | 60 | 100 | 150 | 250 | 350 | 500 |
| Colaboraciones | 10 | 50 | 100 | 250 | 500 | 1.000 | 2.500 | 5.000 |
| Álbumes completos | 2 | 5 | 10 | 20 | 35 | 50 | 75 | 100 |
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
