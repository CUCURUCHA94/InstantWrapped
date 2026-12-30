import type { Dato } from "./types";

export const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const numberFormat = new Intl.NumberFormat("es-ES");

export function formatNumber(value: number): string {
  return numberFormat.format(value);
}

export function formatDate(value: string): string {
  const date = new Date(`${value.slice(0, 10)}T12:00:00`);
  return new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short", year: "numeric" }).format(date);
}

export function formatDuration(ms: number): string {
  if (ms === 0) return "0 s";
  if (ms < 1000) return "<1 s";
  if (ms < 60_000) return `${formatNumber(Math.round(ms / 1000))} s`;
  const minutes = Math.round(ms / 60_000);
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 1) return `${formatNumber(minutes)} min`;
  return rest ? `${formatNumber(hours)} h ${rest} min` : `${formatNumber(hours)} h`;
}

export function displayDatum(value: number | string, unit?: Dato["unidad"]): string {
  if (typeof value === "string") return value;
  if (unit === "ms") return formatDuration(value);
  if (unit === "porcentaje") return `${formatNumber(value)}%`;
  if (unit === "puntos") return `${formatNumber(value)} puntos`;
  return formatNumber(value);
}
