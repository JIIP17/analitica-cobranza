import os
import shutil
from datetime import datetime
import subprocess

# === CONFIGURACIÓN GLOBAL ===
# Carteras activas en Crm_Sistema (según BD):
#    1:  "Cartera_H"
#   19:  "Cartera_C Masiva"
#   31:  "Cartera_G"
#   39:  "Cartera_O"
#   44:  "CARTERA_B - Activa"
#   50:  "CARTERA_B - Castigo"
#   57:  "Cartera_A"
# Define aquí los IDs separados por coma (sin espacios). EJP: "50,57"
CARTERAS_GLOBALES = "57,50"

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

# === 1. Crear carpeta dinámica === VERIFICAR RUTA BASE
fecha_hoy = datetime.now().strftime("%d-%m")

# Construir etiqueta de carteras: "50-CARTERA_B-Castigo, 57-Cartera_A"
_ids = [int(x.strip()) for x in CARTERAS_GLOBALES.split(",")]
_etiqueta = ", ".join(f"{i}-{_NOMBRES_CARTERAS.get(i, str(i))}" for i in _ids)

nombre_carpeta = f"Estrategia {fecha_hoy} ({_etiqueta})"
ruta_base      = r"C:\Users\usuario\OneDrive - EMPRESA_SAC\CARTERA_A\Estrategias\Cartera_A - Octubre"

ruta_carpeta   = os.path.join(ruta_base, nombre_carpeta)
os.makedirs(ruta_carpeta, exist_ok=True)

# === Obtener la ruta actual del script maestro ===
ruta_actual = os.path.dirname(os.path.abspath(__file__))

# === Scripts en la misma carpeta ===
script1 = os.path.join(ruta_actual, "alarmas.py")
script4 = os.path.join(ruta_actual, "pagos.py")
script5 = os.path.join(ruta_actual, "telefonos.py")

# Ejecutar los scripts pasando la ruta (argv[1]) y las carteras (argv[2])
subprocess.run(["python", script1, ruta_carpeta, CARTERAS_GLOBALES])
subprocess.run(["python", script4, ruta_carpeta, CARTERAS_GLOBALES])
subprocess.run(["python", script5, ruta_carpeta, CARTERAS_GLOBALES])

print(f"✅ Todos los archivos se guardaron en: {ruta_carpeta} filtrando las carteras {CARTERAS_GLOBALES}")


# === 2. NUEVO (Proyecto Cartera_A / HT): copia automática a la carpeta compartida BD_HISTORICO_Cartera_A ===
# Requisito: haber pulsado «Agregar acceso directo a Mis archivos» en la carpeta compartida BD_HISTORICO_Cartera_A.
# Así aparece en este equipo como  <usuario>\OneDrive - EMPRESA_SAC\BD_HISTORICO_Cartera_A
# La copia va a  BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA\AAAA-MM\<nombre_carpeta>  (el mes se crea solo).
# No cambia nada de lo anterior: la carpeta original se queda donde siempre.
# Si la carpeta compartida no está, solo avisa; no detiene la estrategia.
def copiar_a_ht(origen):
    ruta_ht = os.path.join(os.path.expanduser("~"), "OneDrive - EMPRESA_SAC", "BD_HISTORICO_Cartera_A")
    if not os.path.isdir(ruta_ht):
        print(f"⚠️ No encontré la carpeta compartida {ruta_ht}. "
              "Revisa el acceso directo de BD_HISTORICO_Cartera_A en OneDrive. La estrategia SÍ se generó; "
              "sube esta carpeta a mano a ESTRATEGIA_DIARIA.")
        return
    destino = os.path.join(ruta_ht, "ESTRATEGIA_DIARIA", datetime.now().strftime("%Y-%m"), os.path.basename(origen))
    try:
        shutil.copytree(origen, destino, dirs_exist_ok=True)
        print(f"✅ Copia para HT en: {destino}")
        print("   Recuerda: al terminar en dashboard_masivo, mueve ahí también los archivos Estrategia_<canal> exportados.")
    except Exception as e:
        print(f"⚠️ No se pudo copiar a la carpeta de HT ({e}). La estrategia SÍ se generó; súbela a mano.")


copiar_a_ht(ruta_carpeta)
