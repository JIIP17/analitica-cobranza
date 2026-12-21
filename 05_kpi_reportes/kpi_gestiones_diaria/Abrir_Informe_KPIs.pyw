"""Lanzador de la página del informe de KPIs de gestiones diarias, sin ventana negra (ANALISIS-030, pedido de Analista, 2026-10-31).

Se abre con doble clic en Abrir_Informe_KPIs.vbs, que lo corre con el pythonw de la consola. Busca un Python que
tenga lo que usa la página (flask, pandas, openpyxl y pymysql), empezando por el mismo `python` de la consola (el del
.bat); la arranca en segundo plano con su pythonw, espera a que responda y abre el navegador. La página se apaga sola
al cerrar su pestaña. Lo que pasa queda en app_informe_kpis.log (qué Python se probó y cuál se usó); si no arranca,
sale una ventanita con el error. Para ver todo en una ventana negra, usar Lanzar_Informe_KPIs.bat.

Si a este archivo lo abre el Python de la Microsoft Store (doble clic en el .pyw), lo que ese Python arranca no ve
los paquetes del Python de la consola: entonces le pide al Explorador de Windows que abra el .vbs y termina.

Con --crear-acceso-directo (lo usa Crear_Acceso_Directo_Informe.bat) crea o rehace «Informe de KPIs.lnk» en esta
carpeta: el pythonw del Python de la consola con este archivo. Se vuelve a correr si se mueve la carpeta o se
actualiza Python.
"""
import ntpath
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser

CARPETA = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(CARPETA, "app_informe_kpis.py")
HOST, PUERTO = "127.0.0.1", 5003
URL = f"http://{HOST}:{PUERTO}/"
REGISTRO = os.path.join(CARPETA, "app_informe_kpis.log")
VBS = os.path.join(CARPETA, "Abrir_Informe_KPIs.vbs")
ACCESO = os.path.join(CARPETA, "Informe de KPIs.lnk")
TITULO = "Informe de KPIs de gestiones diarias"
ESPERA = 90   # segundos como máximo para que la página responda (la primera vez pandas tarda en cargar)
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NECESARIOS = ("flask", "pandas", "openpyxl", "pymysql")
PRUEBA = ("import importlib.util as u, sys; "
          f"faltan = [m for m in {NECESARIOS!r} if u.find_spec(m) is None]; "
          "print(', '.join(faltan)); sys.exit(1 if faltan else 0)")


def aviso(texto: str) -> None:
    """Ventanita de error (con pythonw no hay consola donde escribir)."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, TITULO, 0x10 | 0x40000)   # icono de error, siempre encima
    except Exception:   # fuera de Windows (pruebas)
        print(texto, file=sys.stderr)


def abierta() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PUERTO)) == 0


def empaquetado() -> bool:
    """True si a este lanzador lo abrió el Python de la Microsoft Store."""
    return "\\windowsapps\\" in sys.executable.lower()


def correr(cmd, timeout=60):
    """(código, salida) de un comando corto, sin ventana. Código None si no se pudo correr."""
    try:
        r = subprocess.run(cmd, cwd=CARPETA, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"), stdin=subprocess.DEVNULL,
                           timeout=timeout, creationflags=SIN_VENTANA)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"{type(e).__name__}: {e}"


def candidatos(diag: list) -> list:
    """Pythons a probar, en orden: el `python` de la consola (el mismo del .bat), el del PATH y el del lanzador."""
    vistos = []
    if os.name == "nt":   # se le pregunta a la consola: así se encuentra igual que en el .bat
        cod, salida = correr(["cmd", "/d", "/c", "python", "-c", "import sys; print(sys.executable)"])
        diag.append(f"python de la consola: {salida or '(sin respuesta)'}")
        lineas = [l.strip() for l in salida.splitlines() if l.strip()]
        if cod == 0 and lineas and lineas[-1].lower().endswith(".exe"):
            vistos.append(lineas[-1])
    en_path = shutil.which("python")
    diag.append(f"python en el PATH: {en_path or '(no hay)'}")
    if en_path:
        vistos.append(en_path)
    propio = sys.executable
    if os.path.basename(propio).lower() == "pythonw.exe":
        propio = os.path.join(os.path.dirname(propio), "python.exe")
    vistos.append(propio)
    unicos = []
    for p in vistos:
        if p and all(os.path.normcase(p) != os.path.normcase(u) for u in unicos):
            unicos.append(p)
    return unicos


def elegir_python(diag: list):
    """El primer candidato que tiene todo lo necesario, o None."""
    for python in candidatos(diag):
        cod, salida = correr([python, "-c", PRUEBA])
        diag.append(f"  {python}: " + ("tiene todo" if cod == 0 else f"le falta {salida or '(no respondió)'}"))
        if cod == 0:
            return python
    return None


def sin_ventana(python: str) -> str:
    """pythonw.exe al lado (corre sin ventana) si existe; si no, el mismo python (con la ventana oculta)."""
    if os.name != "nt":
        return python
    pythonw = ntpath.join(ntpath.dirname(python), "pythonw.exe")
    return pythonw if os.path.lexists(pythonw) else python


def lanzar_servidor(python: str, registro):
    return subprocess.Popen([python, "-u", APP, "--sin-navegador"], cwd=CARPETA, stdin=subprocess.DEVNULL,
                            stdout=registro, stderr=subprocess.STDOUT,
                            env=dict(os.environ, PYTHONIOENCODING="utf-8"), creationflags=SIN_VENTANA)


def final_del_registro(lineas: int = 12) -> str:
    try:
        with open(REGISTRO, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-lineas:]).strip()
    except OSError:
        return ""


def arrancar() -> bool:
    """Arranca la página en segundo plano y espera a que responda. False si no arrancó (ya se avisó)."""
    diag = [f"Lanzador: {sys.executable}"]
    python = elegir_python(diag)
    if python is None:
        with open(REGISTRO, "w", encoding="utf-8") as registro:
            registro.write("\n".join(diag) + "\n")
        consejo = ("Lo abrió el Python de la Microsoft Store, que no ve los paquetes del Python de la consola: "
                   "abre Abrir_Informe_KPIs.vbs." if empaquetado() else
                   "Abre Lanzar_Informe_KPIs.bat una vez (instala flask si falta) y vuelve a intentar.")
        aviso(f"No se encontró un Python con {', '.join(NECESARIOS)}.\n\n" + "\n".join(diag) + "\n\n" + consejo)
        return False
    usado = sin_ventana(python)
    with open(REGISTRO, "w", encoding="utf-8") as registro:
        registro.write("\n".join(diag + [f"Python usado: {usado}", ""]) + "\n")
        registro.flush()
        try:
            proceso = lanzar_servidor(usado, registro)
        except OSError as e:   # pythonw no arrancó: el mismo Python con la ventana oculta
            if usado == python:
                raise
            registro.write(f"{usado} no arrancó ({e}); se usa {python}\n")
            registro.flush()
            usado = python
            proceso = lanzar_servidor(usado, registro)
    limite = time.monotonic() + ESPERA
    while not abierta():
        if proceso.poll() is not None:
            time.sleep(1)   # terminó: si otra copia ya abrió la página (doble clic dos veces), está bien
            if abierta():
                return True
            aviso(f"No se pudo abrir la página del informe.\n\nPython usado: {usado}\n\n" + final_del_registro()
                  + "\n\nPara ver todo el detalle, abre Lanzar_Informe_KPIs.bat.")
            return False
        if time.monotonic() > limite:
            aviso(f"La página del informe no respondió en {ESPERA} segundos.\n\nPython usado: {usado}\n\n"
                  + final_del_registro())
            return False
        time.sleep(0.3)
    return True


def comillas_ps(texto: str) -> str:
    """Texto entre comillas simples de PowerShell (una comilla simple se escribe doble)."""
    return "'" + texto.replace("'", "''") + "'"


def crear_acceso_directo() -> int:
    """Crea o rehace «Informe de KPIs.lnk» aquí: pythonw de este Python (el de la consola) + este lanzador."""
    if empaquetado():
        print("Este Python es el de la Microsoft Store: el acceso directo no funcionaría. "
              "Corre Crear_Acceso_Directo_Informe.bat (usa el Python de la consola).")
        return 1
    python = sys.executable
    cod, salida = correr([python, "-c", PRUEBA])
    if cod != 0:
        print(f"A este Python ({python}) le falta {salida or 'algo'}: el acceso directo no se crea.")
        return 1
    pythonw = sin_ventana(python)
    lanzador = os.path.abspath(__file__)
    ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + comillas_ps(ACCESO) + "); "
          "$s.TargetPath = " + comillas_ps(pythonw) + "; "
          "$s.Arguments = " + comillas_ps(f'"{lanzador}"') + "; "
          "$s.WorkingDirectory = " + comillas_ps(CARPETA) + "; "
          "$s.Description = " + comillas_ps("Informe de KPIs de gestiones diarias: abre la página sin ventana negra") + "; "
          "$s.Save()")
    cod, salida = correr(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
    if cod != 0 or not os.path.isfile(ACCESO):
        print(f"No se pudo crear el acceso directo: {salida or 'PowerShell no respondió'}")
        return 1
    print(f"Listo: acceso directo «Informe de KPIs» en {CARPETA}\n"
          f"  Destino: \"{pythonw}\" \"{lanzador}\"\n"
          "Puedes copiarlo al escritorio. Si mueves la carpeta o actualizas Python, vuelve a correr "
          "Crear_Acceso_Directo_Informe.bat.")
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--crear-acceso-directo" in argv:
        return crear_acceso_directo()
    if abierta():   # ya está corriendo: solo se abre otra pestaña
        webbrowser.open(URL)
        return 0
    if empaquetado() and "--desde-vbs" not in argv and os.path.isfile(VBS):
        subprocess.Popen(["explorer.exe", VBS])   # el Explorador abre el .vbs fuera del Python de la Tienda
        return 0
    if not arrancar():
        return 1
    webbrowser.open(URL)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:   # sin consola: cualquier error se muestra en la ventanita
        aviso(f"No se pudo abrir la página del informe: {type(e).__name__}: {e}")
        sys.exit(1)
