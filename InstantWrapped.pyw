"""Panel de Windows. Solo ejecuta acciones locales elegidas por el propietario."""
import os
import http.client
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
from threading import Thread
import tkinter as tk
from tkinter import messagebox
import webbrowser


ROOT = Path(__file__).resolve().parent
WEB = ROOT.parent / "TakeChi"
GUIDE = ROOT / "docs" / "INSTALACION.md"


def run(folder, *command, error, timeout=None):
    """Los argumentos proceden de botones fijos. No mostrar registros o claves en pantalla."""
    if not folder.is_dir():
        raise RuntimeError(f"No se encuentra la carpeta {folder.name} junto a InstantWrapped.")
    executable = shutil.which(command[0])
    if not executable:
        raise RuntimeError(f"No se encuentra {command[0]}. Revisa la instalación en Windows.")
    result = subprocess.run(
        [executable, *command[1:]], cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW,
        env={**os.environ, "ASTRO_TELEMETRY_DISABLED": "1", "GIT_TERMINAL_PROMPT": "0"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace", check=False, timeout=timeout,
    )
    if result.returncode:
        if "permission denied" in result.stdout.casefold():
            raise RuntimeError(
                "Windows ha denegado el acceso al motor de Docker. "
                "Abre Docker Desktop con tu cuenta y vuelve a intentarlo.")
        if "IW_MINIWEB_LOCAL" in result.stdout:
            raise RuntimeError("Guarda IW_MINIWEB_LOCAL=true en el .env de InstantWrapped.")
        if "publicacion_ok_panel_pendiente" in result.stdout:
            raise RuntimeError("Se importó el historial, pero falta actualizar Mi Wrapped.")
        raise RuntimeError(error)
    return result.stdout.strip()


def miniweb(action):
    if action != "parar" and not (ROOT / ".env").is_file():
        raise RuntimeError("Falta el .env de InstantWrapped. Abre la guía de instalación.")
    error = "No se pudo completar la acción. Revisa Docker Desktop, PostgreSQL y el .env de InstantWrapped."
    compose = lambda *args: run(
        ROOT, "docker", "compose", "--profile", "miniweb", *args, error=error)
    if action == "parar":
        compose("stop", "miniweb")
        return "Miniweb detenida."
    if action == "estado":
        service = compose("ps", "miniweb")
        panel = compose("exec", "-T", "miniweb", "iw", "panel", "estado")
        return "\n".join(part for part in (service, panel) if part)
    compose("config", "--quiet")
    environment = compose("config", "--environment")
    if not any(line.strip().casefold() == "iw_miniweb_local=true"
               for line in environment.splitlines()):
        raise RuntimeError("Guarda IW_MINIWEB_LOCAL=true en el .env de InstantWrapped.")
    run(ROOT, "docker", "info", "--format", "{{.ServerVersion}}",
        error="Abre Docker Desktop y espera a que inicie.")
    compose("up", "-d", "--build", "--wait", "--wait-timeout", "90", "miniweb")
    if action == "actualizar":
        compose("exec", "-T", "miniweb", "iw", "procesar", "ejecutar", "--panel")
    address = compose("port", "miniweb", "8000").splitlines()[0].strip()
    host, separator, port = address.rpartition(":")
    if not separator or host.strip("[]") != "127.0.0.1" or not port.isdigit():
        raise RuntimeError("La miniweb no está enlazada solo a 127.0.0.1. Revisa la configuración.")
    section = "#exportar" if action == "exportar" else ""
    url = f"http://127.0.0.1:{port}/miniweb/{section}"
    if not webbrowser.open(url, new=2):
        raise RuntimeError("La miniweb está lista, pero Windows no pudo abrir el navegador.")
    return {
        "abrir": "Miniweb abierta con el código local.",
        "actualizar": "Historial procesado. Consulta el informe en la miniweb.",
        "exportar": "Miniweb abierta en Exportar perfil. Descarga Tu Wrapped (.json).",
    }[action]


def incoming():
    folder = ROOT / "data" / "entrante"
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["explorer.exe", str(folder)])
    return "Copia aquí los JSON de música de una sola cuenta. Espera diez segundos antes de importar."


def demo_open():
    connection = http.client.HTTPConnection("127.0.0.1", 4321, timeout=5)
    try:
        connection.request("GET", "/instantwrapped/")
        response = connection.getresponse()
        return response.status == 200 and b'id="instantwrapped-beta"' in response.read(2_000_000)
    except (ConnectionRefusedError, TimeoutError, OSError):
        return False
    finally:
        connection.close()


def open_demo():
    if not (WEB / "node_modules" / "astro" / "package.json").is_file():
        raise RuntimeError("Instala las dependencias de TakeChi en su carpeta para abrir la demo local.")
    if not (WEB / ".env").is_file() or not (ROOT / ".env").is_file():
        raise RuntimeError("Falta un .env. Revisa la configuración local de ambos proyectos.")
    url = "http://127.0.0.1:4321/instantwrapped/"
    if not demo_open():
        run(WEB, "npm.cmd", "run", "dev:local", "--", "--background",
            error="No se pudo iniciar la demo local. Comprueba los .env y Docker Desktop.")
        if not demo_open():
            raise RuntimeError("Astro no responde en 127.0.0.1:4321. Revisa TakeChi local.")
    if not webbrowser.open(url, new=2):
        raise RuntimeError("La demo local está lista, pero Windows no pudo abrir el navegador.")
    return "Demo local abierta. Solo está disponible en este equipo."


def git(folder, *args):
    return run(folder, "git", *args, timeout=90,
               error=f"Revisa la rama de {folder.name}, la conexión y tu acceso a Git.")


def pull(folder):
    if git(folder, "status", "--porcelain"):
        raise RuntimeError("Tienes cambios locales. Guárdalos en Git antes de traer otra versión.")
    branch = git(folder, "branch", "--show-current")
    if not branch:
        raise RuntimeError("Selecciona una rama en Git antes de actualizar.")
    before = git(folder, "rev-parse", "--short", "HEAD")
    git(folder, "pull", "--ff-only", "--no-rebase", "origin", "refs/heads/" + branch)
    after = git(folder, "rev-parse", "--short", "HEAD")
    if before == after:
        return f"{folder.name} · {branch} · {after}. No hay cambios nuevos."
    return f"{folder.name} · {branch} · {after}. Reinicia la miniweb si hace falta."


def open_guide():
    if not GUIDE.is_file():
        raise RuntimeError("No se encuentra docs/INSTALACION.md en InstantWrapped.")
    subprocess.Popen(["notepad.exe", str(GUIDE)])
    return "Guía abierta en el Bloc de notas."


def main():
    window = tk.Tk()
    window.title("InstantWrapped · CUCURUCHA94")
    window.configure(bg="#101115", padx=22, pady=18)
    window.resizable(False, False)
    status = tk.StringVar(value="Los servicios siguen activos al cerrar esta ventana.")
    jobs = Queue()
    buttons = []

    def finish():
        try:
            result = jobs.get_nowait()
        except Empty:
            window.after(120, finish)
            return
        for button in buttons:
            button.configure(state=tk.NORMAL)
        window.protocol("WM_DELETE_WINDOW", window.destroy)
        status.set(result)

    def start(label, task, confirm):
        if confirm and not messagebox.askokcancel(label, confirm, parent=window):
            return
        for button in buttons:
            button.configure(state=tk.DISABLED)
        window.protocol("WM_DELETE_WINDOW", lambda: messagebox.showinfo(
            "Operación en curso", "Espera a que termine antes de cerrar.", parent=window))
        status.set(f"{label}… Puede tardar unos minutos.")

        def worker():
            try:
                jobs.put(task())
            except RuntimeError as exc:
                jobs.put(str(exc))
            except subprocess.TimeoutExpired:
                jobs.put("Git no respondió a tiempo. Comprueba tu conexión y el acceso al repositorio.")
            except OSError as exc:
                jobs.put(f"No se pudo abrir la carpeta, la guía o el navegador: {exc}")
            except Exception:
                jobs.put("No se pudo completar la acción. Consulta la guía de instalación.")

        Thread(target=worker, daemon=True).start()
        window.after(120, finish)

    def heading(title):
        tk.Label(window, text=title, bg="#101115", fg="#eef3ef", font=("Segoe UI", 13, "bold")
                 ).pack(anchor="w", pady=(8, 5))

    def row(*actions):
        frame = tk.Frame(window, bg="#101115")
        frame.pack(fill="x", pady=3)
        for label, task, *confirm in actions:
            primary = label in ("Abrir miniweb", "Exportar perfil")
            button = tk.Button(frame, text=label, font=("Segoe UI", 10, "bold" if primary else "normal"),
                               command=lambda l=label, t=task, c=confirm: start(l, t, c[0] if c else None),
                               bg="#51e88c" if primary else "#24272d", fg="#092013" if primary else "#eeeeee",
                               activebackground="#95fabb", relief="flat", padx=12, pady=8, cursor="hand2")
            button.pack(side="left", expand=True, fill="x", padx=3)
            buttons.append(button)

    heading("InstantWrapped  ·  CUCURUCHA94")
    heading("Miniweb local")
    row(("Abrir miniweb", lambda: miniweb("abrir")), ("Exportar perfil", lambda: miniweb("exportar")),
        ("Detener miniweb", lambda: miniweb("parar")))
    row(("Carpeta de entrada", incoming), ("Importar historial", lambda: miniweb("actualizar"),
        "Se procesarán los JSON de data/entrante y se actualizará el informe. Los archivos aceptados "
        "se moverán a data/procesado. Comprueba que pertenecen a la misma cuenta."))
    repos = [folder for folder in (ROOT, WEB) if (folder / ".git").exists()]

    def versions():
        lines = []
        for folder in repos:
            commit = git(folder, "rev-parse", "--short", "HEAD")
            version = git(folder, "describe", "--tags", "--always", "--dirty= (cambios locales)")
            lines.append(f"{folder.name} · {version} · {commit}")
        return "\n".join(lines)

    heading("Accesos locales")
    updates = [("Traer InstantWrapped", lambda: pull(ROOT),
                "¿Traer los cambios de la misma rama de InstantWrapped desde origin a esta copia local? "
                "Solo se actualizará si no hay cambios pendientes ni hace falta combinar versiones.")
               ] if (ROOT / ".git").exists() else []
    row(("Abrir demo", open_demo), *updates)
    secondary = [("Ver versiones", versions)] if repos else []
    row(*secondary, ("Guía", open_guide))
    feedback = tk.Label(window, textvariable=status, font=("Segoe UI", 10), width=1, height=3,
                        justify="left", anchor="w", fg="#a6eec1", bg="#101115")
    feedback.pack(fill="x", pady=(10, 0))
    feedback.bind("<Configure>", lambda event: feedback.configure(wraplength=event.width - 6))
    window.mainloop()


if __name__ == "__main__":
    main()
