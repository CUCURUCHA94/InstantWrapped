import { $, formatDate, formatDuration, formatNumber } from "./display";
import type { CambioTendencia, MetricaTendencias, TendenciasResponse } from "./types";

function trendEntry(change: CambioTendencia, trendMetric: MetricaTendencias): HTMLElement {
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

function trendGroup(title: string, rows: CambioTendencia[], direction: "up" | "down", metric: MetricaTendencias): HTMLElement {
  const group = document.createElement("section");
  group.className = "trend-group";
  const heading = document.createElement("h3");
  heading.textContent = title;
  const list = document.createElement("ol");
  list.className = "trend-list";
  list.dataset.direction = direction;
  if (rows.length) list.replaceChildren(...rows.slice(0, 5).map(row => trendEntry(row, metric)));
  else {
    const empty = document.createElement("li");
    empty.className = "empty-note";
    empty.textContent = "Sin cambios destacados en esta comparación.";
    list.append(empty);
  }
  group.append(heading, list);
  return group;
}

export function renderTrends(result: TendenciasResponse, metric: MetricaTendencias) {
  const name = metric === "tiempo" ? "Tiempo" : "Reproducciones";
  const range = ({ desde, hasta }: TendenciasResponse["periodo_actual"]) =>
    formatDate(desde) + " – " + formatDate(hasta);
  $("#trend-window").textContent = name + " · " + range(result.periodo_anterior) + " frente a " + range(result.periodo_actual);
  $("#trend-results").replaceChildren(
    trendGroup("Subidas", result.subidas, "up", metric),
    trendGroup("Bajadas", result.bajadas, "down", metric),
  );
}
