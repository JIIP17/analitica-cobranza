# =============================================================================
# correr_prioridades_noche.py — corrida nocturna única de prioridades (TAREA-067, Analista 2026-11-03)
# -----------------------------------------------------------------------------
# Analista: «todo en la noche de 8pm a 6am» · «puede que de golpe solo la prenda a las 11 pm … ¿correría Cartera_A y luego las
# otras? … hay que tener cuidado» · «me quedé dormido … ya son 7 o 9 am … ¿no correrá nada automáticamente?» ·
# respuesta al plan: «si mucho mejor excelente».
#
# La llama la tarea «Prioridades noche» cada 30 minutos (todo el día) y al iniciar sesión. Cada vez:
#   1. Calcula la noche que toca: de 20:00 a 23:59 → hoy; de 00:00 a 19:59 → ayer. El domingo no se gestiona: la noche
#      del domingo es la del sábado (igual que correr_nocturno.ps1 de Cartera_A).
#   2. Toma el CANDADO (un archivo). Si otra corrida lo tiene, sale sin hacer nada. run_pipeline.py a mano también lo
#      respeta. Un candado de más de 4 horas o de un proceso que ya no existe se da por abandonado.
#   3. Corre EN FILA lo que falte de esa noche: CARTERA_A → CARTERA_C → CARTERA_B. Cada una corre una sola vez por noche
#      (queda anotada como hecha); si una falla, las demás siguen y la que falló se reintenta en la siguiente vuelta
#      (máximo 6 intentos por noche). Aviso a Analista al 2.º fallo, al 6.º y cuando se recupera.
#        CARTERA_A     : app_modelo_cartera_a\correr_nocturno.ps1 (corte 23:59:59 de la noche; escribe P1–P4/Score).
#        CARTERA_A_TEL : TAREA-090 B' (Analista 2026-11-24: «luego hay q aplicar la B' (en la noche ya dentro del proceso)»). Score de
#                     teléfonos de Cartera_A en telefono.Score, como CARTERA_B y Cartera_C, en una entrada APARTE (ronda 2, Revision-090-04):
#                     solo corre cuando CARTERA_A ya quedó OK y guardado, así un fallo o un corte aquí nunca repite el modelo.
#                     Pasos: master_strategy.py 57 2 → (base nueva en la carpeta exacta de la noche) → 03_scoring_telefonos.py
#                     CARTERA_A → 05_escribir_score_telefono.py CARTERA_A --carpeta <la de la noche>. Máximo 2 intentos por noche;
#                     aviso en cada fallo (no se ve afectada ninguna otra cartera). La carpeta es la MISMA que usa el modelo
#                     (EMPRESA_DIR_CARTERA_A resuelta como rutas_cartera_a.ps1, Revision-090-02). Apagar sin reinstalar: EMPRESA_NOCHE_SCORE_CARTERA_A=no.
#        CARTERA_C : master_strategy.py 19 2 → 00_motor_priorizacion.py CARTERA_C → 03_scoring_telefonos.py
#                     CARTERA_C → 04_escribir_prioridades.py CARTERA_C → 05_escribir_score_telefono.py CARTERA_C
#                     (TAREA-076: score de teléfonos en telefono.Score; opcional: si falla, la cartera queda OK).
#        CARTERA_B        : lo mismo con 50 / CARTERA_B, pero master_strategy.py 50 3 (TAREA-076: rehace la base de teléfonos cada
#                     noche, 1-6 s, así no se congela) y al final 05_escribir_score_telefono.py CARTERA_B (score de teléfonos
#                     en telefono.Score para el equipo). Si el 05 falla, CARTERA_B igual queda OK y se avisa.
#   4. De día (07:00 a 19:59) la escritura va por lotes con pausas (--pausa) para no frenar Crm_Sistema.
# Estado, candado y registro en %LOCALAPPDATA%\EMPRESA\prioridades_noche\ (fuera de la carpeta de código y de OneDrive).
# TAREA-072 (ANALISIS-061/062/063, Analista 2026-11-13): Windows frena ~2–2.6x a los procesos SIN ventana lanzados por la tarea
# (pythonw, conhost --headless, VBS oculto). Por eso los pasos se lanzan con python.exe en una consola NUEVA MINIMIZADA y
# sin quitar el foco (solo un ícono en la barra mientras corre la noche): medido 1.0–1.1x de python.exe con ventana.
# La tarea sigue lanzando este archivo con pythonw (la revisión de cada 30 min no abre nada). Vuelta atrás sin
# reinstalar: variable de entorno EMPRESA_NOCHE_VENTANA=no (pasos sin ventana, como antes).
# TAREA-072 (Analista 2026-11-19: «quiero corregir ese error» · «debes sí o sí incluirla»), 4 arreglos:
#   1. SIN FRENO: cada paso pide a Windows que no lo frene por ahorro de energía (EcoQoS; ANALISIS-064 ronda 2: 4.3x más
#      lento sin esto, aunque esté enchufada). Al hijo directo se lo pide este archivo; a los nietos (alarmas, pagos,
#      telefonos1 de master_strategy) se lo pide _sin_freno\sitecustomize.py, que se carga vía PYTHONPATH. Apagar sin
#      reinstalar: EMPRESA_NOCHE_SIN_FRENO=no.
#   2. TIEMPO MÁXIMO por paso (Cartera_A 30 min, los demás 90): si se pasa, se corta el paso (código 124) y la cartera
#      queda como falla, para que se reintente en la siguiente vuelta en vez de colgar la noche.
#   3. «¿Sigue viva la corrida?» con la API de Windows (OpenProcess) y no con tasklist: el 18-11 la corrida murió a las
#      ~21:26 y las vueltas la vieron «viva» 4 horas (tasklist fallaba y eso contaba como vivo). También descarta un
#      PID reutilizado por otro proceso más nuevo que el candado.
#   4. Errores del lanzador al registro: excepción con traceback y caída fatal (faulthandler) en
#      prioridades_noche_fallas.log; cada paso anota la hora en que empieza.
# TAREA-072 / ANALISIS-073 (Analista 2026-11-20: «si»): la noche 19-11 la base no respondió de 20:00 a ~23:00 (2003, timed out)
#   y se gastaron los 6 intentos; cuando volvió, ya no se reintentaba. Ahora, si el paso que falla dejó en el registro
#   un error de CONEXIÓN a MySQL (2003/2005/2006/2013), la cartera queda «SIN_CONEXION» y ese intento NO cuenta: se
#   sigue probando cada 30 min hasta que cambie la noche (20:00), como cualquier otra falla. Aviso a Analista al primer
#   corte de la noche y cuando se recupera. Al quedar OK se borra el «codigo» de la falla anterior.
# Uso manual: python correr_prioridades_noche.py [--ahora "2026-11-03 21:00"] [--solo CARTERA_A,CARTERA_B] [--revisar]
# =============================================================================
import argparse
import ctypes
import faulthandler
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADO_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "EMPRESA", "prioridades_noche")
# TAREA-085 (Analista, 21-11-2026): desde la copia de GitHub (C:\EMPRESA_SCRIPTS) el modelo está en ..\modelos\cartera_a; si esa carpeta no
# está (la carpeta Scripts de siempre), se usa la ruta de antes. EMPRESA_DIR_APP_CARTERA_A sigue ganando sobre las dos.
_CARTERA_A_REPO = os.path.join(os.path.dirname(AQUI), "modelos", "cartera_a")
APP_CARTERA_A = (os.environ.get("EMPRESA_DIR_APP_CARTERA_A") or
              (_CARTERA_A_REPO if os.path.isfile(os.path.join(_CARTERA_A_REPO, "correr_nocturno.ps1")) else
               os.path.join(os.path.dirname(AQUI), "CARTERA_A", "Proyecto_Cartera_A", "app_modelo_cartera_a")))
# TAREA-090 B': CARTERA_A_TEL (score de teléfonos de Cartera_A) va justo después de CARTERA_A. EMPRESA_NOCHE_SCORE_CARTERA_A=no lo apaga.
SCORE_TEL_CARTERA_A = os.environ.get("EMPRESA_NOCHE_SCORE_CARTERA_A", "si").strip().lower() not in ("no", "0", "false")
CARTERA_A_TEL = "CARTERA_A_TEL"
ORDEN = ["CARTERA_A"] + ([CARTERA_A_TEL] if SCORE_TEL_CARTERA_A else []) + ["CARTERA_C", "CARTERA_B"]
ID_CARTERA = {"CARTERA_C": "19", "CARTERA_B": "50"}
MAX_INTENTOS_TEL = 2                 # CARTERA_A_TEL: 2 intentos por noche (el 05 escribe valores absolutos: repetir es seguro)
NOMBRE_CARTERA_A = "57-Cartera_A"      # etiqueta de la carpeta del día (master_strategy: «Estrategia DD-MM (57-Cartera_A)»)
# TAREA-076 (Analista 2026-11-05): CARTERA_B va sin base congelada (PASOS 3: rehace la base cada noche) y escribe el score de
# teléfonos en telefono.Score. El 05 es OPCIONAL: si falla, la cartera igual queda OK (se anota y se avisa).
PASOS_MASTER = {"CARTERA_C": "2", "CARTERA_B": "3"}
SCORE_TELEFONO = {"CARTERA_C", "CARTERA_B"}   # CARTERA_B corre al final: en deudores de las dos carteras queda su valor
OPCIONALES = {"05_escribir_score_telefono.py"}
MAX_INTENTOS = 6
CANDADO_VIEJO_H = 4
PAUSA_DIA = 0.2
# TAREA-072: pasos con python.exe en consola minimizada (ver cabecera). EMPRESA_NOCHE_VENTANA=no → como antes.
CON_VENTANA = os.name == "nt" and os.environ.get("EMPRESA_NOCHE_VENTANA", "si").strip().lower() not in ("no", "0", "false")
_PY_CONSOLA = os.path.join(os.path.dirname(sys.executable), "python.exe")
PY = _PY_CONSOLA if CON_VENTANA and os.path.exists(_PY_CONSOLA) else sys.executable
# TAREA-072 (19-11): arreglos 1 y 2 (ver cabecera)
SIN_FRENO = os.name == "nt" and os.environ.get("EMPRESA_NOCHE_SIN_FRENO", "si").strip().lower() not in ("no", "0", "false")
DIR_SIN_FRENO = os.path.join(AQUI, "_sin_freno")
TIEMPO_MAX_MIN = {"correr_nocturno.ps1": 30}
TIEMPO_MAX_DEF_MIN = 90
CODIGO_TIEMPO = 124
HORA_TARDE = 8      # TAREA-070: desde las 08:00 del día siguiente las asesoras ya gestionan: la corrida queda marcada «tarde»
# ANALISIS-073: errores de conexión a la base (no de datos ni de código). Se buscan SOLO en el error con que TERMINÓ el paso
# (su última línea en el registro, sin el «(Background on this error …)» de SQLAlchemy). Ronda 2 (Revision-073-01): un aviso
# de conexión recuperado dentro del paso no cuenta, y solo valen los códigos de «error no controlado»: 1 (excepción de
# Python) y 5 (Cartera_A: no se pudo leer la fuente, antes de escribir nada). Nunca son de conexión: 124 (tiempo agotado),
# 6 y 7 del 04/05 (escritura fallida y restaurada / restauración fallida), ni los cortes del proceso (Ctrl+C, etc.).
SIN_CONEXION = "SIN_CONEXION"
CODIGOS_CONEXION = {1, 5}
CODIGO_RESTAURACION_FALLIDA = 7      # 04/05: falló la escritura y también la restauración (respaldo conservado)
MARCAS_CONEXION = ("(2003,", "(2005,", "(2006,", "(2013,", "Can't connect to MySQL server",
                   "Lost connection to MySQL server", "MySQL server has gone away", "Unknown MySQL server host")


def ruta(nombre):
    os.makedirs(ESTADO_DIR, exist_ok=True)
    return os.path.join(ESTADO_DIR, nombre)


def log(texto):
    linea = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {texto}"
    print(linea, flush=True)
    try:
        with open(ruta("prioridades_noche.log"), "a", encoding="utf-8") as fh:
            fh.write(linea + "\n")
    except OSError:
        pass


def noche_de(ahora):
    fecha = ahora.date() if ahora.hour >= 20 else ahora.date() - timedelta(days=1)
    if fecha.weekday() == 6:      # domingo → sábado
        fecha -= timedelta(days=1)
    return fecha.isoformat()


# ----------------------------------------------------------------------------- candado
def _pid_vivo_windows(pid, desde=None):
    """TAREA-072 (19-11): OpenProcess + GetExitCodeProcess (antes tasklist: si fallaba, daba «vivo»).
    Si el proceso nació más de 2 min después del candado, es otro que reutilizó el PID: no cuenta."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, int(pid))                     # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ctypes.get_last_error() == 5                         # acceso denegado = existe (de otro usuario)
    try:
        codigo = ctypes.c_ulong()
        if k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(codigo)) and codigo.value != 259:   # 259 = STILL_ACTIVE
            return False
        if desde is not None:
            ft = [ctypes.c_ulonglong() for _ in range(4)]           # creación, salida, kernel, usuario (FILETIME)
            if k.GetProcessTimes(ctypes.c_void_p(h), *[ctypes.byref(x) for x in ft]):
                creado = datetime.fromtimestamp(ft[0].value / 1e7 - 11644473600)
                if creado > desde + timedelta(minutes=2):
                    return False
        return True
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


def _pid_vivo(pid, desde=None):
    if not pid:
        return False
    if os.name == "nt":
        try:
            return _pid_vivo_windows(pid, desde)
        except Exception:
            return True                                             # sin dato: se respeta el tope de CANDADO_VIEJO_H
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def candado_ocupado(ahora=None):
    """(True, detalle) si hay una corrida en curso; un candado abandonado no cuenta."""
    p = ruta("prioridades_noche.lock")
    if not os.path.exists(p):
        return False, ""
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        d = {}
    desde = datetime.fromisoformat(d.get("desde", "2000-01-01T00:00:00"))
    ahora = ahora or datetime.now()
    if ahora - desde > timedelta(hours=CANDADO_VIEJO_H) or not _pid_vivo(d.get("pid"), desde):
        return False, f"candado abandonado (pid {d.get('pid')}, desde {desde:%Y-%m-%d %H:%M})"
    return True, f"corrida en curso desde {desde:%H:%M} (pid {d.get('pid')})"


def tomar_candado(ahora):
    ocupado, detalle = candado_ocupado(ahora)
    if ocupado:
        return False, detalle
    p = ruta("prioridades_noche.lock")
    if detalle:
        log(f"Se toma un {detalle}.")
        try:
            os.remove(p)
        except OSError:
            pass
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False, "otra corrida tomó el candado al mismo tiempo"
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"pid": os.getpid(), "desde": ahora.isoformat(timespec="seconds")}, fh)
    return True, ""


def soltar_candado():
    try:
        os.remove(ruta("prioridades_noche.lock"))
    except OSError:
        pass


# ----------------------------------------------------------------------------- estado por noche
def leer_estado(noche):
    p = ruta(f"estado_{noche}.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {"noche": noche, "carteras": {}}


def guardar_estado(est):
    p = ruta(f"estado_{est['noche']}.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(est, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


# ----------------------------------------------------------------------------- avisos
def avisar(titulo, texto):
    marca = f"{datetime.now():%Y-%m-%d %H:%M}"
    log(f"[AVISO] {titulo} · {texto}")
    try:
        escritorio = os.path.join(os.path.expanduser("~"), "Desktop")
        with open(os.path.join(escritorio, "ALERTA_PRIORIDADES.txt"), "w", encoding="utf-8-sig") as fh:
            fh.write(f"{marca} · {titulo}\r\n\r\n{texto}\r\n\r\nRegistro: {ruta('prioridades_noche.log')}\r\n"
                     "(Lo deja la corrida nocturna de prioridades; se reemplaza con cada aviso.)")
    except OSError:
        pass
    if os.name == "nt":
        t = titulo.replace("'", "''"); x = texto.replace("'", "''")
        ps = ("try{[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null;"
              "[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]|Out-Null;"
              "$t=[System.Security.SecurityElement]::Escape('" + t + "');$x=[System.Security.SecurityElement]::Escape('" + x + "');"
              "$xml=New-Object Windows.Data.Xml.Dom.XmlDocument;"
              "$xml.LoadXml(\"<toast><visual><binding template=`\"ToastGeneric`\"><text>$t</text><text>$x</text></binding></visual></toast>\");"
              "$app='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
              "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))}catch{}")
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30)
        except Exception:
            pass


# ----------------------------------------------------------------------------- pasos
def texto_falla_05(codigo):
    """Qué pasó con telefono.Score según el código del 05 (TAREA-090 r2, Revision-090-05). Con 124 el lanzador cortó el
    proceso: los lotes ya escritos quedan (telefono es MyISAM) y la restauración no llegó a correr."""
    if codigo == CODIGO_RESTAURACION_FALLIDA:
        return "pudo quedar a medias (restauración fallida; respaldo conservado)"
    if codigo == CODIGO_TIEMPO:
        return ("pudo quedar a medias: se cortó por tiempo durante la escritura y no llegó a restaurar (el respaldo "
                "respaldo_telefono_score_*.csv quedó en la carpeta del día; la próxima noche vuelve a escribir todo)")
    if codigo == 6:
        return "falló la escritura y se restauró (verificado en la principal)"
    if codigo == 3:
        return "no se escribió nada: faltó una condición previa (archivo del 03, campaña del mes)"
    if codigo == 8:
        return ("se restauró lo nuestro, pero otro proceso había cambiado algunos teléfonos: se dejaron sin tocar; hay que "
                "conciliar con conflictos_telefono_score_*.csv de la carpeta del día")
    # TAREA-090 r3 (Revision-090-19): con otros códigos no se sabe si llegó a escribir
    return "estado por verificar (revisa el registro y si quedó respaldo_telefono_score_*.csv en la carpeta del día)"


def resolver_dir_cartera_a(app_dir=None):
    """TAREA-090 r2 (Revision-090-01/02). Carpeta ESTRATEGIA_DIARIA de Cartera_A resuelta IGUAL que rutas_cartera_a.ps1 del modelo:
    primero la variable de entorno EMPRESA_DIR_CARTERA_A; si no, la ÚLTIMA línea EMPRESA_DIR_CARTERA_A= del .env de la carpeta del
    modelo (APP_CARTERA_A, que respeta EMPRESA_DIR_APP_CARTERA_A), sin comillas dobles ni simples. Devuelve (ruta, motivo): ruta
    None si no hay o no existe (el modelo, sin ruta, guarda en salidas/: no hay carpeta del día). Nunca lanza error."""
    app_dir = app_dir or APP_CARTERA_A
    val = (os.environ.get("EMPRESA_DIR_CARTERA_A") or "").strip()
    if not val:
        try:
            with open(os.path.join(app_dir, ".env"), encoding="utf-8-sig", errors="replace") as fh:
                for linea in fh:
                    k, sep, v = linea.partition("=")
                    if sep and k.strip().upper() == "EMPRESA_DIR_CARTERA_A":   # r3 (Revision-090-17): PowerShell no distingue
                        val = v.strip()          # la última gana, como Select-Object -Last 1
        except OSError as e:
            return None, f"no se pudo leer el .env del modelo ({type(e).__name__})"
    val = val.strip().strip('"').strip("'")
    val = os.path.normpath(val) if val else val      # r3 (Revision-090-17): sin barra final («...\ESTRATEGIA_DIARIA\»)
    if not val:
        return None, "el modelo no tiene EMPRESA_DIR_CARTERA_A (guarda en salidas/): no hay carpeta del día"
    if not os.path.isdir(val):
        return None, f"no existe la carpeta de Cartera_A ({val})"
    if os.path.basename(val).upper() != "ESTRATEGIA_DIARIA":
        return None, f"EMPRESA_DIR_CARTERA_A no termina en ESTRATEGIA_DIARIA ({val})"
    return val, ""


def carpeta_cartera_a_noche(diaria, noche):
    """Carpeta exacta de la noche: <ESTRATEGIA_DIARIA>/AAAA-MM/Estrategia DD-MM (57-Cartera_A)."""
    d = datetime.strptime(noche, "%Y-%m-%d")
    return os.path.join(diaria, f"{d:%Y-%m}", f"Estrategia {d:%d-%m} ({NOMBRE_CARTERA_A})")


def pasos_de(cartera, de_dia):
    py = [PY, "-X", "utf8"]
    if cartera == "CARTERA_A":
        return [["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 os.path.join(APP_CARTERA_A, "correr_nocturno.ps1")]]
    cid = ID_CARTERA[cartera]
    esc = py + [os.path.join(AQUI, "04_escribir_prioridades.py"), cartera]
    if de_dia:
        esc += ["--pausa", str(PAUSA_DIA)]
    pasos = [py + [os.path.join(AQUI, "master_strategy.py"), cid, PASOS_MASTER.get(cartera, "2")],
             py + [os.path.join(AQUI, "00_motor_priorizacion.py"), cartera],
             py + [os.path.join(AQUI, "03_scoring_telefonos.py"), cartera],
             esc]
    if cartera in SCORE_TELEFONO:
        tel = py + [os.path.join(AQUI, "05_escribir_score_telefono.py"), cartera]
        if de_dia:
            tel += ["--pausa", str(PAUSA_DIA)]
        pasos.append(tel)
    return pasos


def _sin_freno(handle):
    """TAREA-072 (19-11): pide a Windows que no frene el proceso (ProcessPowerThrottling, EXECUTION_SPEED apagado).
    Medido en la ANALISIS-064 (caso H_ac_sinfreno: 1.64 s por vuelta contra 7.09 s). Devuelve el resultado para el registro."""
    if not SIN_FRENO or not handle:
        return "no pedido"
    try:
        class _Freno(ctypes.Structure):
            _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]
        s = _Freno(1, 0x1, 0x0)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        ok = k.SetProcessInformation(ctypes.c_void_p(handle), 4, ctypes.byref(s), ctypes.sizeof(s))
        return "aceptado" if ok else f"rechazado (error {ctypes.get_last_error()})"
    except Exception as e:
        return f"no se pudo ({type(e).__name__})"


def _entorno_paso():
    """Entorno de cada paso: con SIN_FRENO, _sin_freno va primero en PYTHONPATH (sitecustomize para los nietos)."""
    env = dict(os.environ)
    if SIN_FRENO and os.path.isdir(DIR_SIN_FRENO):
        env["PYTHONPATH"] = DIR_SIN_FRENO + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def tiempo_max_s(cmd):
    nombre = next((c.replace("\\", "/").rsplit("/", 1)[-1] for c in cmd if c.endswith((".py", ".ps1"))), "")
    return 60 * TIEMPO_MAX_MIN.get(nombre, TIEMPO_MAX_DEF_MIN)


def ejecutar_paso(cmd):
    """Corre un paso con su salida al registro. Devuelve el código de salida (124 si se pasó del tiempo máximo)."""
    limite = tiempo_max_s(cmd)
    with open(ruta("prioridades_noche.log"), "a", encoding="utf-8") as fh:
        fh.write(f"\n----- [{datetime.now():%Y-%m-%d %H:%M:%S}] {' '.join(os.path.basename(c) if os.sep in c else c for c in cmd)}\n")
        fh.flush()
        p = subprocess.Popen(cmd, cwd=AQUI, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             env=_entorno_paso(), **opciones_ventana())
        if SIN_FRENO:
            fh.write(f"sin freno: {_sin_freno(int(getattr(p, '_handle', 0) or 0))}\n")
            fh.flush()
        try:
            return p.wait(timeout=limite)
        except subprocess.TimeoutExpired:
            p.kill()
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                pass
            fh.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] TIEMPO AGOTADO: el paso pasó de {limite // 60} min y se cortó (código {CODIGO_TIEMPO}).\n")
            fh.flush()
            return CODIGO_TIEMPO


def opciones_ventana():
    """TAREA-072: cómo se abre cada paso en Windows.
    CON_VENTANA: consola nueva MINIMIZADA y sin foco (SW_SHOWMINNOACTIVE = 7). Sin ventana Windows lo frena ~2–2.6x.
    Si no (EMPRESA_NOCHE_VENTANA=no): CREATE_NO_WINDOW, como antes de la TAREA-072."""
    if os.name != "nt":
        return {}
    if not CON_VENTANA:
        return {"creationflags": 0x08000000}                       # CREATE_NO_WINDOW
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 7                                              # SW_SHOWMINNOACTIVE: solo el ícono, sin foco
    return {"creationflags": 0x00000010, "startupinfo": si}         # CREATE_NEW_CONSOLE


SIN_CAMPANA = "SIN_CAMPANA"


def _tam_registro():
    try:
        return os.path.getsize(ruta("prioridades_noche.log"))
    except OSError:
        return 0


def error_final(desde, hasta):
    """Última línea que escribió el paso en el registro (bytes desde..hasta), sin las líneas de cola que no son el error:
    «(Background on this error …)» de SQLAlchemy y los «[AVISO] …» que correr_nocturno.ps1 escribe después del error."""
    try:
        with open(ruta("prioridades_noche.log"), "rb") as fh:
            fh.seek(desde)
            texto = fh.read(max(0, hasta - desde)).decode("utf-8", "replace")
    except OSError:
        return ""
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    while lineas and lineas[-1].startswith(("(Background on this error", "[AVISO]")):
        lineas.pop()
    return lineas[-1] if lineas else ""


def fue_conexion(codigo, desde, hasta):
    """ANALISIS-073 r2: True solo si el paso terminó con código 1 o 5 y su error FINAL es de conexión a MySQL."""
    if codigo not in CODIGOS_CONEXION:
        return False
    final = error_final(desde, hasta)
    return any(m in final for m in MARCAS_CONEXION)


def correr_cartera_a_tel(de_dia, runner):
    """TAREA-090 B' r2. Score de teléfonos de Cartera_A. Devuelve (código, paso, sin_conexion) como correr_cartera.
    - Revision-090-02: la carpeta sale de resolver_dir_cartera_a() (la del modelo); si no hay, falla sin correr nada.
    - Revision-090-03: master_strategy atrapa el error de sus hijos y termina con 0; por eso se exige que telefono_manejo.csv
      de la carpeta EXACTA de la noche sea de esta corrida (más nuevo que el inicio del paso). Igual con el 03.
    - Revision-090-04: una excepción al lanzar un paso cuenta como falla de este paso (no tumba la vuelta).
    - Revision-090-10: el 05 recibe la carpeta exacta (--carpeta) y su código 3 (falta una condición) es falla con aviso."""
    diaria, motivo = resolver_dir_cartera_a()
    if not diaria:
        log(f"   {CARTERA_A_TEL} · sin carpeta de Cartera_A: {motivo}")
        return 1, "carpeta de Cartera_A", False
    carpeta = carpeta_cartera_a_noche(diaria, os.environ.get("EMPRESA_FECHA_NOCHE") or f"{datetime.now():%Y-%m-%d}")
    py = [PY, "-X", "utf8"]
    tel = py + [os.path.join(AQUI, "05_escribir_score_telefono.py"), "CARTERA_A", "--carpeta", carpeta]
    if de_dia:
        tel += ["--pausa", str(PAUSA_DIA)]
    pasos = [(py + [os.path.join(AQUI, "master_strategy.py"), "57", "2"], "telefono_manejo.csv"),
             (py + [os.path.join(AQUI, "03_scoring_telefonos.py"), "CARTERA_A"], "telefono_manejo_scoring_tel.csv"),
             (tel, None)]
    # La carpeta de Cartera_A para cartera_config (master, 03 y 05): solo durante estos pasos (Revision-090-01: sin leer
    # ningún .env al importar). El modelo ya corrió antes: no la hereda.
    os.environ["EMPRESA_DIR_CARTERA_A_CARTERA"] = os.path.dirname(diaria)
    # r3 (Revision-090-18): master_strategy termina con error si falla uno de sus hijos (telefonos1 puede dejar un CSV a medias)
    os.environ["EMPRESA_MASTER_ESTRICTO"] = "si"
    try:
        for cmd, debe_dejar in pasos:
            nombre = os.path.basename(next(c for c in cmd if c.endswith(".py")))
            t0, t_ini = time.perf_counter(), time.time()
            desde = _tam_registro()
            try:
                codigo = runner(cmd)
            except Exception as e:
                log(f"   {CARTERA_A_TEL} · {nombre}: no se pudo lanzar ({type(e).__name__}: {e})")
                return 1, nombre, False
            hasta = _tam_registro()
            log(f"   {CARTERA_A_TEL} · {nombre}: código {codigo} ({time.perf_counter() - t0:.0f} s)")
            if codigo != 0:
                return codigo, nombre, fue_conexion(codigo, desde, hasta)
            if debe_dejar:
                p = os.path.join(carpeta, debe_dejar)
                if not os.path.isfile(p) or os.path.getmtime(p) < t_ini - 1:
                    log(f"   {CARTERA_A_TEL} · {nombre} terminó con 0 pero no dejó un {debe_dejar} nuevo en {carpeta}")
                    return 1, f"{nombre} (sin {debe_dejar} nuevo)", False
        return 0, "", False
    finally:
        os.environ.pop("EMPRESA_DIR_CARTERA_A_CARTERA", None)
        os.environ.pop("EMPRESA_MASTER_ESTRICTO", None)


def aviso_cartera_a_tel(noche, paso, codigo, intentos):
    """Aviso de cada fallo de CARTERA_A_TEL (las prioridades de Cartera_A ya quedaron bien)."""
    que = texto_falla_05(codigo) if paso.startswith("05_") else "telefono.Score no se tocó"
    sigue = ("se reintenta en la siguiente vuelta" if intentos < MAX_INTENTOS_TEL
             else "no se reintenta esta noche; el equipo calcula el score en su PC")
    avisar(f"Prioridades: Cartera_A sin score de teléfonos (noche {noche})",
           f"{paso}, código {codigo}: {que}. Las prioridades de Cartera_A sí se escribieron; {sigue}.")


def correr_cartera(cartera, de_dia, runner):
    """Devuelve (código, paso, sin_conexion). sin_conexion (ANALISIS-073 r2): el paso que falló terminó con código 1 o 5 y
    su error final (última línea que escribió) es de conexión a MySQL. Ver fue_conexion()."""
    # TAREA-070 r2: antes de bajar nada, que la cartera tenga UNA campaña vigente del mes de la noche. Si no (la del mes
    # nuevo aún no se sube, o hay dos activas), la noche se salta sin crear carpeta y sin contar como falla.
    if cartera == CARTERA_A_TEL:
        return correr_cartera_a_tel(de_dia, runner)
    if cartera != "CARTERA_A":
        cmd = [PY, "-X", "utf8", os.path.join(AQUI, "04_escribir_prioridades.py"), cartera, "--revisar-campana"]
        desde = _tam_registro()
        codigo = runner(cmd)
        hasta = _tam_registro()
        if codigo == 3:
            return 3, SIN_CAMPANA, False
        if codigo != 0:
            log(f"   {cartera} · revisión de campaña: código {codigo}")
            return codigo, "revisión de campaña", fue_conexion(codigo, desde, hasta)
    for cmd in pasos_de(cartera, de_dia):
        t0 = time.perf_counter()
        desde = _tam_registro()
        codigo = runner(cmd)
        hasta = _tam_registro()     # antes de la línea «código …» del lanzador
        nombre = os.path.basename(cmd[-1] if cartera == "CARTERA_A" else next(c for c in cmd if c.endswith(".py")))
        log(f"   {cartera} · {nombre}: código {codigo} ({time.perf_counter() - t0:.0f} s)")
        if nombre in OPCIONALES:
            if codigo not in (0, 3):   # 3 = no había qué escribir
                # ANALISIS-073 r2 (Revision): con 7 la restauración también falló: telefono.Score pudo quedar a medias. El 05 sigue
                # siendo opcional (no se reintenta esa noche; tampoco con un corte de conexión).
                como = texto_falla_05(codigo)
                log(f"   {cartera} · {nombre} falló (código {codigo}): la cartera sigue OK; telefono.Score {como}.")
                avisar(f"Prioridades: {cartera} sin score de teléfonos",
                       f"{nombre} terminó con código {codigo}; telefono.Score {como}. Las prioridades sí se escribieron; "
                       "revisa el registro.")
            continue
        if codigo != 0:
            if codigo == CODIGO_RESTAURACION_FALLIDA and nombre == "04_escribir_prioridades.py":
                # ANALISIS-073 r2 (Revision): la obligacion puede haber quedado a medias. Cuenta como falla normal (se reintenta,
                # hasta 6: el 04 escribe valores absolutos y toma otro respaldo; el respaldo de este intento se conserva),
                # pero se avisa al momento para revisar.
                avisar(f"Prioridades: {cartera} · restauración fallida en el 04",
                       "La escritura de prioridades falló y la restauración también: la obligacion pudo quedar a medias. "
                       "Se reintenta en la siguiente vuelta; el respaldo del intento fallido se conserva (ver el registro).")
            return codigo, nombre, fue_conexion(codigo, desde, hasta)
    return 0, "", False


def main(argv=None, runner=ejecutar_paso, ahora=None):
    ap = argparse.ArgumentParser(description="Corrida nocturna única de prioridades (Cartera_A, Cartera_C y CARTERA_B).")
    ap.add_argument("--ahora", help="simular la hora (AAAA-MM-DD HH:MM)")
    ap.add_argument("--solo", help="carteras a correr, separadas por coma (por defecto: CARTERA_A,CARTERA_C,CARTERA_B)")
    ap.add_argument("--revisar", action="store_true", help="solo muestra el estado de la noche que toca")
    a = ap.parse_args(argv)
    ahora = ahora or (datetime.strptime(a.ahora, "%Y-%m-%d %H:%M") if a.ahora else datetime.now())
    noche = noche_de(ahora)
    carteras = [c.strip().upper() for c in (a.solo.split(",") if a.solo else ORDEN) if c.strip()]
    est = leer_estado(noche)
    if a.revisar:
        print(json.dumps(est, ensure_ascii=False, indent=1))
        return 0
    pendientes = [c for c in carteras if est["carteras"].get(c, {}).get("estado") != "OK"
                  and est["carteras"].get(c, {}).get("intentos", 0) < max_intentos(c)
                  and (c != CARTERA_A_TEL or est["carteras"].get("CARTERA_A", {}).get("estado") == "OK" or "CARTERA_A" in carteras)]
    if not pendientes:
        return 0                       # la noche ya está hecha (o agotó los intentos): no hace nada
    ok, detalle = tomar_candado(ahora)
    if not ok:
        log(f"Noche {noche}: no se corre ahora ({detalle}).")
        return 0
    try:
        est = leer_estado(noche)       # se vuelve a leer con el candado tomado
        de_dia = 7 <= ahora.hour < 20
        # TAREA-070: todos los pasos usan la fecha de la noche (carpeta «Estrategia DD-MM» de esa noche, gestiones
        # registradas hasta las 23:59:59, motor y 03 sin carpetas posteriores, 04 con la campaña de ese mes).
        # Siempre la fecha de la noche, también en el cambio de mes (r2, Analista 2026-11-03): las campañas nuevas se suben el
        # día 2 o 3 del mes y hasta entonces sigue activa la del mes anterior (ANALISIS-047 §3.2).
        os.environ["EMPRESA_FECHA_NOCHE"] = noche
        tarde = ahora >= datetime.strptime(noche, "%Y-%m-%d") + timedelta(days=1, hours=HORA_TARDE)
        log(f"Noche {noche}: corren {', '.join(pendientes)}" + (" (de día: escritura con pausas)" if de_dia else "")
            + (" · TARDE: el estado de las obligaciones ya trae gestiones del día siguiente" if tarde else ""))
        for c in pendientes:
            if c == CARTERA_A_TEL and est["carteras"].get("CARTERA_A", {}).get("estado") != "OK":
                continue           # TAREA-090 B': solo después de que el modelo de Cartera_A quedó OK (y guardado)
            e = est["carteras"].setdefault(c, {"intentos": 0})
            if e.get("estado") == "OK" or e.get("intentos", 0) >= max_intentos(c):
                continue
            codigo, paso, sin_conexion = correr_cartera(c, de_dia, runner)
            if paso == SIN_CAMPANA:
                if e.get("estado") != SIN_CAMPANA:
                    log(f"   {c}: SIN CAMPAÑA DEL MES de la noche {noche}: no se corre (se vuelve a revisar cada 30 min)")
                e.update(estado=SIN_CAMPANA, ultimo=datetime.now().isoformat(timespec="seconds"))
                guardar_estado(est)
                continue
            e["ultimo"] = datetime.now().isoformat(timespec="seconds")
            e["tarde"] = bool(tarde)
            if sin_conexion:
                # ANALISIS-073: la base no respondió. No cuenta como intento; se reintenta en la siguiente vuelta.
                e["cortes_conexion"] = e.get("cortes_conexion", 0) + 1
                e.update(estado=SIN_CONEXION, paso_fallido=paso, codigo=codigo)
                log(f"   {c}: SIN CONEXIÓN a la base ({paso}, código {codigo}): no cuenta como intento; "
                    "se reintenta en 30 min")
                if not est.get("aviso_conexion"):
                    est["aviso_conexion"] = e["ultimo"]
                    avisar(f"Prioridades: sin conexión a la base (noche {noche})",
                           f"{c} · {paso}: la base no responde. No gasta intentos: se reintenta cada 30 minutos "
                           "hasta que vuelva (o hasta las 20:00).")
                guardar_estado(est)
                continue
            e["intentos"] = e.get("intentos", 0) + (0 if codigo == 0 else 1)
            if codigo == 0:
                if e.get("intentos", 0) >= 2 or e.get("cortes_conexion"):
                    avisar(f"Prioridades: {c} se recuperó (noche {noche})",
                           f"Salió bien después de {e.get('intentos', 0)} intentos fallidos"
                           + (f" y {e['cortes_conexion']} cortes de conexión." if e.get("cortes_conexion") else "."))
                e.update(estado="OK", paso_fallido="")
                e.pop("codigo", None)
            elif c == CARTERA_A_TEL:
                e.update(estado="FALLA", paso_fallido=paso, codigo=codigo)
                aviso_cartera_a_tel(noche, paso, codigo, e["intentos"])
            else:
                e.update(estado="FALLA", paso_fallido=paso, codigo=codigo)
                if e["intentos"] == 2:
                    avisar(f"Prioridades: {c} falló 2 veces (noche {noche})",
                           f"Paso {paso}, código {codigo}. Sigue reintentando cada 30 minutos (hasta {MAX_INTENTOS} intentos).")
                elif e["intentos"] >= MAX_INTENTOS:
                    avisar(f"Prioridades: {c} falló {MAX_INTENTOS} veces (noche {noche})",
                           f"Paso {paso}, código {codigo}. Ya no se reintenta esta noche; revisa el registro.")
            guardar_estado(est)
        pendientes = [c for c in pendientes if c in est["carteras"]]   # CARTERA_A_TEL no entra si Cartera_A no quedó OK
        hechas = [c for c in pendientes if est["carteras"][c].get("estado") == "OK"]
        sin_camp = [c for c in pendientes if est["carteras"][c].get("estado") == SIN_CAMPANA]
        sin_con = [c for c in pendientes if est["carteras"][c].get("estado") == SIN_CONEXION]
        falla = [c for c in pendientes if c not in hechas and c not in sin_camp]
        log(f"Noche {noche}: listas {', '.join(hechas) or 'ninguna'}"
            + (f"; sin campaña del mes {', '.join(sin_camp)}" if sin_camp else "")
            + (f"; sin conexión {', '.join(sin_con)}" if sin_con else "")
            + (f"; con falla {', '.join(c for c in falla if c not in sin_con)}" if set(falla) - set(sin_con) else ""))
        return 1 if falla else 0
    finally:
        soltar_candado()


def max_intentos(cartera):
    return MAX_INTENTOS_TEL if cartera == CARTERA_A_TEL else MAX_INTENTOS


def _registrar_caidas():
    """TAREA-072 (19-11): pythonw no tiene consola; sin esto un error del lanzador no deja rastro."""
    try:
        fh = open(ruta("prioridades_noche_fallas.log"), "a", encoding="utf-8")
        faulthandler.enable(file=fh)                              # caídas fatales (sin excepción de Python)
        return fh
    except OSError:
        return None


if __name__ == "__main__":
    _fallas = _registrar_caidas()
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        texto = traceback.format_exc()
        log("ERROR del lanzador (detalle en prioridades_noche_fallas.log): " + texto.strip().splitlines()[-1])
        if _fallas:
            _fallas.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] pid {os.getpid()}\n{texto}\n")
            _fallas.flush()
        raise
