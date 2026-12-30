import "./style.css";
import { config } from "./config";
import type { CambioTendencia, Dato, Fila, GeneralResponse, MetricaTendencias, PanelMusical, Seccion, TendenciasResponse } from "./types";

const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const status = $("#status");
const numberFormat = new Intl.NumberFormat("es-ES");
let panel: PanelMusical | undefined;
let category: TendenciasResponse["categoria"] = "artistas";
let trendMetric: MetricaTendencias = "reproducciones";
let rankingMode: "Escuchas" | "Tiempo" | "Afinidad" = "Escuchas";
let trendController: AbortController | undefined;

const messages: Record<string, string> = {
  desactivado: "La lectura web del panel está desactivada. Activa IW_PANEL_WEB en tu configuración local y vuelve a generar el panel.",
  ausente: "Aún no hay un panel preparado. Genera el panel desde tu instancia y vuelve a cargar esta página.",
  demasiado_grande: "El panel supera el límite de lectura. Revisa la instalación y genera una versión válida.",
  contrato_invalido: "El panel no coincide con el contrato v1. Vuelve a generarlo con la versión instalada de InstantWrapped.",
  desactualizado: "El panel está desactualizado. Ejecuta el procesamiento con --panel para actualizarlo.",
};

function showStatus(message: string, kind: "info" | "error" = "info"): void {
  status.textContent = message;
  status.dataset.kind = kind;
  status.hidden = !message || !$("#view-exportar").hidden;
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { headers: { Accept: "application/json" }, signal, cache: "no-store" });
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      throw new Error("La API rechazó la consulta. Para el perfil local, activa IW_MINIWEB_LOCAL=true y reinicia el servicio miniweb.");
    }
    if (response.status === 503) throw new Error("La API o PostgreSQL no están disponibles. Comprueba el estado del servicio y vuelve a intentarlo.");
    throw new Error(`La API respondió con el estado ${response.status}.`);
  }
  return response.json() as Promise<T>;
}

function formatNumber(value: number): string {
  return numberFormat.format(value);
}

function formatDate(value: string): string {
  const date = new Date(`${value.slice(0, 10)}T12:00:00`);
  return new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" }).format(date);
}

function appendHighlight(dato: Dato): HTMLElement {
  const item = document.createElement("article");
  item.className = "highlight";
  const label = document.createElement("span");
  label.textContent = dato.nombre;
  const value = document.createElement("strong");
  value.textContent = typeof dato.valor === "number" ? formatNumber(dato.valor) : dato.valor;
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

function renderSummary(data: GeneralResponse, current: PanelMusical): void {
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

function formatDuration(ms: number): string {
  if (ms < 1000) return "<1 s";
  if (ms < 60_000) return `${formatNumber(Math.round(ms / 1000))} s`;
  const minutes = Math.round(ms / 60_000);
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 1) return `${formatNumber(minutes)} min`;
  return rest ? `${formatNumber(hours)} h ${rest} min` : `${formatNumber(hours)} h`;
}

function displayDatum(value: number | string, unit?: Dato["unidad"]): string {
  if (typeof value === "string") return value;
  if (unit === "ms") return formatDuration(value);
  if (unit === "porcentaje") return `${formatNumber(value)}%`;
  if (unit === "puntos") return `${formatNumber(value)} puntos`;
  return formatNumber(value);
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
      label.textContent = kind==="Países de origen"?countryName(row.nombre):row.nombre;
      const value = document.createElement("span");
      value.className = "ranking-value";
      value.textContent = displayDatum(row.valor, row.unidad);
      line.append(position, label, value);
      if (typeof row.valor === "number") {
        const track = document.createElement("span");
        track.className = "ranking-meter";
        const fill = document.createElement("span");
        fill.style.width = `${Math.max(3, row.valor * 100 / maximum)}%`;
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
  const items=current.secciones.flatMap(section=>section.series);
  const groups=["Géneros","Países de origen","Décadas"].map(title=>{
    const rows=items.find(series=>series.titulo===title)?.filas.slice(0,5)??[];
    return {title,rows};
  });
  $("#diversity").hidden=!groups.some(group=>group.rows.length);
  $("#diversity-rankings").replaceChildren(...groups.map(({title,rows})=>rankingCard(title,rows)));
}

function renderFavoriteRankings(current: PanelMusical): void {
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
    detailCard("Hábitos de escucha", [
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

function rowValue(row: Fila): string {
  return displayDatum(row.valor, row.unidad);
}

const familyIcons: Record<string, string> = {
  "Canciones": "nota", "Una canción": "nota_unica", "Artistas": "microfono", "Un artista": "persona",
  "Álbumes": "disco", "Álbumes completos": "disco_abierto", "Géneros": "onda", "Décadas": "decada",
  "Orígenes": "globo", "Colaboraciones": "duo", "Reencuentros": "regreso", "Días escuchados": "dia",
  "Meses escuchados": "calendario", "Años escuchados": "anio", "Rachas": "llama", "Tiempo": "auriculares",
  "Artistas en un día": "grupo", "Canciones por sesión": "sesion", "Sesiones escuchadas": "calendario",
  "Reproducciones": "auriculares", "Estrenos": "nota", "Noches": "luna", "Madrugadas": "sol",
  "Fines de semana": "fin_semana",
};
const iconSymbols: Record<string, string> = {
  llama: "f-flame", disco: "f-disc", disco_abierto: "f-discopen", nota: "f-note", nota_unica: "f-note-one",
  persona: "f-person", auriculares: "f-headphones", calendario: "f-calendar", dia: "f-day", anio: "f-year",
  decada: "f-decade", fin_semana: "f-weekend", regreso: "f-reunion", estrella: "f-star", microfono: "f-mic",
  onda: "f-wave", globo: "f-globe", duo: "f-duo", luna: "f-moon", sol: "f-sun", grupo: "f-group",
  sesion: "f-session", candado: "f-lock",
  album: "f-disc", artista: "f-mic", reloj: "f-headphones", coleccion: "f-discopen", secreto: "f-lock",
};
const figureSymbols: Record<string, string> = {
  especial_a: "f-special-a", especial_b: "f-special-b", especial_c: "f-special-c", especial_d: "f-special-d",
  especial_e: "f-special-e", especial_f: "f-special-f", especial_g: "f-special-g", especial_h: "f-special-h",
  extra_a: "f-extra-a", extra_b: "f-extra-b",
};
const awardPalette = ["#FF8A65", "#FFB14F", "#AA92FF", "#49D9F2", "#6DE4A1", "#FF83CC", "#9EA8FF"];

function awardSymbol(row: Fila, earned: boolean): { id: string; color: string } {
  const locked = !earned && (row.clase === "secreto" || row.clase === "ultrasecreto" || row.icono === "candado");
  if (locked) return { id: "f-lock", color: "#9397A5" };
  const level = typeof row.nivel === "number" ? row.nivel : row.nivel === "oro" ? 8 : row.nivel === "plata" ? 4 : row.nivel === "bronce" ? 1 : 0;
  const familyIcon = row.familia ? familyIcons[row.familia] : undefined;
  const id = figureSymbols[row.figura ?? ""] ?? iconSymbols[familyIcon ?? row.icono ?? ""] ?? "f-star";
  const color = row.clase === "secreto" || row.clase === "ultrasecreto" || row.figura
    ? "#FBBF24"
    : level >= 8 ? "#FBBF24"
      : level > 0 ? awardPalette[Math.min(level - 1, awardPalette.length - 1)]
        : earned ? "#51e88c" : "#8d929e";
  return { id, color };
}

function awardIcon(row: Fila, earned: boolean): SVGSVGElement {
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 48 48");
  icon.setAttribute("class", "award-icon");
  icon.setAttribute("aria-hidden", "true");
  const symbol = awardSymbol(row, earned);
  icon.style.color = symbol.color;
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `/miniweb/instantwrapped-logros.svg#${symbol.id}`);
  icon.append(use);
  return icon;
}

function detailText(dato: Dato): string {
  return displayDatum(dato.valor, dato.unidad);
}

function awardCard(row: Fila, earned: boolean): HTMLElement {
  const card = document.createElement("article");
  card.className = `award ${earned ? "award-earned" : "award-pending"}`;
  const top = document.createElement("div");
  top.className = "award-top";
  top.append(awardIcon(row, earned));
  const copy = document.createElement("div");
  copy.className = "award-copy";
  const name = document.createElement("h4");
  name.textContent = !earned && (row.clase === "secreto" || row.clase === "ultrasecreto") ? "Por descubrir" : row.nombre;
  const state = document.createElement("span");
  state.className = "award-state";
  state.textContent = earned ? "Conseguido" : "En progreso";
  copy.append(name);
  if (row.familia) {
    const family = document.createElement("span");
    family.className = "award-family";
    family.textContent = row.familia;
    copy.append(family);
  }
  top.append(copy, state);
  card.append(top);
  const value = document.createElement("p");
  value.className = "award-value";
  value.textContent = rowValue(row);
  card.append(value);
  for (const detail of row.detalles ?? []) {
    const note = document.createElement("p");
    note.className = "award-detail";
    note.textContent = `${detail.nombre}: ${detailText(detail)}`;
    card.append(note);
  }
  return card;
}

function familyAwardCard(family: string, entries: Array<{ row: Fila; earned: boolean }>): HTMLElement {
  const ordered = [...entries].sort((a, b) => {
    const left = typeof a.row.nivel === "number" ? a.row.nivel : Number.MAX_SAFE_INTEGER;
    const right = typeof b.row.nivel === "number" ? b.row.nivel : Number.MAX_SAFE_INTEGER;
    return left - right || a.row.nombre.localeCompare(b.row.nombre, "es");
  });
  const completed = ordered.filter(entry => entry.earned);
  const next = ordered.find(entry => !entry.earned);
  const source = completed.at(-1)?.row ?? next?.row ?? ordered[0].row;
  const card = document.createElement("details");
  card.className = "award-family-card";
  const summary = document.createElement("summary");
  summary.className = "award-family-summary";
  summary.append(awardIcon({ ...source, familia: family }, completed.length > 0));
  const identity = document.createElement("span");
  identity.className = "award-family-identity";
  const name = document.createElement("strong");
  name.textContent = ({ Canciones: "Canciones escuchadas", Artistas: "Artistas escuchados", Álbumes: "Álbumes escuchados" } as Record<string, string>)[family] ?? family;
  const progress = document.createElement("span");
  progress.className = "award-family-progress";
  progress.textContent = `${completed.length} de ${ordered.length} niveles`;
  identity.append(name, progress);
  const badge = document.createElement("span");
  badge.className = "award-family-count";
  badge.textContent = completed.length === ordered.length ? "Completo" : `${completed.length}/${ordered.length}`;
  summary.append(identity, badge);
  card.append(summary);
  const track = document.createElement("span");
  track.className = "award-progress-track";
  const fill = document.createElement("span");
  fill.style.width = `${ordered.length ? completed.length * 100 / ordered.length : 0}%`;
  track.append(fill);
  card.append(track);
  if (next) {
    const target = document.createElement("p");
    target.className = "award-next";
    target.textContent = `Siguiente nivel · ${next.row.nombre}${typeof next.row.valor === "string" && next.row.valor.includes("/") ? ` · ${next.row.valor.replace(/\s*\/\s*/, " de ")}` : ""}`;
    card.append(target);
  }
  if (completed.length) {
    const details = document.createElement("details");
    details.className = "award-earned-list";
    const label = document.createElement("summary");
    label.textContent = `Logros conseguidos (${completed.length})`;
    const list = document.createElement("ul");
    for (const entry of completed) {
      const item = document.createElement("li");
      item.textContent = entry.row.nombre;
      list.append(item);
    }
    details.append(label, list);
    card.append(details);
  }
  return card;
}

function renderAwards(section: Seccion): void {
  const earnedSeries = section.series.find(item => item.titulo === "Conseguidos");
  const pendingSeries = section.series.find(item => item.titulo === "Pendientes");
  const earned = earnedSeries?.filas ?? [];
  const pending = pendingSeries?.filas ?? [];
  const content = $("#awards-content");
  content.replaceChildren();
  $("#award-count").textContent = `${formatNumber(earned.length)} conseguidos · ${formatNumber(pending.length)} por conseguir`;
  const entries = [
    ...earned.map(row => ({ row, earned: row.estado ? row.estado === "conseguido" : true })),
    ...pending.map(row => ({ row, earned: row.estado === "conseguido" })),
  ];
  const families = new Map<string, Array<{ row: Fila; earned: boolean }>>();
  const specials: Array<{ row: Fila; earned: boolean }> = [];
  for (const entry of entries) {
    const family = entry.row.familia;
    if (family && family !== "Extras" && familyIcons[family]) {
      const group = families.get(family) ?? [];
      group.push(entry);
      families.set(family, group);
    } else specials.push(entry);
  }
  const familySection = document.createElement("section");
  familySection.className = "award-group";
  const familyHeading = document.createElement("h3");
  familyHeading.textContent = "Progreso por categoría";
  const familyGrid = document.createElement("div");
  familyGrid.className = "award-grid";
  familyGrid.replaceChildren(...[...families].map(([family, rows]) => familyAwardCard(family, rows)));
  familySection.append(familyHeading, familyGrid);
  content.append(familySection);
  if (specials.length) {
    const specialSection = document.createElement("section");
    specialSection.className = "award-group";
    const heading = document.createElement("h3");
    heading.textContent = "Extras";
    const grid = document.createElement("div");
    grid.className = "award-grid";
    grid.replaceChildren(...specials.map(entry => awardCard(entry.row, entry.earned)));
    specialSection.append(heading, grid);
    content.append(specialSection);
  }
  if (!entries.length) {
    const empty = document.createElement("p");
    empty.className = "empty-note";
    empty.textContent = "El panel no contiene logros para mostrar.";
    content.replaceChildren(empty);
  }
}

function trendEntry(change: CambioTendencia): HTMLElement {
  const item = document.createElement("li");
  const name = document.createElement("span");
  name.className = "trend-name";
  name.textContent = change.nombre;
  const figures = document.createElement("span");
  figures.className = "trend-figures";
  const formatValue = (value: number) => trendMetric === "tiempo" ? formatDuration(value) : formatNumber(value);
  figures.textContent = `${formatValue(change.antes)} → ${formatValue(change.despues)}`;
  const delta = document.createElement("b");
  delta.className = change.variacion >= 0 ? "delta-up" : "delta-down";
  const sign = change.variacion > 0 ? "+" : change.variacion < 0 ? "−" : "";
  delta.textContent = `${sign}${formatValue(Math.abs(change.variacion))}`;
  item.append(name, figures, delta);
  return item;
}

function trendGroup(title: string, rows: CambioTendencia[], direction: "up" | "down"): HTMLElement {
  const group = document.createElement("section");
  group.className = "trend-group";
  const heading = document.createElement("h3");
  heading.textContent = title;
  const list = document.createElement("ol");
  list.className = "trend-list";
  list.dataset.direction = direction;
  if (rows.length) list.replaceChildren(...rows.slice(0, 5).map(trendEntry));
  else {
    const empty = document.createElement("li");
    empty.className = "empty-note";
    empty.textContent = "Sin cambios destacados en esta comparación.";
    list.append(empty);
  }
  group.append(heading, list);
  return group;
}

async function loadTrends(): Promise<void> {
  if (!panel) {
    showStatus("El panel no está disponible para consultar tendencias.", "error");
    return;
  }
  trendController?.abort();
  trendController = new AbortController();
  const days = $<HTMLSelectElement>("#duration-select").value;
  showStatus("Cargando comparación…");
  try {
    const result = await getJson<TendenciasResponse>(
      `/api/v1/analisis/tendencias?categoria=${encodeURIComponent(category)}&dias=${days}&hasta=${panel.hasta}&metrica=${trendMetric}`,
      trendController.signal,
    );
    const metricName = trendMetric === "tiempo" ? "Tiempo" : "Reproducciones";
    $("#trend-window").textContent = `${metricName} · ${formatDate(result.periodo_anterior.desde)} – ${formatDate(result.periodo_anterior.hasta)} frente a ${formatDate(result.periodo_actual.desde)} – ${formatDate(result.periodo_actual.hasta)}`;
    $("#trend-results").replaceChildren(
      trendGroup("Subidas", result.subidas, "up"),
      trendGroup("Bajadas", result.bajadas, "down"),
    );
    showStatus("");
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") return;
    showStatus(error instanceof Error ? error.message : "No se pudo cargar la comparación.", "error");
    $("#trend-results").replaceChildren();
  }
}

function setView(name: string): void {
  if (name !== "tendencias" && trendController) {
    trendController.abort();
    showStatus("");
  }
  status.hidden=name==="exportar"||!status.textContent;
  for (const tab of document.querySelectorAll<HTMLButtonElement>("[data-tab]")) {
    const active = tab.dataset.tab === name;
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  for (const view of document.querySelectorAll<HTMLElement>(".view")) {
    view.hidden = view.id !== `view-${name}`;
  }
  if (name === "tendencias" && panel) void loadTrends();
}

function renderConfig(): void {
  $("#brand-name").textContent = config.name;
  const social = $("#social-links");
  social.replaceChildren(...config.social.map(([label, href]) => {
    const anchor = document.createElement("a");
    anchor.href = href;
    anchor.target = "_blank";
    anchor.rel = "noreferrer";
    anchor.textContent = label;
    return anchor;
  }));
}

async function loadPanel(): Promise<void> {
  showStatus("Conectando con tu instancia…");
  try {
    const response = await getJson<GeneralResponse>("/api/v1/analisis/general?limite_top=5");
    if (!response.panel) {
      const state = response.panel_estado?.estado;
      showStatus(state === "desactualizado" ? response.panel_estado!.motivo + " Vuelve a generar el panel de la miniweb." : state ? messages[state] : "La API respondió sin un panel musical disponible. Revisa IW_PANEL_WEB y la configuración local.", "error");
      return;
    }
    panel = response.panel;
    renderSummary(response, panel);
    const awards = panel.secciones.find(section => section.titulo === "Logros");
    if (awards) renderAwards(awards);
    showStatus("");
  } catch (error) {
    showStatus(error instanceof Error ? error.message : "No se pudo cargar el panel.", "error");
  }
}

$("#export-shortcut").onclick=()=>{
  setView("exportar");
  $("button[data-tab=exportar]").focus();
};
const exportForm=$<HTMLFormElement>("#export-form");
exportForm.onsubmit=async event=>{
  event.preventDefault();
  const button=$<HTMLButtonElement>("#export-profile");
  if(button.disabled)return;
  const notice=$("#export-status"),values=new FormData(exportForm);
  const level=String(values.get("nivel"));
  const params=new URLSearchParams({nivel:level,plataformas:String(values.has("plataformas")),privados:String(values.has("privados"))});
  button.disabled=true;
  notice.dataset.kind="info";
  notice.textContent="Preparando la exportación en tu instancia local…";
  try{
    const response=await fetch("/miniweb/exportar?"+params,{
      method:"POST",mode:"same-origin",cache:"no-store",headers:{"X-InstantWrapped":"miniweb"}
    });
    if(!response.ok){
      const reason:Record<number,string>={
        403:"Abre la miniweb en 127.0.0.1 o localhost.",
        404:"La descarga requiere el servicio local miniweb con IW_MINIWEB_LOCAL=true.",
        409:"Revisa la publicación local. Ejecuta procesar ejecutar y vuelve a intentarlo.",
        413:"El archivo supera 128 MiB. Selecciona Básico o Social.",
        429:"Demasiadas consultas. Vuelve a intentarlo en un minuto.",
        503:"La instancia está ocupada o no puede consultar PostgreSQL."
      };
      throw new Error(reason[response.status]??"No se pudo crear el archivo. Comprueba el procesamiento local.");
    }
    const file=await response.blob();
    if(!file.size||!file.type.startsWith("application/json"))throw new Error("La instancia no devolvió un JSON válido.");
    const link=document.createElement("a");
    const url=URL.createObjectURL(file);
    link.href=url;
    link.download="instantwrapped-"+level+".json";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    notice.textContent="Descarga solicitada · "+link.download+". Comprueba las descargas de tu navegador.";
  }catch(error){
    notice.dataset.kind="error";
    notice.textContent=error instanceof Error&&!(error instanceof TypeError)?error.message:"No se pudo conectar con la miniweb local.";
  }finally{button.disabled=false;}
};

renderConfig();
document.querySelectorAll<HTMLButtonElement>("[data-ranking-mode]").forEach(button => {
  button.addEventListener("click", () => {
    rankingMode = button.dataset.rankingMode as typeof rankingMode;
    document.querySelectorAll<HTMLButtonElement>("[data-ranking-mode]").forEach(item => {
      item.setAttribute("aria-pressed", String(item === button));
    });
    if (panel) renderFavoriteRankings(panel);
  });
});
document.querySelectorAll<HTMLButtonElement>("[data-tab]").forEach(tab => {
  tab.addEventListener("click", () => setView(tab.dataset.tab ?? "resumen"));
});
$("#duration-select").addEventListener("change", () => { if (!$("#view-tendencias").hidden) void loadTrends(); });
document.querySelectorAll<HTMLButtonElement>("[data-category]").forEach(button => {
  button.addEventListener("click", () => {
    category = button.dataset.category as TendenciasResponse["categoria"];
    document.querySelectorAll<HTMLButtonElement>("[data-category]").forEach(item => {
      item.setAttribute("aria-pressed", String(item === button));
    });
    if (!$("#view-tendencias").hidden) void loadTrends();
  });
});
document.querySelectorAll<HTMLButtonElement>("[data-metric]").forEach(button => {
  button.addEventListener("click", () => {
    trendMetric = button.dataset.metric as MetricaTendencias;
    document.querySelectorAll<HTMLButtonElement>("[data-metric]").forEach(item => {
      item.setAttribute("aria-pressed", String(item === button));
    });
    if (!$("#view-tendencias").hidden) void loadTrends();
  });
});
void loadPanel();
