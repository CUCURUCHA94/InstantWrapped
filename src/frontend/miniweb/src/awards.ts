import { $, displayDatum, formatNumber } from "./display";
import type { Fila, Seccion } from "./types";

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
  value.textContent = displayDatum(row.valor, row.unidad);
  card.append(value);
  for (const detail of row.detalles ?? []) {
    const note = document.createElement("p");
    note.className = "award-detail";
    note.textContent = `${detail.nombre}: ${displayDatum(detail.valor, detail.unidad)}`;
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
  badge.textContent = next ? "Ver niveles" : "Completo";
  summary.append(identity, badge);
  card.append(summary);
  const track = document.createElement("span");
  track.className = "award-progress-track";
  const fill = document.createElement("span");
  fill.style.width = `${ordered.length ? completed.length * 100 / ordered.length : 0}%`;
  track.append(fill);
  card.append(track);
  if (family === "Álbumes completos") {
    const hint = document.createElement("p");
    hint.className = "award-detail";
    hint.textContent = "Cada álbum cuenta una vez. Necesitas una escucha válida de cada pista y una lista verificable de la misma edición.";
    card.append(hint);
  }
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

export function renderAwards(section?: Seccion): void {
  const earnedSeries = section?.series.find(item => item.titulo === "Conseguidos");
  const pendingSeries = section?.series.find(item => item.titulo === "Pendientes");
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
  function addGroup(title: string, cards: HTMLElement[]) {
    if (!cards.length) return;
    const group = document.createElement("section");
    group.className = "award-group";
    const heading = document.createElement("h3");
    heading.textContent = title;
    const grid = document.createElement("div");
    grid.className = "award-grid";
    grid.append(...cards);
    group.append(heading, grid);
    content.append(group);
  }
  addGroup("Progreso por categoría", [...families].map(([family, rows]) => familyAwardCard(family, rows)));
  addGroup("Extras", specials.map(entry => awardCard(entry.row, entry.earned)));
  if (!entries.length) content.textContent = "Este informe todavía no tiene logros.";
}
