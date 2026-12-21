# =============================================================================
# sms_diario.py — del run_pipeline al CSV de «SMS corto» en un solo paso (TAREA-090, Analista 2026-11-24)
# -----------------------------------------------------------------------------
# Analista: «talvez podemos llegar ahi sin hacer tanta cosa talvez con un scrip». Hace, sin menús ni navegador:
#   1. master_strategy.py <cartera> 2      (lo mismo que run_pipeline: Alarmas, Pagos y telefono_manejo.csv)
#   2. 03_scoring_telefonos.py             (Score_Numero y Rank por teléfono; se salta en CARTERA_B y Cartera_C,
#                                           que ya los traen de la noche, igual que run_pipeline)
#   3. Dashboard de Estrategia por dentro  (su API con el test_client de Flask: no hace falta abrirlo):
#        /load_local con la carpeta del día -> quita a los clientes de Alarmas.csv y Pagos.csv
#        /export key=smsc con las cosechas pedidas -> el mismo CSV que baja la pestaña «SMS corto»
#   4. Guarda el CSV en la carpeta del día con el nombre estándar (ej. 20261124_SMSC_CRA.csv) y un resumen
#      .txt, y revisa las reglas de la plantilla de Crm_Sistema (documento >= 8, teléfono 9 dígitos que empieza
#      en 9, speech <= 160).
# NO envía nada: subir el CSV a Crm_Sistema y darle a «Enviar SMS» sigue siendo de Analista.
# Solo lee la BD (master_strategy, con el usuario de lectura de siempre). No escribe en BD_HISTORICO_*.
#
# Uso (desde C:\EMPRESA_DATA):
#   python sms_diario.py                                  (Cartera_A 57, cosechas CARTERA_E01 a CARTERA_E06, tenor 1,
#                                                          solo el mejor teléfono de cada cliente)
#   python sms_diario.py --cosechas CARTERA_E01-CARTERA_E06 --max-tel 0   (todos los teléfonos)
#   python sms_diario.py --carpeta "C:\EMPRESA_EQUIPO\CARTERA_A\ESTRATEGIA_DIARIA\2026-11\Estrategia 24-11 (57-Cartera_A)"
#   opciones: --cartera 57 · --tenor 1 · --nro-modo asesoras|asesora_principal · --max-tel N (los N mejores teléfonos de
#             cada cliente, por Rank; por defecto 1, Analista 2026-11-24: «solo el mejor telefono q encuentre en el dia
#             el score osea solo 1»; 0 = todos) · --sin-pipeline (usa la carpeta de hoy tal cual)
#             · --sin-score · --salida RUTA.csv
# Códigos: 0 ok · 1 error · 2 el export salió vacío o con filas que Crm_Sistema rechaza.
# =============================================================================
import argparse
import importlib.util
import numpy as np
import io
import json
import os
import re


def _familia(c):
    """Familia de una cosecha. Con los nombres anonimizados (CARTERA_E01, COD_DQ02) se quita el número final;
    con cualquier otro código se toman 4 caracteres, como en el original."""
    c = re.sub(r"[^A-Z0-9_]", "", c)
    return re.sub(r"\d+$", "", c) if c.startswith(("CARTERA_", "COD_")) else c[:4]
import subprocess
import sys
import time
from datetime import datetime

RUTA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RUTA)
DASHBOARD = os.path.join(RUTA, "Dashboard de Estrategia")

from cartera_config import CATALOGO_CARTERAS, CARTERAS, carpeta_cartera  # noqa: E402

SCORE_DESDE_BD = {50, 19}          # igual que run_pipeline.py: el ranking ya viene de la noche
COSECHAS_POR_DEFECTO = "CARTERA_E01-CARTERA_E06"
ESPERA_CARGA_S = 600               # tope para que el dashboard cargue la carpeta
CODIGO_CARTERA = [("CARTERA_C", "CRC"), ("CARTERA_R", "CRC"), ("CARTERA_A", "CRA"), ("CARTERA_O", "CRO"),
                  ("CARTERA_G", "CRG"), ("CARTERA_H", "CRH"), ("CARTERA_B", "CARTERA_B")]   # = CODIGO_CARTERA de main.js


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def correr(script, args):
    """Mismo modo que run_pipeline.run_script. Devuelve True si terminó bien."""
    log(f"▶ {os.path.basename(script)} {' '.join(args)}")
    t0 = time.time()
    r = subprocess.run([sys.executable, "-X", "utf8", script, *args])
    log(f"{'✅' if r.returncode == 0 else '❌'} {os.path.basename(script)} · código {r.returncode} · "
        f"{time.time() - t0:.0f} s")
    return r.returncode == 0


def expandir_cosechas(txt):
    """'CARTERA_E01-CARTERA_E06' -> CARTERA_E01..CARTERA_E06; 'CARTERA_E01,CARTERA_E03' -> esas dos. Se pueden mezclar."""
    out = []
    for parte in [p.strip().upper() for p in txt.split(",") if p.strip()]:
        m = re.fullmatch(r"([A-Z][A-Z_]*?)(\d+)-([A-Z][A-Z_]*?)?(\d+)", parte)
        if m and (m.group(3) in (None, m.group(1))):
            pre, a, b = m.group(1), m.group(2), m.group(4)
            ancho = len(a)
            for n in range(int(a), int(b) + 1):
                out.append(f"{pre}{n:0{ancho}d}")
        else:
            out.append(parte)
    return list(dict.fromkeys(out))


def rank_valido(p):
    """TAREA-090 r2 (Revision-090-07): filas con un Rank entero y positivo en el archivo que va a abrir el dashboard."""
    import pandas as pd
    try:
        r = pd.read_csv(p, dtype=str, encoding="utf-8-sig", usecols=["Rank"], keep_default_na=False)["Rank"]
    except (ValueError, OSError):      # sin columna Rank o ilegible
        return 0
    n = pd.to_numeric(r.str.strip(), errors="coerce")         # r3 (Revision-090-16): sin recortar «.0» (1.05 no es 15)
    return int((np.isfinite(n) & (n >= 1) & (n == np.floor(n))).sum())


def aparta_scoring_viejo(cid):
    """r3 (Revision-090-15): el scoring viejo se renombra solo en las carteras que calculan el Rank en el equipo (como Cartera_A).
    En 19 y 50 el Rank viene de la noche dentro de telefono_manejo.csv: ahí todo queda como antes."""
    return cid not in SCORE_DESDE_BD


def carpeta_de_hoy(cid):
    nombre = CATALOGO_CARTERAS[cid]["nombre"]
    hoy = datetime.now()
    return os.path.join(carpeta_cartera(cid), "ESTRATEGIA_DIARIA", f"{hoy:%Y-%m}",
                        f"Estrategia {hoy:%d-%m} ({cid}-{nombre})")


def nombre_scoring(cid):
    for nombre, cfg in CARTERAS.items():
        if cfg.get("id_cartera") == str(cid):
            return nombre
    return None


def codigo_cartera(nombre):
    n = nombre.upper()
    for txt, cod in CODIGO_CARTERA:
        if txt in n:
            return cod
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"^(CARTERA|COD)_", "", n))[:3]


def cargar_dashboard():
    """Importa app.py del dashboard como módulo (no abre puerto ni navegador)."""
    spec = importlib.util.spec_from_file_location("dashboard_app", os.path.join(DASHBOARD, "app.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, DASHBOARD)
    spec.loader.exec_module(mod)
    return mod


def esperar_carga(cli):
    t0 = time.time()
    ultimo = None
    while time.time() - t0 < ESPERA_CARGA_S:
        a = cli.get("/avance").get_json()
        t = a.get("trabajo") or {}
        if t.get("estado") in ("ok", "error"):
            return t.get("resultado") or {}
        etapa = (a.get("etapa"), a.get("pct"))
        if etapa != ultimo:
            log(f"   dashboard: {a.get('etapa')} {a.get('pct') or ''}")
            ultimo = etapa
        time.sleep(1)
    return {"error": f"el dashboard no terminó de cargar en {ESPERA_CARGA_S} s"}


def revisar_crm_sistema(df):
    """Filas que la plantilla de Crm_Sistema rechazaría (pantalla «Importar Envío SMS Masivo Excel»)."""
    doc = df["Documento"].astype(str).str.strip()
    tel = df["Telefono"].astype(str).str.strip()
    sp = df["Speech"].astype(str)
    return {
        "documento_corto": int((doc.str.len() < 8).sum()),
        "telefono_invalido": int((~tel.str.fullmatch(r"9\d{8}")).sum()),
        "speech_largo": int((sp.str.len() > 160).sum()),
        "speech_vacio": int((sp.str.strip() == "").sum()),
    }


def main():
    ap = argparse.ArgumentParser(description="Del run_pipeline al CSV de SMS corto (TAREA-090). No envía nada.")
    ap.add_argument("--cartera", type=int, default=57)
    ap.add_argument("--cosechas", default=COSECHAS_POR_DEFECTO)
    ap.add_argument("--carpeta", help="carpeta del día ya armada (salta los pasos 1 y 2 salvo que falte el score)")
    ap.add_argument("--sin-pipeline", action="store_true", help="usa la carpeta de hoy sin correr master_strategy")
    ap.add_argument("--sin-score", action="store_true", help="no corre el 03")
    ap.add_argument("--tenor", default="1")
    ap.add_argument("--plantilla", default=None,
                    help="tenor propio (texto con {banco}, {nombre_deudor}, {nro_operador}…); reemplaza a --tenor. "
                         "TAREA-092: el del cierre de mes de Analista (24-11)")
    ap.add_argument("--nro-modo", choices=("asesoras", "asesora_principal"), default="asesoras")
    ap.add_argument("--max-tel", type=int, default=1,
                    help="N mejores teléfonos por cliente (Rank 1..N); por defecto 1 (Analista 24-11); 0 = todos")
    ap.add_argument("--salida", help="ruta del CSV (por defecto, en la carpeta del día con el nombre estándar)")
    a = ap.parse_args()
    if a.plantilla:                       # el Dashboard lo valida (campos que existen, largo) igual que en pantalla
        a.tenor = "custom"

    if a.cartera not in CATALOGO_CARTERAS:
        log(f"❌ Cartera {a.cartera} no está en CATALOGO_CARTERAS.")
        return 1
    nom_cart = CATALOGO_CARTERAS[a.cartera]["nombre"]
    cosechas = expandir_cosechas(a.cosechas)
    log(f"Cartera {a.cartera}-{nom_cart} · cosechas {', '.join(cosechas)} · tenor {a.tenor} · "
        f"números {a.nro_modo} · teléfonos por cliente {a.max_tel or 'todos'}")

    # 1. Extracción
    carpeta = a.carpeta.strip().strip('"') if a.carpeta else carpeta_de_hoy(a.cartera)
    if not a.carpeta and not a.sin_pipeline:
        if not correr(os.path.join(RUTA, "master_strategy.py"), [str(a.cartera), "2"]):
            return 1
    base = os.path.join(carpeta, "telefono_manejo.csv")
    if not os.path.isfile(base):
        log(f"❌ No está {base}.")
        return 1
    for f in ("Alarmas.csv", "Pagos.csv"):
        if not os.path.isfile(os.path.join(carpeta, f)):
            log(f"❌ Falta {f} en la carpeta: sin él no se puede quitar a esos clientes. No se arma el SMS.")
            return 1

    # 2. Score de teléfonos
    scoring = os.path.join(carpeta, "telefono_manejo_scoring_tel.csv")
    al_dia = os.path.isfile(scoring) and os.path.getmtime(scoring) >= os.path.getmtime(base)
    if a.sin_score or a.cartera in SCORE_DESDE_BD:
        pass
    elif al_dia:
        log("Score de teléfonos ya al día (telefono_manejo_scoring_tel.csv más nuevo que la base).")
    else:
        nom = nombre_scoring(a.cartera)
        # Con la carpeta de hoy, por nombre (mismo histórico que run_pipeline); con otra carpeta, por ruta y sin
        # tocar el histórico.
        args = [nom] if (nom and not a.carpeta) else [carpeta, "--sin-historico"]
        if not correr(os.path.join(RUTA, "03_scoring_telefonos.py"), args):
            log("⚠️ Falló el score de teléfonos: se sigue con la base sin Rank.")
    # TAREA-090 r2 (Revision-090-07): el dashboard abre telefono_manejo_scoring_tel.csv si existe, aunque sea de antes. Si no es
    # de esta base (el 03 falló o no corrió), se le cambia el nombre (no se borra) para que no se use un Rank viejo.
    fresco = os.path.isfile(scoring) and os.path.getmtime(scoring) >= os.path.getmtime(base)
    if os.path.isfile(scoring) and not fresco and aparta_scoring_viejo(a.cartera):
        viejo = f"{scoring}.viejo_{datetime.now():%H%M%S}"
        os.replace(scoring, viejo)
        log(f"⚠️ telefono_manejo_scoring_tel.csv era de antes que la base: renombrado a {os.path.basename(viejo)}.")
    n_rank = rank_valido(scoring) if fresco else 0
    if fresco:
        log(f"Rank del día: {n_rank:,} filas con un Rank válido.")
    if a.max_tel and a.cartera not in SCORE_DESDE_BD and not n_rank:
        log("❌ Elegir el mejor teléfono necesita el Rank del día (telefono_manejo_scoring_tel.csv de esta base, con "
            "Rank) y no está. Revisa el 03 o usa --max-tel 0 (todos los teléfonos).")
        return 1

    # 3. Dashboard por dentro
    log("Cargando la carpeta en el Dashboard de Estrategia (sin abrirlo)…")
    app_mod = cargar_dashboard()
    cli = app_mod.app.test_client()
    r = cli.post("/load_local", json={"path": carpeta})
    if r.status_code != 200 or (r.get_json() or {}).get("error"):
        log(f"❌ Dashboard: {(r.get_json() or {}).get('error', r.status_code)}")
        return 1
    res = esperar_carga(cli)
    if res.get("error"):
        log(f"❌ Dashboard: {res['error']}")
        return 1
    cargados = app_mod.global_data["files_loaded"]
    if not (cargados.get("alarmas") and cargados.get("pagos") and cargados.get("base")):
        log(f"❌ El dashboard no cargó todo: {cargados}")
        return 1
    excl = app_mod.exclude_stats()
    df_base = app_mod.global_data["df_base"]
    en_base = set(df_base["cosecha"].astype(str).str.upper().unique())
    # Clientes del filtro (cosechas, sin Alarmas ni Pagos): para ver cuántos se quedan sin SMS (TAREA-090 r2, Revision-090-07)
    mg = app_mod.build_mask({"g_cosechas": cosechas, "channel_filters": {}})
    clientes_filtro = int(df_base.loc[mg[0], "doc_cartera"].nunique()) if mg is not None else 0
    faltan = [c for c in cosechas if c not in en_base]
    if faltan:
        log(f"⚠️ Cosechas que no están en la base de hoy: {', '.join(faltan)}")

    ch = {"nroModo": a.nro_modo, "smsOff": [], "tenor": a.tenor}
    if a.plantilla:
        ch["tenorCustom"] = a.plantilla
    if a.max_tel:
        ch["ranks"] = [f"1-{a.max_tel}"]
    cod = codigo_cartera(nom_cart)
    nombre_std = f"{datetime.now():%Y%m%d}_SMSC_{cod}" + (
        f"_{_familia(cosechas[0])}" if len(cosechas) == 1 else "")
    payload = {"key": "smsc", "tenor": a.tenor, "g_carteras": [], "g_cosechas": cosechas,
               "channel_filters": ch, "is_consolidados": False, "nombre_archivo": nombre_std}
    r = cli.post("/export", json=payload)
    if r.mimetype == "application/json":
        log(f"❌ Export: {(r.get_json() or {}).get('error')}")
        return 2
    salida = a.salida or os.path.join(carpeta, f"{nombre_std}.csv")
    with open(salida, "wb") as fh:
        fh.write(r.data)
    resumen_dash = json.loads(r.headers.get("X-Resumen") or "{}")

    # 4. Revisión y resumen
    import pandas as pd
    df = pd.read_csv(io.BytesIO(r.data), dtype=str, encoding="utf-8-sig", keep_default_na=False)
    malos = revisar_crm_sistema(df)
    por_cliente = df.groupby("Documento").size()
    lineas = [
        f"SMS corto · {nom_cart} · {datetime.now():%Y-%m-%d %H:%M}",
        f"Carpeta: {carpeta}",
        f"CSV: {salida}",
        f"Cosechas: {', '.join(cosechas)}" + (f" (no estaban hoy: {', '.join(faltan)})" if faltan else ""),
        f"Tenor: {a.tenor}" + (f" «{a.plantilla}»" if a.plantilla else "") +
        f" · números: {a.nro_modo} · teléfonos por cliente: {a.max_tel or 'todos'}",
        f"Alarmas + Pagos: {excl['excl_total']:,} DNI · {excl['excl_match']:,} estaban en la base y se quitaron",
        f"Clientes del filtro (cosechas, sin Alarmas ni Pagos): {clientes_filtro:,} · sin SMS (sin teléfono con Rank "
        f"o sin datos para el mensaje): {max(clientes_filtro - df['Documento'].nunique(), 0):,}",
        f"Registros (SMS): {len(df):,} · clientes: {df['Documento'].nunique():,} · "
        f"teléfonos distintos: {df['Telefono'].nunique():,}",
        f"Clientes con más de 2 SMS: {int((por_cliente > 2).sum()):,} (máx. {int(por_cliente.max()) if len(df) else 0})",
        f"Filas que Crm_Sistema rechazaría: {malos}",
        f"Resumen del dashboard: {json.dumps(resumen_dash, ensure_ascii=False)}",
        "NO SE ENVIÓ NADA: falta subir el CSV a Crm_Sistema (cartera y campaña) y que Analista dé «Enviar SMS».",
    ]
    with open(os.path.splitext(salida)[0] + "_resumen.txt", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lineas) + "\n")
    print("\n" + "\n".join(lineas))
    if df.empty or any(malos.values()):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
