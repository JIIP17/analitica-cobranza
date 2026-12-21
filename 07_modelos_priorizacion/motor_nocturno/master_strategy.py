import os
import sys
from datetime import datetime
import subprocess
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from db_config import get_data_root

# Carga el .env junto a este script para poblar EMPRESA_DATA_ROOT (además del setx del sistema).
# No sobrescribe una variable ya definida en el entorno; el .env es solo respaldo.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

# === CONFIGURACIÓN GLOBAL ===
# Carteras activas en Crm_Sistema (según BD):
#    1:  "Cartera_H"
#   19:  "Cartera_C Masiva"
#   31:  "Cartera_G"
#   39:  "Cartera_O"
#   44:  "CARTERA_B - Activa"
#   50:  "CARTERA_B - Castigo"
#   57:  "Cartera_A"
# Define aquí los IDs separados por coma (sin espacios). EJP: "19,50,44"
CARTERAS_GLOBALES = "19,50"

# === PASOS (TAREA-060, Analista 2026-11-03) ===
#   1 -> solo Alarmas + Pagos (cuando alguien paga a media jornada; no toca telefono_manejo.csv)
#   2 -> Alarmas + Pagos + telefonos1 DIARIO: usa la base de teléfonos de la campaña y baja solo gestiones,
#        inbound y el estado del día de las obligaciones (Cartera_C: minutos en vez de ~33). LO NORMAL.
#        Si la campaña todavía no tiene base (día 1), hace solo el completo.
#   3 -> Alarmas + Pagos + telefonos1 COMPLETO: vuelve a bajar la base de teléfonos (cuando Analista lo pida).
# También se puede pasar al correr: python master_strategy.py 19,50 3
PASOS = 2
# OJO run_pipeline: master_strategy.py, 00_motor_priorizacion.py y 03_scoring_telefonos.py tienen cada uno su CARTERAS_GLOBALES; si los dejas distintos, el motor/03 se detienen con error claro (ANALISIS-020 H5).

# Mapa de nombres para el nombre de carpeta
_NOMBRES_CARTERAS = {   
    1:  "Cartera_H",
    19: "Cartera_C Masiva",
    31: "Cartera_G",
    39: "Cartera_O",
    44: "CARTERA_B-Activa",
    50: "CARTERA_B-Castigo",
    57: "Cartera_A",
}

# === 1. Crear carpeta dinámica EN LA CARPETA DE CADA CARTERA ===
# Carpeta raiz del proyecto y a que subcarpeta va cada cartera.
ROOT = get_data_root()
import cartera_config as cfgmod

# Rutas base desde cartera_config.CARTERAS (soporta variables EMPRESA_DIR_*)
_RUTA_BASE_POR_CARTERA = {}
for _k, _cfg in getattr(cfgmod, "CARTERAS", {}).items():
    if "id_cartera" in _cfg and "dir" in _cfg:
        try:
            _RUTA_BASE_POR_CARTERA[int(_cfg["id_cartera"])] = _cfg["dir"]
        except (ValueError, TypeError):
            pass
_CARPETA_POR_CARTERA = {
    50: "CARTERA_B",            # CARTERA_B - Castigo
    44: "CARTERA_B_ACTIVA",     # CARTERA_B - Activa
    1:  "CARTERA_H",
    19: "CARTERA_C",
    57: "CARTERA_A",
    31: "CARTERA_G",
    39: "Cartera_O",
}

# Fecha de la carpeta (TAREA-070, Analista 2026-11-03): la corrida nocturna pasa EMPRESA_FECHA_NOCHE=AAAA-MM-DD con la fecha de la
# noche que calcula; así la noche del 2-nov va a «Estrategia 02-11» (y a la carpeta del mes 2026-11) aunque corra pasada la
# medianoche. Sin esa variable (corrida a mano de día) es la fecha de hoy, como siempre.
_FECHA_NOCHE = (os.environ.get("EMPRESA_FECHA_NOCHE") or "").strip()
try:
    FECHA_CARPETA = datetime.strptime(_FECHA_NOCHE, "%Y-%m-%d") if _FECHA_NOCHE else datetime.now()
except ValueError:
    print(f"[Error] EMPRESA_FECHA_NOCHE debe ser AAAA-MM-DD (vino {_FECHA_NOCHE!r}). Deteniendo ejecución.")
    sys.exit(1)
if _FECHA_NOCHE:
    print(f"Noche {FECHA_CARPETA:%Y-%m-%d}: carpeta con esa fecha y gestiones hasta las 23:59:59 de ese día.")
fecha_hoy = FECHA_CARPETA.strftime("%d-%m")

# Parsear IDs
_carteras_str = sys.argv[1] if len(sys.argv) > 1 else CARTERAS_GLOBALES
_ids = [int(x.strip()) for x in _carteras_str.split(",")]
try:
    _pasos = int(sys.argv[2]) if len(sys.argv) > 2 else int(PASOS)
except ValueError:
    _pasos = -1
if _pasos not in (1, 2, 3):
    print(f"[Error] PASOS debe ser 1, 2 o 3 (vino {sys.argv[2] if len(sys.argv) > 2 else PASOS!r}). Deteniendo ejecución.")
    sys.exit(1)
_NOMBRE_PASOS = {1: "1 (solo alarmas y pagos)", 2: "2 (diario)", 3: "3 (completo: rehace la base de teléfonos)"}
print(f"PASOS = {_NOMBRE_PASOS[_pasos]}")

# === Obtener la ruta actual del script maestro ===
ruta_actual = os.path.dirname(os.path.abspath(__file__))

# === Scripts en la misma carpeta ===
script1 = os.path.join(ruta_actual, "alarmas.py")
script4 = os.path.join(ruta_actual, "pagos.py")
script5 = os.path.join(ruta_actual, "telefonos1.py")

# === Archivos abiertos ===
# Windows no deja sobrescribir un archivo abierto en Excel: el script que lo
# genera revienta con PermissionError. Se revisa antes de correr cada cartera.
def _archivos_abiertos(carpeta):
    abiertos = []
    for nombre in sorted(os.listdir(carpeta)):
        ruta = os.path.join(carpeta, nombre)
        if nombre.startswith("~$") or not os.path.isfile(ruta):
            continue
        try:
            with open(ruta, "ab"):  # abrir para escritura sin modificar nada
                pass
        except PermissionError:
            abiertos.append(nombre)
    return abiertos

# === 2. Iterar cada cartera por separado ===
for cid in _ids:
    _nombre   = _NOMBRES_CARTERAS.get(cid, str(cid))
    _sub      = _CARPETA_POR_CARTERA.get(cid, _nombre)
    _etiqueta = f"{cid}-{_nombre}"

    anio_mes       = FECHA_CARPETA.strftime("%Y-%m")
    nombre_carpeta = f"Estrategia {fecha_hoy} ({_etiqueta})"
    ruta_base      = _RUTA_BASE_POR_CARTERA.get(cid) or os.path.join(ROOT, _sub)
    if not os.path.isdir(ruta_base):
        print(f"[Error] La ruta base para la cartera {_etiqueta} no existe: '{ruta_base}'. Deteniendo ejecución.")
        sys.exit(1)
    dir_est_diaria = os.path.join(ruta_base, "ESTRATEGIA_DIARIA")
    if not os.path.isdir(dir_est_diaria):
        print(f"[Error] No existe la carpeta 'ESTRATEGIA_DIARIA' en '{ruta_base}' para la cartera {_etiqueta}. Deteniendo ejecución.")
        sys.exit(1)
    dir_mes        = os.path.join(dir_est_diaria, anio_mes)
    os.makedirs(dir_mes, exist_ok=True)
    ruta_carpeta   = os.path.join(dir_mes, nombre_carpeta)
    os.makedirs(ruta_carpeta, exist_ok=True)

    # Si algún archivo de salida está abierto, esperar a que lo cierren.
    abiertos = _archivos_abiertos(ruta_carpeta)
    while abiertos:
        print(f"⚠️ Cartera {_etiqueta}: cierra estos archivos antes de seguir:")
        for nombre in abiertos:
            print(f"   - {nombre}")
        try:
            input("   Cuando los cierres, presiona Enter para reintentar...")
        except EOFError:
            break  # sin consola (p. ej. tarea programada): sigue como antes
        abiertos = _archivos_abiertos(ruta_carpeta)

    # Ejecutar los scripts pasando la ruta (argv[1]) y el ID individual (argv[2]).
    # check=True para que un script que falla NO se reporte como exito.
    # sys.executable usa el mismo Python del maestro (respeta entornos virtuales).
    # Si uno falla, se sigue con los demas: un error en una cartera no debe
    # dejarte sin las otras.
    fallidos = []
    _corridas = [(script1, []), (script4, [])]
    if _pasos == 2:
        _corridas.append((script5, ["diario"]))
    elif _pasos == 3:
        _corridas.append((script5, ["completo"]))
    elif not os.path.isfile(os.path.join(ruta_carpeta, "telefono_manejo.csv")):
        print(f"⚠️ Cartera {_etiqueta}: PASOS 1 no arma telefono_manejo.csv y esta carpeta no lo tiene; "
              "el motor no podrá correr hoy con esta carpeta. Usa PASOS 2.")
    for _script, _extra in _corridas:
        try:
            # TAREA-072: la salida de los hijos va a la misma salida del maestro. Con pythonw (tarea programada) los hijos
            # no heredan la salida por sí solos y su detalle (tiempos de telefonos1, etc.) no llegaba al registro.
            _salida = {}
            if sys.stdout is not None:
                try:
                    sys.stdout.flush()
                    sys.stdout.fileno()
                    _salida = {"stdout": sys.stdout, "stderr": subprocess.STDOUT}
                except (AttributeError, OSError, ValueError):
                    _salida = {}
            subprocess.run([sys.executable, '-X', 'utf8', _script, ruta_carpeta, str(cid)] + _extra, check=True, **_salida)
        except subprocess.CalledProcessError as e:
            fallidos.append(os.path.basename(_script))
            print(f"❌ Falló {os.path.basename(_script)} en cartera {_etiqueta} (código {e.returncode})")

    if fallidos:
        print(f"⚠️ Cartera {_etiqueta}: TERMINÓ CON ERRORES en {', '.join(fallidos)}. Revisa: {ruta_carpeta}")
        # TAREA-090 r3 (Revision-090-18): con EMPRESA_MASTER_ESTRICTO=si (solo lo pone CARTERA_A_TEL del lanzador) el maestro termina
        # con error: un telefonos1 caído puede dejar un telefono_manejo.csv a medias y no debe seguir al 03 ni al 05.
        # Sin la variable, todo como siempre (Cartera_C, CARTERA_B y el equipo no cambian).
        if os.environ.get("EMPRESA_MASTER_ESTRICTO", "").strip().lower() == "si":
            sys.exit(1)
    else:
        print(f"✅ Cartera {_etiqueta}: archivos guardados en: {ruta_carpeta}")