import subprocess
import sys
import time
import os

# Todo lo de abajo vive en la misma carpeta que este script
RUTA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RUTA)

from cartera_config import CATALOGO_CARTERAS, CARTERA_G_BD, CARTERAS

# TAREA-076 (Analista 2026-11-05): en CARTERA_B (50) y Cartera_C (19) el ranking de teléfonos lo calcula la noche de Analista y lo deja en Crm_Sistema
# (telefono.Score). El equipo no corre el 03 en ellas.
# TAREA-077 (Analista 2026-11-05): telefonos1.py (dentro de master_strategy.py) ya baja ese ranking y lo pone en
# telefono_manejo.csv (Score_Numero y Rank); score_telefono_bd.py ya no se corre. Mismo conjunto que RANKING_DESDE_BD
# de telefonos1.py.
SCORE_DESDE_BD = {50, 19}


def run_script(script_path, args=(), detener_si_falla=True):
    """Corre un script con el mismo Python. Devuelve True si termino bien."""
    nombre_script = os.path.basename(script_path)
    print(f"\n{'='*60}")
    print(f"🚀 INICIANDO: {nombre_script} {' '.join(args)}")
    print(f"Ruta: {script_path}")
    print(f"{'='*60}\n")

    start_time = time.time()
    # sys.executable garantiza el mismo entorno Python (C:\Program Files\Python312\python.exe)
    # -X utf8: los scripts imprimen tildes y emojis; con rutas de OneDrive con ñ/tildes
    # la consola de Windows (cp1252) revienta sin esto.
    result = subprocess.run([sys.executable, '-X', 'utf8', script_path, *args])
    elapsed = time.time() - start_time

    if result.returncode != 0:
        print(f"\n❌ ERROR: '{nombre_script}' falló (código de salida: {result.returncode}).")
        if detener_si_falla:
            print("Deteniendo la ejecución de la secuencia para evitar problemas en cascada.")
            sys.exit(result.returncode)
        return False

    print(f"\n✅ ÉXITO: '{nombre_script}' finalizado en {elapsed:.2f} segundos.")
    return True


def campanas_activas():
    """TAREA-080 (Analista 2026-11-06: «el scrip iniclamente debe de ver q campañas tenemos activas con su cartera respectiva:
    porq mira CARTERA_H no esta activa este mes y por eso sale error»). Campaña activa de cada cartera de Crm_Sistema del menú,
    con el mismo criterio que telefonos1.get_campanas (activo = 1 y eliminado = 0). Devuelve {id cartera: "Mes"} (si
    hay más de una, separadas por coma) o None si no se pudo consultar: entonces el menú sale como antes, con aviso."""
    ids = [cid for cid, info in CATALOGO_CARTERAS.items() if info.get("menu", True)]
    try:
        import pandas as pd
        from db_config import get_engine
        query = f"""
        SELECT ca.Cartera_id AS idCartera, ca.nombre AS Mes
        FROM campana ca
        INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
        WHERE ca.Cartera_id IN ({', '.join(map(str, ids))})
          AND ca.activo    = 1
          AND ca.eliminado = 0
        """
        df = pd.read_sql(query, get_engine(connect_args={"connect_timeout": 10}))
    except Exception as e:
        print(f"\n⚠️ No se pudo consultar qué carteras tienen campaña activa ({type(e).__name__}): se muestran todas.")
        return None
    activas = {}
    for cid, mes in zip(df["idCartera"], df["Mes"]):
        activas.setdefault(int(cid), []).append(str(mes))
    return {cid: ", ".join(meses) for cid, meses in activas.items()}


def opciones_menu(activas=None):
    """Lista [(etiqueta, clave)] — clave = id de cartera Crm_Sistema o 'CARTERA_G'. TAREA-080: con `activas` (de
    campanas_activas) solo entran las carteras de Crm_Sistema con campaña activa, con su mes; sin ella, todas (como antes)."""
    ops = [(f"{info['nombre']}  [Crm_Sistema {cid}]" + (f" · {activas[cid]}" if activas is not None else ""), cid)
           for cid, info in CATALOGO_CARTERAS.items()
           if info.get("menu", True) and (activas is None or cid in activas)]
    ops.append((f"{CARTERA_G_BD['nombre']}  [BD Cartera_G]", "CARTERA_G"))
    return ops


def elegir_carteras():
    activas = campanas_activas()
    ops = opciones_menu(activas)
    print("\nCarteras disponibles:")
    for i, (etq, _) in enumerate(ops, 1):
        print(f"  {i}) {etq}")
    if activas is not None:
        sin = [info["nombre"] for cid, info in CATALOGO_CARTERAS.items() if info.get("menu", True) and cid not in activas]
        if sin:
            print(f"  (Sin campaña activa este mes, no se procesan: {', '.join(sin)})")
    print("\nEscribe los números separados por coma (ej. 1,3,7), T = todas, ENTER = cancelar.")

    while True:
        try:
            sel = input("¿Qué carteras proceso?: ").strip().upper()
        except EOFError:
            sel = ""
        if not sel:
            return []
        if sel in ("T", "TODAS"):
            return [clave for _, clave in ops]
        try:
            nums = [int(x) for x in sel.replace(" ", "").split(",") if x]
        except ValueError:
            print("  ⚠️ Solo números separados por coma. Intenta de nuevo.")
            continue
        malos = [n for n in nums if not 1 <= n <= len(ops)]
        if malos:
            print(f"  ⚠️ Fuera de rango: {malos}. Elige entre 1 y {len(ops)}.")
            continue
        elegidas = []
        for n in nums:
            clave = ops[n - 1][1]
            if clave not in elegidas:
                elegidas.append(clave)
        return elegidas


def elegir_pasos():
    """PASOS de master_strategy.py (ver master_strategy.py). TAREA-079 (Analista 2026-11-06: «correos nunca debe pedir
    diariamente»): el diario ya no saca correos; van aparte, en la opción 3."""
    print("\n¿Qué se descarga?")
    print("  1) Solo Alarmas y Pagos (segundos; no toca telefono_manejo.csv)")
    print("  2) Diario: Alarmas, Pagos y telefono_manejo.csv  ← lo normal")
    print("     (Cartera_R usa la base de teléfonos y el ranking que deja la noche de Analista; las demás se bajan directo;")
    print("      Cartera_G: en 1 y 2, su archivo de siempre)")
    print("  3) Solo correos, cuando los pidan (usa el telefono_manejo.csv de hoy: antes corre la 2)")
    while True:
        try:
            r = input("Elige 1, 2 o 3 [2]: ").strip()
        except EOFError:
            r = ""
        if r in ("", "2"):
            return 2
        if r in ("1", "3"):
            return int(r)
        print("  ⚠️ Responde 1, 2 o 3.")


def nombre_scoring(cid):
    """Clave de CARTERAS (cartera_config) para 03_scoring_telefonos.py, o None."""
    for nombre, cfg in CARTERAS.items():
        if cfg.get("id_cartera") == str(cid):
            return nombre
    return None


def main():
    master  = os.path.join(RUTA, "master_strategy.py")
    scoring = os.path.join(RUTA, "03_scoring_telefonos.py")
    cartera_g  = os.path.join(RUTA, CARTERA_G_BD["script"])
    correos = os.path.join(RUTA, "correos.py")

    elegidas = elegir_carteras()
    if not elegidas:
        print("Cancelado. No se procesó ninguna cartera.")
        return

    ids_crm_sistema = [c for c in elegidas if c != "CARTERA_G"]
    con_cartera_g  = "CARTERA_G" in elegidas

    # PASOS de master_strategy (Crm_Sistema). Cartera_G lee sus teléfonos directo de su BD; en PASOS 3 solo sus correos.
    pasos = elegir_pasos()

    # Validar que los archivos necesarios existan antes de empezar
    necesarios = (([master, scoring, correos] if ids_crm_sistema else [])
                  + ([cartera_g, correos] if con_cartera_g else []))
    for script in necesarios:
        if not os.path.exists(script):
            print(f"❌ ERROR PREVIO: No se encuentra el archivo: {script}")
            sys.exit(1)

    print("\nIniciando Pipeline de Ejecución Secuencial...")
    print("Carteras: " + ", ".join(
        CARTERA_G_BD["nombre"] + " (BD Cartera_G)" if c == "CARTERA_G" else CATALOGO_CARTERAS[c]["nombre"]
        for c in elegidas))
    print(f"PASOS {pasos}")
    total_start = time.time()
    fallos = []

    # --- 1) Carteras de bd_crm: master + scoring, cartera por cartera ---
    # Se corre una cartera a la vez para que, si la BD falla en una, el scoring
    # de esa cartera NO corra sobre el telefono_manejo de una corrida anterior.
    for cid in ids_crm_sistema:
        nom_cart = CATALOGO_CARTERAS[cid]["nombre"]
        if not run_script(master, [str(cid), str(pasos)], detener_si_falla=False):
            fallos.append(f"master_strategy.py ({nom_cart})")
            print(f"⏭️  Se omite el scoring de {nom_cart} porque la extracción falló.")
            continue
        if pasos in (1, 3):
            continue   # telefono_manejo.csv no cambió: el scoring sería el mismo

        nom = nombre_scoring(cid)
        if nom is None:
            print(f"\nℹ️  {nom_cart}: no tiene configuración de scoring "
                  f"en cartera_config.CARTERAS — se omite 03_scoring_telefonos.py.")
            continue
        if cid in SCORE_DESDE_BD:
            continue   # TAREA-077: el ranking de la noche ya vino en telefono_manejo.csv (telefonos1.py)
        if not run_script(scoring, [nom], detener_si_falla=False):
            fallos.append(f"03_scoring_telefonos.py ({nom})")

    # --- 2) Cartera_G: su propia BD y su propio script ---
    # TAREA-079: sus correos ya no salen a diario; solo en PASOS 3 (y entonces solo los correos).
    if con_cartera_g:
        if pasos == 3:
            if not run_script(correos, ["CARTERA_G"], detener_si_falla=False):
                fallos.append(f"correos.py ({CARTERA_G_BD['nombre']})")
        elif not run_script(cartera_g, detener_si_falla=False):
            fallos.append(CARTERA_G_BD["script"])

    total_elapsed = time.time() - total_start
    if fallos:
        print(f"\n⚠️ PIPELINE TERMINÓ CON ERRORES en: {', '.join(fallos)}")
        print(f"Tiempo total de ejecución: {total_elapsed:.2f} segundos.")
        sys.exit(1)
    print(f"\n🎉 PIPELINE COMPLETADO EXITOSAMENTE.")
    print(f"Tiempo total de ejecución: {total_elapsed:.2f} segundos.")


if __name__ == "__main__":
    main()