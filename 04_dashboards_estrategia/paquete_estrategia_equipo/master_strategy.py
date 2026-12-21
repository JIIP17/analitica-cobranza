import os
import sys
from datetime import datetime
import subprocess
# Consola en UTF-8: con rutas de OneDrive con tildes/ñ (o los emojis de los
# mensajes) la consola de Windows en cp1252 revienta al imprimir.
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from db_config import get_data_root

# Carga el .env junto a este script. db_config (importado arriba) ya lo cargo y MANDA sobre las variables de
# Windows; las rutas EMPRESA_DATA_ROOT y EMPRESA_DIR_* solo salen de ese .env (TAREA-077 ronda 2). Esto no cambia nada.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

# === CONFIGURACIÓN GLOBAL ===
# Las carteras se reciben por linea de comandos (run_pipeline.py pasa el ID de
# la cartera elegida en el menu). Ej.: python master_strategy.py 57
# Tambien acepta varias separadas por coma: python master_strategy.py 19,50,44
# CARTERAS_GLOBALES solo se usa si corres este script SIN argumentos.
# IDs: 1 Cartera_H, 19 Cartera_R, 39 Cartera_O, 44 CARTERA_B-Activa, 50 CARTERA_B-Castigo, 57 Cartera_A
CARTERAS_GLOBALES = "19,50"

# === PASOS ===
#   1 -> solo Alarmas + Pagos (segundos). Para actualizar a media jornada; NO toca telefono_manejo.csv.
#   2 -> Alarmas + Pagos + telefono_manejo.csv. LO NORMAL. (TAREA-075; TAREA-079: ya sin correos)
#        · Cartera_R (19, cartera_config.CARTERAS_CON_BASE): lee la base de teléfonos que publica Analista cada noche
#          (solo lectura) y el ranking que deja la noche. Si aún no está (campaña nueva), telefonos1.py se detiene con aviso.
#        · Carteras chicas: bajan sus teléfonos directo de la BD; no se guarda ninguna base.
#   3 -> SOLO correos (TAREA-079, Analista 2026-11-06: «correos nunca debe pedir diariamente»): correos.csv con el
#        telefono_manejo.csv de hoy (antes corre PASOS 2). Nada más.
#   (Esta versión nunca baja ni reemplaza la base de Analista.)
# Por linea de comandos va despues de las carteras: python master_strategy.py 19,50 1
PASOS = 2

# Nombres y carpetas salen del catalogo unico (cartera_config.CATALOGO_CARTERAS).
from cartera_config import CATALOGO_CARTERAS, CARTERAS_CON_BASE, carpeta_cartera, carpeta_estrategia_del_dia

ROOT = get_data_root()

# Fecha de la carpeta: la corrida nocturna pasa EMPRESA_FECHA_NOCHE=AAAA-MM-DD con la fecha de la noche que calcula;
# asi la noche del 2-nov va a «Estrategia 02-11» (y a la carpeta del mes 2026-11) aunque corra pasada la
# medianoche, y telefonos1.py corta las gestiones a las 23:59:59 de ese dia. Sin la variable: hoy.
_FECHA_NOCHE = (os.environ.get("EMPRESA_FECHA_NOCHE") or "").strip()
try:
    FECHA_CARPETA = datetime.strptime(_FECHA_NOCHE, "%Y-%m-%d") if _FECHA_NOCHE else datetime.now()
except ValueError:
    print(f"❌ EMPRESA_FECHA_NOCHE debe ser AAAA-MM-DD (vino {_FECHA_NOCHE!r}).")
    sys.exit(2)
if _FECHA_NOCHE:
    print(f"Noche {FECHA_CARPETA:%Y-%m-%d}: carpeta con esa fecha y gestiones hasta las 23:59:59 de ese día.")

# Argumentos: [carteras] [pasos], como en el mensaje del equipo: python master_strategy.py 19,50 1
# Carteras separadas por coma y sin espacios. Sin argumentos, los valores fijos de arriba.
_arg = (sys.argv[1] if len(sys.argv) > 1 else "").strip().strip(",") or CARTERAS_GLOBALES
_pasos_txt = (sys.argv[2] if len(sys.argv) > 2 else str(PASOS)).strip()
_pasos = int(_pasos_txt) if _pasos_txt in ("1", "2", "3") else -1
if _pasos == -1:
    print(f"❌ PASOS debe ser 1, 2 o 3 (vino {_pasos_txt!r}). Uso: python master_strategy.py 19,50 2")
    sys.exit(2)
if len(sys.argv) > 3:
    print(f"❌ Sobran argumentos: {sys.argv[3:]}. Las carteras van juntas, separadas por coma y sin espacios: 19,50")
    sys.exit(2)
_NOMBRE_PASOS = {1: "1 (solo alarmas y pagos)", 2: "2 (diario)", 3: "3 (solo correos)"}
try:
    _ids = [int(x.strip()) for x in _arg.split(",") if x.strip()]
except ValueError:
    print(f"❌ IDs de cartera no validos: {_arg!r}. Usa numeros, ej. 57 o 19,50")
    sys.exit(2)
_desconocidos = [c for c in _ids if c not in CATALOGO_CARTERAS]
if _desconocidos:
    print(f"❌ Cartera(s) no registradas en cartera_config.CATALOGO_CARTERAS: {_desconocidos}")
    sys.exit(2)
print(f"Carteras a procesar: " + ", ".join(f"{c}-{CATALOGO_CARTERAS[c]['nombre']}" for c in _ids))
print(f"PASOS = {_NOMBRE_PASOS[_pasos]}")

# Hora de la carga nocturna de Analista (20:00): esta versión ya no escribe en sus carpetas, pero esa corrida usa
# mucho la BD y la base de teléfonos se está actualizando. Solo aviso.
if not _FECHA_NOCHE and (19, 30) <= (datetime.now().hour, datetime.now().minute) < (21, 0):
    print("⚠️ Son entre 19:30 y 21:00: a las 20:00 corre la carga nocturna de Analista y la BD está ocupada. "
          "Mejor córrelo antes o después.")

# === Obtener la ruta actual del script maestro ===
ruta_actual = os.path.dirname(os.path.abspath(__file__))

# === Scripts en la misma carpeta ===
script1 = os.path.join(ruta_actual, "alarmas.py")
script4 = os.path.join(ruta_actual, "pagos.py")
script5 = os.path.join(ruta_actual, "telefonos1.py")
script6 = os.path.join(ruta_actual, "correos.py")      # correos.csv (pestaña Correos); lee telefono_manejo.csv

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
_carteras_con_error = []   # TAREA-075: si una cartera falla, el maestro termina con código 1 (antes salía 0)
for cid in _ids:
    _nombre   = CATALOGO_CARTERAS[cid]["nombre"]
    _etiqueta = f"{cid}-{_nombre}"

    # <cartera>\ESTRATEGIA_DIARIA\AAAA-MM\Estrategia DD-MM (<id>-<nombre>)
    # La carpeta de la cartera puede venir de EMPRESA_DIR_* en el .env (OneDrive).
    try:
        ruta_base    = carpeta_cartera(cid)
        ruta_carpeta = carpeta_estrategia_del_dia(ruta_base, _etiqueta, FECHA_CARPETA)
    except FileNotFoundError as e:
        print(f"❌ Cartera {_etiqueta}: {e}")
        sys.exit(1)
    print(f"📁 Cartera {_etiqueta}: {ruta_carpeta}")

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
    if _pasos == 1:
        if not os.path.isfile(os.path.join(ruta_carpeta, "telefono_manejo.csv")):
            print(f"⚠️ Cartera {_etiqueta}: PASOS 1 no arma telefono_manejo.csv y la carpeta de hoy no lo tiene; "
                  "el dashboard no tendrá base. Usa PASOS 2.")
    elif _pasos == 2:
        _corridas.append((script5, ["diario" if cid in CARTERAS_CON_BASE else "directo"]))
    else:   # 3: solo correos (TAREA-079), con el telefono_manejo.csv de hoy
        if os.path.isfile(os.path.join(ruta_carpeta, "telefono_manejo.csv")):
            _corridas = [(script6, [])]
        else:
            print(f"❌ Cartera {_etiqueta}: PASOS 3 (correos) usa el telefono_manejo.csv de hoy y la carpeta no lo "
                  f"tiene. Corre primero PASOS 2.")
            _corridas = []
            fallidos.append("correos.py (falta telefono_manejo.csv de hoy)")
    for _script, _extra in _corridas:
        if _script == script6 and os.path.basename(script5) in fallidos:
            print(f"⏭️  Se omite correos.py en {_etiqueta}: necesita el telefono_manejo.csv de telefonos1.py.")
            continue
        try:
            subprocess.run([sys.executable, '-X', 'utf8', _script, ruta_carpeta, str(cid)] + _extra, check=True)
        except subprocess.CalledProcessError as e:
            fallidos.append(os.path.basename(_script))
            print(f"❌ Falló {os.path.basename(_script)} en cartera {_etiqueta} (código {e.returncode})")

    if fallidos:
        print(f"⚠️ Cartera {_etiqueta}: TERMINÓ CON ERRORES en {', '.join(fallidos)}. Revisa: {ruta_carpeta}")
        _carteras_con_error.append(f"{_etiqueta} ({', '.join(fallidos)})")
    else:
        print(f"✅ Cartera {_etiqueta}: archivos guardados en: {ruta_carpeta}")

# TAREA-075: código de salida real. Antes terminaba en 0 aunque telefonos1.py fallara y run_pipeline.py
# decía «ÉXITO» (informe de Analista_B, 7.6).
if _carteras_con_error:
    print(f"\n❌ master_strategy terminó con errores en: {'; '.join(_carteras_con_error)}")
    sys.exit(1)
