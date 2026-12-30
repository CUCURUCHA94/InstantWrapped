# Estadísticas personales

Los seis bloques se calculan por separado desde el historial local. La CLI devuelve
JSON y no consulta servicios externos. No modifica las estadísticas anteriores ni
requiere una migración. El catálogo abierto de las migraciones 6 y 7 es opcional:
sin él se usan las identidades locales y se indica la falta de evidencia.

La CLI permite personalizar el periodo, las ediciones y las jerarquías. La
web muestra una selección de los resultados calculados de antemano mediante
`python -m src.backend.cli procesar ejecutar --panel`. Cada petición lee un informe acotado y
evita recorrer el historial completo. Consulta los [permisos y límites del
informe](API_PRIVADA.md#mi-wrapped) antes de habilitarlo.

## Uso

```powershell
python -m src.backend.cli personales sesiones --desde 2025-01-01 --hasta 2025-12-31
python -m src.backend.cli personales albumes --hasta 2025-12-31
python -m src.backend.cli personales tendencias --hasta 2025-12-31 --limite 10
python -m src.backend.cli personales rankings --desde 2025-01-01
python -m src.backend.cli personales diversidad --limite 15
python -m src.backend.cli personales recordes --hasta 2025-12-31
```

Las fechas son inclusivas. Sin `--hasta` se utiliza la última escucha disponible.
`--zona` selecciona la zona IANA del propietario, inicialmente `Europe/Madrid`.
La lectura recupera la marca original de `raw.reproducciones` cuando puede enlazarla
por huella. Para marcas sin desplazamiento o sin original se asume `--zona-origen`
(por defecto `UTC`). Si la base convirtió las marcas sin zona a otra zona al
transformarlas, indica esa zona con `--zona-origen`. La marca final determina
el día y la hora de cada reproducción. El tiempo de los récords diarios se
reparte entre los días que abarca cada intervalo de escucha.

## Secuencia y población

- Se deduplica por `hash_evento` y se aceptan URI de pista Spotify válidas. Se
  excluyen eventos inferiores a 30 segundos **solo** cuando la plataforma es
  `unknown`. Los nulos, ceros y negativos se cuentan en calidad y no suman tiempo.
- Una escucha cuenta como válida desde 30 segundos. Una pista de menor duración
  cuenta si una duración independiente de MusicBrainz y `trackdone` sin salto
  acreditan al menos el 90 %. El tiempo positivo también incluye escuchas breves.
  Una duración provisional del historial nunca se usa como referencia.
- Los bucles requieren dos escuchas válidas consecutivas de la misma identidad
  y una pausa de hasta 60 segundos. Una pista diferente, aunque sea breve,
  interrumpe la secuencia. Se usa el MBID enlazado cuando existe; en otro caso,
  el identificador local. Los eventos se ordenan antes de filtrar el periodo.
- **Escuchas repetidas** en el resumen es `100 × (1 − canciones distintas /
  reproducciones)` y vale cero cuando no hay reproducciones. Conserva el nombre
  histórico `porcentaje_bucle` en la API. **Repeticiones consecutivas** cuenta
  continuaciones inmediatas de la misma grabación válida con pausa máxima de
  60 segundos; no es el porcentaje de canciones repetidas.
- La pausa se estima entre el final anterior y el inicio de la siguiente escucha.
  Los solapes se registran en calidad y cuentan como pausa cero. La escucha
  continua usa 1 minuto, la sesión 5 y la agrupación de maratón 15. Las bandas
  de duración se basan en tiempo escuchado, sin sumar pausas: 1, 2, 4 y 6 horas;
  más de 10 horas se clasifica como legendaria. El último grupo no se da por
  cerrado sin observar el siguiente evento.
- El límite del bucle incluye exactamente 60 segundos. Una escucha positiva
  pero inválida corta la secuencia, incluso si es de la misma pista; una
  escucha de otra pista también la corta. Un solapamiento cuenta como pausa
  cero para la continuidad y los bucles. Estas reglas describen el cálculo
  actual y no corrigen ni eliminan eventos históricos.

## Bloques

- **Sesiones:** franjas, días ISO, horas, estaciones del hemisferio norte,
  plataformas, motivos, pausas, solapes y cambios. Compara cuotas con la historia
  anterior a `--desde` y compara ventanas de 7, 30, 90 y 365 días. Los grupos que
  atraviesan el inicio conservan su inicio
  anterior y muestran también el tiempo del periodo seleccionado.
  `--limite` muestra los grupos más recientes de cada tipo y conserva sus totales.
- **Álbumes:** se incluyen los lanzamientos con `tipo_album = album` de Spotify.
  Se excluyen tipos `single`, `ep`, `compilation` y desconocidos. El historial
  `raw` solo guarda el nombre del lanzamiento. Hace falta enriquecimiento de
  Spotify para conocer su tipo. Los vínculos ambiguos se omiten en este bloque.
  Se contrasta el identificador del lanzamiento con la respuesta de pista aplicada
  en la caché de Spotify. Si falta esa respuesta, el lanzamiento no se cuenta.
  Spotify no ofrece un valor `ep` separado en `album_type`. Si Spotify marca un
  EP como `album`, se contará como álbum según esa clasificación.
  Para obtener tipos faltantes puedes ejecutar
  `python -m src.backend.spotify.enriquecimiento` con tu acceso a Spotify.
  Este proceso consulta la API y actualiza la base de datos.
  Cobertura, ciclos y logros usan la misma lista de pistas por URI del álbum.
  Se reconstruye cuando el catálogo local de Spotify identifica todas las
  posiciones de todos los discos y el total coincide. Un manifiesto explícito
  tiene prioridad para su edición. Se distinguen ediciones estándar
  y ampliadas, concentración en una pista, dúos, conexiones, descubrimientos y
  roles desconocidos. Un primer crédito no acredita por sí solo un rol principal.
  Cada clase de ciclo consume escuchas distintas dentro de su propio cálculo.
  Las listas con grabaciones repetidas no permiten certificar posiciones y se
  dejan sin cobertura ni ciclos.
- **Tendencias:** compara ventanas de 7, 30, 90 y 365 días terminadas en
  `--hasta` con ventanas anteriores de igual duración. Muestra subidas, bajadas,
  máximos de cuota mensual, días activos y retornos tras más de 30 días entre
  escuchas. Las etapas dominantes son una regla provisional: al menos 20 % del
  mes, tres días activos y tres meses seguidos. `--desde` delimita la selección;
  las ventanas y etapas utilizan la historia disponible hasta el corte.
- **Rankings:** ofrece orden por reproducciones y tiempo, junto con favoritos
  estimados. Los pesos 25/20/20/15/10/5/5 corresponden a reproducciones, tiempo,
  días, completas, permanencia, bucles y bajo abandono. Reproducciones, tiempo y
  días se normalizan frente al máximo del grupo. Permanencia usa el intervalo
  entre primera y última escucha válida. Completas y bajo abandono incorporan
  cinco observaciones neutras; los bucles se dividen por reproducciones más cinco.
  Los componentes ausentes se omiten, se informa su cobertura y la puntuación se
  reduce según el tamaño de muestra. El diagnóstico muestra correlaciones,
  muestras pequeñas, relación con duración y el orden sin peso de tiempo. Los
  pesos siguen siendo provisionales.
- **Diversidad:** Shannon, número efectivo, concentración y peso de los cinco
  primeros sobre categorías conocidas. Cada escucha reparte su peso entre los
  valores múltiples. Se muestra cobertura y evidencia de género. El atlas y el
  pasaporte usan procedencia de artistas, nunca ubicación de escucha. Los idiomas
  pertenecen a obras, no a las etiquetas de la ficha. Las claves de MusicBrainz y
  Wikidata conservan su espacio de nombres; no se fusionan por nombre.
  `--generos` permite aportar una jerarquía de Wikidata para calcular los niveles
  superiores. Cada escucha reparte su peso entre los géneros y sus padres.
  Si la cobertura de géneros es cero, revisa el [catálogo de la base activa](CATALOGO.md#cobertura-de-géneros).
  El [rasgo de diversidad](IDENTIDAD.md#qué-mide-cada-rasgo) solo usa artistas.
- **Récordes:** máximos observados por día, rachas, maratones y bucles, con fechas
  y alcance. La primera y última fecha disponible no demuestran que el historial
  esté completo. Las rachas se limitan al periodo seleccionado; los grupos que
  empiezan antes lo indican.
  El tiempo del récord diario une los intervalos positivos estimados a partir
  del final y la duración, y los divide en cada medianoche local. Respeta los
  cambios de hora. Las escuchas y repeticiones se asignan al día de finalización.
  Calendario y sus meses usan el mismo tiempo sin solapes. Las sesiones y
  el resumen general conservan las duraciones acumuladas. El panel
  reutiliza el primer día de escucha válida de cada artista del calendario.

La evidencia del catálogo es la vigente al consultar. No representa una copia
histórica de los metadatos. Los vínculos ambiguos se mantienen locales y las
coincidencias de fuentes en conflicto no se usan como metadatos confirmados.
Los rankings conservan la primera escucha personal observada y las fechas de
publicación o edición cuando el catálogo las proporciona.

## Jerarquía de géneros

`python -m src.backend.cli personales diversidad --generos data/generos.json`
acepta relaciones CC0 de Wikidata con hasta 16 niveles. Ejemplo de estructura
sintética, cuyos identificadores no representan una jerarquía real.

```json
{
  "formato": 1,
  "fuente": "wikidata",
  "licencia": "CC0-1.0",
  "version": "ejemplo-1",
  "padres": {"Q1": ["Q4"], "Q2": ["Q4"], "Q4": ["Q5"]}
}
```

Los niveles sin evidencia conservan una cobertura menor. El archivo debe contener
relaciones verificadas de género, evitando categorías generales ajenas a la música.

## Listas de ediciones

`--ediciones` acepta un JSON de hasta 16 MiB con datos MusicBrainz de licencia CC0.
Pasa `--ediciones ruta/al/archivo.json` si dispones de un manifiesto propio.
El propietario debe aportar una lista verificable y marcar su integridad. Ejemplo
sintético de estructura:

```json
{
  "formato": 1,
  "fuente": "musicbrainz",
  "licencia": "CC0-1.0",
  "version": "ejemplo-1",
  "ediciones": [{
    "mbid": "10000000-0000-4000-8000-000000000001",
    "titulo": "Edición de ejemplo",
    "tipo": "estandar",
    "lista_completa": true,
    "pistas": [{
      "disco": 1,
      "numero": 1,
      "grabacion": "20000000-0000-4000-8000-000000000001"
    }]
  }]
}
```

Los identificadores deben corresponder a la edición y grabación reales. Los tipos
admitidos son `estandar`, `ampliada` y `desconocido`. Las posiciones se ordenan por
disco y número. Una lista parcial no produce porcentajes ni ciclos.

## Reanudación y coste

```powershell
python -m src.backend.cli personales sesiones --estado data/personales-sesiones.json
python -m src.backend.cli personales sesiones --estado data/personales-sesiones.json --recalcular
python -m src.backend.cli personales sesiones --estado data/personales-sesiones.json --ultimo
```

El estado es opcional y privado. Usa un archivo distinto para cada bloque y
zona. Al añadir datos, se reutiliza el prefijo de secuencia sin cambios; una
importación tardía o un cambio de identidad o duración recalcula desde el primer
evento afectado. Los agregados del bloque se reconstruyen con esa secuencia. El
historial completo hasta el corte se vuelve a leer para detectar cambios. La
salida incluye eventos reutilizados, recalculados y tiempo total de cálculo.
`--recalcular` fuerza la secuencia completa. `--ultimo` muestra el resultado
guardado con su periodo original y no consulta la base.

El archivo se reemplaza de forma atómica solo al terminar el cálculo. Si falla un
bloque, el último resultado guardado permanece disponible. Un archivo `.lock` puede
quedar tras una interrupción durante la escritura; comprueba que no haya otro
proceso activo antes de retirarlo. Guarda los estados bajo `data/` o fuera del
repositorio: contienen información personal y no deben compartirse.
