import { $ } from "./display";
import { updateHelp } from "./config";

const messages: Record<number, string> = {
  403: "Abre la miniweb en 127.0.0.1 o localhost.",
  404: "La descarga requiere el servicio local miniweb con IW_MINIWEB_LOCAL=true.",
  409: "Actualiza el historial antes de descargarlo. " + updateHelp,
  413: "El archivo supera 128 MiB. Exporta un periodo más corto con docker compose exec miniweb iw exportar --desde AAAA-MM-DD.",
  422: "Recarga la página para usar la última versión de la miniweb.",
  429: "Demasiadas consultas. Vuelve a intentarlo en un minuto.",
  503: "La instancia está ocupada o no puede consultar PostgreSQL.",
};

async function downloadFile() {
  const response = await fetch("/miniweb/exportar", {
    method: "POST", mode: "same-origin", cache: "no-store",
    headers: { "X-InstantWrapped": "miniweb" },
  });
  if (!response.ok) throw new Error(messages[response.status] ?? "No se pudo crear el archivo. Comprueba el procesamiento local.");
  const file = await response.blob();
  if (!file.size || !file.type.startsWith("application/json")) throw new Error("La instancia no devolvió un JSON válido.");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = "tu-wrapped.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30_000);
  return link.download;
}

export function initDownload() {
  const button = $<HTMLButtonElement>("#export-profile");
  const label = button.textContent;
  const notice = $("#export-status");
  button.onclick = async () => {
    if (button.disabled) return;
    button.disabled = true;
    button.textContent = "Preparando la descarga…";
    notice.dataset.kind = "info";
    notice.textContent = "Generando el archivo en tu equipo. Puede tardar unos instantes.";
    try {
      const file = await downloadFile();
      notice.textContent = "Descarga solicitada. Busca " + file + " en tus descargas y ábrelo en el paso 2.";
    } catch (error) {
      notice.dataset.kind = "error";
      notice.textContent = error instanceof Error && !(error instanceof TypeError)
        ? error.message : "No se pudo conectar con la miniweb local. Comprueba que sigue abierta y vuelve a intentarlo.";
    } finally {
      button.disabled = false;
      button.textContent = label;
    }
  };
}
