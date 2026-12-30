import "./style.css";
import { config, updateHelp } from "./config";
import { $ } from "./display";
import { renderAwards } from "./awards";
import { initDownload } from "./download";
import { renderFavoriteRankings, renderSummary } from "./summary";
import { renderTrends } from "./trends";
import type { GeneralResponse, MetricaTendencias, PanelMusical, TendenciasResponse } from "./types";

const status = $("#status");
const retry = $<HTMLButtonElement>("#retry");
const tabs = Array.from(document.querySelectorAll<HTMLButtonElement>("[data-tab]"));
const duration = $<HTMLSelectElement>("#duration-select");
let panel: PanelMusical | undefined;
let loading = false;
let view = "";
let lastTrend = "";
let trendController: AbortController | undefined;

const messages: Record<string, string> = {
  desactivado: "La lectura web del panel está desactivada. Activa IW_MINIWEB_PANEL_WEB=true en .env y vuelve a abrir la miniweb.",
  ausente: "Aún no hay un panel preparado. " + updateHelp,
  demasiado_grande: "El panel supera el límite de lectura. Revisa la instalación y genera una versión válida.",
  contrato_invalido: "El informe es de otra versión. " + updateHelp,
  desactualizado: "El informe está desactualizado. " + updateHelp,
};

function showStatus(message = "", error = false) {
  $("#status-text").textContent = message;
  status.dataset.kind = error ? "error" : "info";
  status.hidden = !message || view === "exportar";
  retry.hidden = !error;
}

function showError(error: unknown) {
  showStatus(error instanceof Error && !(error instanceof TypeError || error instanceof SyntaxError)
    ? error.message : "No se pudo leer el informe. Comprueba que la miniweb está en marcha.", true);
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { headers: { Accept: "application/json" }, signal, cache: "no-store" });
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      throw new Error("La API rechazó la consulta. Para el perfil local, activa IW_MINIWEB_LOCAL=true y reinicia el servicio miniweb.");
    }
    if (response.status === 429) throw new Error("Demasiadas consultas. Vuelve a intentarlo en un minuto.");
    if (response.status === 503) throw new Error("La API o PostgreSQL no están disponibles. Comprueba el estado del servicio y vuelve a intentarlo.");
    throw new Error(`La API respondió con el estado ${response.status}.`);
  }
  return response.json() as Promise<T>;
}

function showView() {
  for (const section of document.querySelectorAll<HTMLElement>(".view")) {
    section.hidden = section.id !== "view-" + view || (!panel && view !== "exportar");
  }
}

async function loadPanel() {
  if (loading) return;
  loading = true;
  showStatus("Cargando tu historial…");
  try {
    const data = await getJson<GeneralResponse>("/api/v1/analisis/general?vista=ligera&limite_top=5");
    if (!data.panel) {
      const state = data.panel_estado?.estado ?? "desactivado";
      const reason = state === "desactualizado" && data.panel_estado?.motivo;
      throw new Error(reason ? reason + " " + updateHelp : messages[state] ?? messages.ausente);
    }
    renderSummary(data, data.panel);
    renderAwards(data.panel.secciones.find(section => section.titulo === "Logros"));
    panel = data.panel;
    showStatus();
    showView();
    if (view === "tendencias") void loadTrends();
  } catch (error) {
    showError(error);
  } finally {
    loading = false;
  }
}

function selected(attribute: string) {
  return $(`[data-${attribute}][aria-pressed="true"]`).getAttribute("data-" + attribute)!;
}

async function loadTrends() {
  if (!panel || view !== "tendencias") return;
  const metric = selected("metric") as MetricaTendencias;
  const query = new URLSearchParams({
    categoria: selected("category"), dias: duration.value, hasta: panel.hasta, metrica: metric,
  }).toString();
  if (lastTrend === query) return;
  trendController?.abort();
  const controller = new AbortController();
  trendController = controller;
  lastTrend = "";
  $("#trend-window").textContent = "";
  $("#trend-results").replaceChildren();
  showStatus("Cargando comparación…");
  try {
    const data = await getJson<TendenciasResponse>("/api/v1/analisis/tendencias?" + query, controller.signal);
    if (controller.signal.aborted) return;
    renderTrends(data, metric);
    lastTrend = query;
    showStatus();
  } catch (error) {
    if (!controller.signal.aborted) showError(error);
  }
}

function navigate() {
  const name = location.hash.slice(1);
  view = tabs.some(tab => tab.dataset.tab === name) ? name : "resumen";
  for (const tab of tabs) {
    if (tab.dataset.tab === view) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  showView();
  if (panel) {
    trendController?.abort();
    showStatus();
    if (view === "tendencias") void loadTrends();
  } else if (view === "exportar") {
    status.hidden = true;
  } else if (loading) {
    showStatus("Cargando tu historial…");
  } else {
    void loadPanel();
  }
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

function bindChoice(attribute: string, onSelect: () => void) {
  const buttons = document.querySelectorAll<HTMLButtonElement>("[data-" + attribute + "]");
  for (const button of buttons) {
    button.onclick = () => {
      if (button.getAttribute("aria-pressed") === "true") return;
      for (const item of buttons) item.setAttribute("aria-pressed", String(item === button));
      onSelect();
    };
  }
}

renderConfig();
initDownload();
bindChoice("ranking-mode", () => {
  if (panel) renderFavoriteRankings(panel, selected("ranking-mode"));
});
bindChoice("category", loadTrends);
bindChoice("metric", loadTrends);
duration.onchange = loadTrends;
retry.onclick = () => panel ? loadTrends() : loadPanel();
for (const tab of tabs) tab.onclick = () => { location.hash = tab.dataset.tab!; };
window.addEventListener("hashchange", () => {
  navigate();
  $(".section-nav").scrollIntoView({ block: "nearest" });
  if (view === "exportar") $("#export-profile").focus({ preventScroll: true });
});
navigate();
