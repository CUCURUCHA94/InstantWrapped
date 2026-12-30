import { $, displayDatum, formatDate, formatDuration, formatNumber } from "./display";
import type { Dato, Fila, GeneralResponse, PanelMusical } from "./types";

function appendHighlight(dato: Dato): HTMLElement {
  const item = document.createElement("article");
  item.className = "highlight";
  const label = document.createElement("span");
  label.textContent = dato.nombre;
  const value = document.createElement("strong");
  value.textContent = displayDatum(dato.valor, dato.unidad);
  item.append(label, value);
  return item;
}

const annualNames:Record<string,string>={exploracion:"Exploración",fidelidad:"Fidelidad",diversidad:"Diversidad",
  nostalgia:"Nostalgia",constancia:"Constancia",repeticion:"Repeticiones seguidas"};
function renderProfiles(current:PanelMusical) {
  const years = [...(current.perfiles_anuales ?? [])].sort((a,b)=>b.anio-a.anio);
  if (!years.length) return;
  const select = $<HTMLSelectElement>("#profile-year");
  select.replaceChildren(...years.map(item=>new Option(String(item.anio),String(item.anio))));
  $("#annual-profile").hidden = false;
  function draw() {
    const item = years[select.selectedIndex];
    $("#annual-traits").replaceChildren(...Object.entries(annualNames).map(([key,label])=>{
      const value = (item.intensidades ?? item.indicadores)[key];
      return appendHighlight({nombre:label,valor:typeof value==="number"?formatNumber(Math.round(value*10000)/100)+" %":"Sin datos"});
    }));
  }
  select.onchange=draw;
  draw();
}

export function renderSummary(data: GeneralResponse, current: PanelMusical): void {
  $("#profile-name").textContent = current.perfil;
  $("#profile-secondary").textContent = current.secundario || "";
  $("#total-minutes").textContent = formatNumber(Math.floor(data.tiempos_ms.total / 60_000));
  $("#history-range").textContent = `${formatDate(current.desde)} — ${formatDate(current.hasta)}`;
  const metrics: Array<[string, string]> = [
    ["Tiempo total", formatDuration(data.tiempos_ms.total)],
    ["Escuchas", formatNumber(data.totales.reproducciones)],
    ["Canciones", formatNumber(data.totales.canciones_distintas)],
    ["Artistas", formatNumber(data.totales.artistas_distintos)],
    ["Álbumes", formatNumber(data.totales.albumes_distintos)],
  ];
  $("#summary-metrics").replaceChildren(...metrics.map(([label, value]) => {
    const item = document.createElement("article");
    item.className = "summary-metric";
    const name = document.createElement("span");
    name.textContent = label;
    const amount = document.createElement("strong");
    amount.textContent = value;
    item.append(name, amount);
    return item;
  }));
  $("#highlights").replaceChildren(...current.destacados.slice(0, 6).map(appendHighlight));
  renderProfiles(current);
  renderDiversity(current);
  renderFavoriteRankings(current);
  renderGeneralDetails(data);
}

const weekdayNames: Record<string, string> = {
  monday: "lunes", tuesday: "martes", wednesday: "miércoles", thursday: "jueves",
  friday: "viernes", saturday: "sábado", sunday: "domingo",
};
const monthNames: Record<string, string> = {
  january: "enero", february: "febrero", march: "marzo", april: "abril", may: "mayo",
  june: "junio", july: "julio", august: "agosto", september: "septiembre",
  october: "octubre", november: "noviembre", december: "diciembre",
};
const platformNames: Record<string, string> = {
  android: "Android", linux: "Linux", windows: "Windows", cast: "Cast",
  not_applicable: "No disponible", unknown: "Desconocida",
};

function spanishName(value: string | null, names: Record<string, string>): string {
  if (!value) return "Sin datos";
  const key = value.trim().toLocaleLowerCase("en-US");
  return names[key] ?? value;
}

const countries = new Intl.DisplayNames("es", {type:"region", fallback:"none"});
function countryName(value:string):string {
  const match=/^(?:iso|musicbrainz):([A-Z]{2})$/.exec(value);
  if(match)return countries.of(match[1])??"País sin identificar";
  return /^(?:wikidata:)?Q\d+$/.test(value)?"País sin identificar":value;
}

function rankingCard(kind:string,rows:Fila[]):HTMLElement {
  const card = document.createElement("section");
  card.className = "ranking-card";
  const heading = document.createElement("h4");
  heading.textContent = kind;
  const list = document.createElement("ol");
  list.className = "ranking-list";
  if (!rows.length) {
    const empty = document.createElement("li");
    empty.className = "empty-note";
    empty.textContent = "Sin datos en el panel.";
    list.append(empty);
  } else {
    const maximum = Math.max(1, ...rows.map(row => typeof row.valor === "number" ? row.valor : 0));
    rows.forEach((row, index) => {
      const line = document.createElement("li");
      line.className = "ranking-row";
      const position = document.createElement("span");
      position.className = "ranking-position";
      position.textContent = String(index + 1).padStart(2, "0");
      const label = document.createElement("span");
      label.className = "ranking-name";
      label.textContent = kind === "Países de origen" ? countryName(row.nombre) : row.nombre;
      label.title = label.textContent;
      const value = document.createElement("span");
      value.className = "ranking-value";
      value.textContent = displayDatum(row.valor, row.unidad);
      line.append(position, label, value);
      if (typeof row.valor === "number") {
        const track = document.createElement("span");
        track.className = "ranking-meter";
        const fill = document.createElement("span");
        fill.style.width = `${Math.max(0, row.valor * 100 / maximum)}%`;
        track.append(fill);
        line.append(track);
      }
      list.append(line);
    });
  }
  card.append(heading, list);
  return card;
}

function renderDiversity(current:PanelMusical) {
  const items = current.secciones.flatMap(section => section.series);
  const groups=["Géneros","Países de origen","Décadas"].map(title=>{
    const rows=items.find(series=>series.titulo===title)?.filas.slice(0,5)??[];
    return {title,rows};
  });
  $("#diversity").hidden = !groups.some(group => group.rows.length);
  $("#diversity-rankings").replaceChildren(...groups.map(({title,rows})=>rankingCard(title,rows)));
}

export function renderFavoriteRankings(current: PanelMusical, rankingMode = "Escuchas"): void {
  const favorites = current.secciones.find(section => section.titulo === "Favoritos");
  const kinds = ["Canciones", "Artistas", "Álbumes"];
  const grid = $("#favorite-rankings");
  const cards = kinds.map(kind => {
    const series = favorites?.series.find(item => item.titulo === `${kind} · ${rankingMode}`);
    return rankingCard(kind,series?.filas.slice(0,5)??[]);
  });
  grid.replaceChildren(...cards);
}

function detailCard(title: string, entries: Array<[string, string]>): HTMLElement {
  const card = document.createElement("section");
  card.className = "detail-card";
  const heading = document.createElement("h4");
  heading.textContent = title;
  const list = document.createElement("dl");
  for (const [label, value] of entries) {
    const term = document.createElement("dt");
    term.textContent = label;
    const description = document.createElement("dd");
    description.textContent = value;
    list.append(term, description);
  }
  card.append(heading, list);
  return card;
}

function renderGeneralDetails(data: GeneralResponse): void {
  const formatOrEmpty = (value: number | null, format: (number: number) => string) =>
    value === null ? "Sin datos" : format(value);
  const activity = data.actividad;
  const moments = data.momentos;
  const platforms = data.patrones.plataformas;
  const cards = [
    detailCard("Tiempo y actividad", [
      ["Duración media", formatDuration(data.tiempos_ms.promedio)],
      ["Duración máxima", formatDuration(data.tiempos_ms.maximo)],
      ["Duración mínima", formatDuration(data.tiempos_ms.minimo)],
      ["Días activos", formatNumber(activity.dias_activos)],
      ["Media por día activo", formatDuration(activity.media_diaria_ms)],
    ]),
    detailCard("Cuándo escuchas música", [
      ["Hora más escuchada", formatOrEmpty(moments.hora_mas_escuchada, hour => `${String(hour).padStart(2, "0")}:00`)],
      ["Día más escuchado", spanishName(moments.dia_semana_mas_escuchado, weekdayNames)],
      ["Mes más activo", spanishName(moments.mes_mas_activo, monthNames)],
      ["Entre semana", formatNumber(moments.entre_semana)],
      ["Fin de semana", formatNumber(moments.finde)],
    ]),
    detailCard("Patrones", [
      ["En bucle", `${formatNumber(data.totales.porcentaje_bucle)}%`],
      ["Saltos", formatNumber(data.patrones.skipped)],
      ["Aleatorio", formatNumber(data.patrones.shuffle)],
      ["En incógnito", formatNumber(data.patrones.incognito)],
    ]),
    detailCard("Plataformas", platforms.slice(0, 6).map(([name, count]) => [platformNames[name.toLocaleLowerCase("en-US")] ?? name, formatNumber(count)])),
  ];
  $("#general-details").replaceChildren(...cards);
}
