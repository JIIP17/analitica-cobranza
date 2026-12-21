# -*- coding: utf-8 -*-
"""Datos de la página «Evolución de pagos por cuadrante» (Equipo, 2-nov-2026, pedido de Analista).

Junta, para una cartera, una campaña y un mes:
  - las fotos diarias de la estrategia (prioridad P1–P4 de cada cliente en cada carpeta «Estrategia DD-MM (...)»),
    leídas una sola vez y guardadas en cache\\<cartera>\\<AAAA-MM>\\;
  - los pagos de la campaña, consultados en la BD en el momento (solo SELECT); si la BD no responde, el Pagos.csv más
    reciente del mes;
y arma el tablero (mismo diseño que los de Cartera_C y Cartera_A en OneDrive) con plantilla_evolucion.html.

Solo lee: no cambia las estrategias, el modelo ni la BD. El tablero y el cache tienen DNI: no salen de esta PC.
"""
import csv
import hashlib
import html
import json
import os
import re
import shutil
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

CARPETA = Path(__file__).resolve().parent
CONFIG = CARPETA / "config_evolucion.json"
PLANTILLA = CARPETA / "plantilla_evolucion.html"
CACHE = CARPETA / "cache"
LIMA = timezone(timedelta(hours=-5))
MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Setiembre", "Octubre",
         "Noviembre", "Diciembre"]
PAT = re.compile(r"^Estrategia (\d{2})-(\d{2}) \(([^)]*)\)$")
MIN_ESTABLE = 10            # minutos sin cambios antes de leer una foto (que la estrategia haya terminado de escribirse)
OD = r"C:\Users\usuario\OneDrive - EMPRESA_SAC"
PV = r"C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A"

CONFIG_INICIAL = {
    "nota": "Rutas y ajustes de la página. Se puede editar con el Bloc de notas (respetar comillas y comas).",
    "pagos_cuarentena": [360622],
    "carteras": {
        "57": {
            "nombre": "Cartera_A (57)", "tipo": "cartera_a", "patron": "57-Cartera_A", "foto": "telefono_manejo.csv",
            "raiz": OD + r"\BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA",
            "cache_previo": OD + r"\BD_HISTORICO_Cartera_A\_Analisis_Evolucion_Cuadrantes\cache",
            "vlab": {"simple": "puntaje simple (modelo en sombra)", "xgb": "modelo XGBoost"},
            "version": "xgb",
            "meses": {"2026-10": {"base": "2210", "versiones": [["0110", "simple"], ["2210", "xgb"]],
                                  "eventos": {"2110_2210": "Cambio de orden: puntaje simple → modelo XGBoost"}}},
        },
        "19": {
            "nombre": "Cartera_C (19)", "tipo": "cartera_c", "patron": "19-Cartera_C Masiva",
            "foto": "telefono_manejo_scoring_tel.csv", "motor": "CARTERA_C",
            "raiz": OD + r"\BD_HISTORICO_Cartera_C",
            "cache_previo": OD + r"\BD_HISTORICO_Cartera_C\_Analisis_Evolucion_Cuadrantes\cache",
            "vlab": {"v1": "motor v1", "v2.1": "motor v2.1 · tope de 20 mil en P1",
                     "v2.2": "motor v2.2 · montos corregidos, P4 “Cobertura Básica”"},
            "meses": {"2026-10": {"base": "0310", "eventos": {
                "0110_0310": "Motor v1 → v2.1 y tope de 20 mil en P1",
                "0710_0910": "Motor v2.2 (montos corregidos) y P4 renombrado",
                "0910_1210": "Probable efecto de la corrección de monto_campania del 09-10",
                "1510_1810": "Sin causa documentada", "2110_2210": "Alta de N cuentas (+N clientes)"}}},
        },
        "50": {
            "nombre": "CARTERA_B Castigo (50)", "tipo": "cartera_c", "patron": "50-CARTERA_B-Castigo",
            "foto": "telefono_manejo_scoring_tel.csv", "motor": "CARTERA_B",
            "raiz": OD + r"\BD_HISTORICO_CARTERA_B_Castigo",
            "vlab": {"v1": "motor v1", "v2.1": "motor v2.1", "v2.2": "motor v2.2"},
            "meses": {"2026-10": {"base": "0310", "eventos": {"0210_0310": "Motor v1 → v2.1"}}},
        },
    },
    "modelo_cartera_a": {
        "fotos": PV + r"\app_modelo_cartera_a\salidas\oficial\fotos",
        "retro_as": PV + r"\auditoria_externa\metricas_mensuales.csv",
        "importancia": "importancia_variables.csv",
    },
}

TEXTOS = {   # cómo se llama la capa del «punto» en cada cartera
    "cartera_a": {},   # los de la plantilla: alarma del asesor
    "cartera_c": {"seg_corto": "en seguimiento", "seg_titulo": "En seguimiento", "sin_seg": "En frío",
                   "seg_entro": "Entró a seguimiento antes de pagar",
                   "seg_leyenda": "Punto ● en la barra = en seguimiento (negociación o alarma)",
                   "seg_nota": "“En frío” = sin negociación ni alarma registradas en la foto previa.",
                   "seg_foto": "En seguimiento (dentro de P1): ", "seg_falta": "Sin capa de seguimiento (motor v1)",
                   "pct": "Valor de negociación"},
}


class Aviso(Exception):
    """Error para mostrar tal cual en la página."""


# ----------------------------------------------------------------- utilidades
def ahora():
    return datetime.now(LIMA).replace(tzinfo=None)


def lima(ts):
    return datetime.fromtimestamp(ts, LIMA).replace(tzinfo=None)


def dm(k):
    return k[:2] + "-" + k[2:]


def orden(k):
    return (int(k[2:]), int(k[:2]))


def leer_json(p, defecto):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def escribir(p, texto):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(texto)
    os.replace(tmp, p)


def guardar_json(p, obj):
    escribir(p, json.dumps(obj, ensure_ascii=False, indent=1))


def js(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def config():
    if not CONFIG.exists():
        guardar_json(CONFIG, CONFIG_INICIAL)
    c = leer_json(CONFIG, None)
    if c is None:
        raise Aviso(f"No se puede leer {CONFIG.name}: revisa que el archivo esté bien escrito (comillas y comas).")
    # carteras y datos nuevos de la configuración inicial (p. ej. CARTERA_B Castigo, 2-nov): se agregan sin tocar lo editado
    cambio = False
    for k, v in CONFIG_INICIAL["carteras"].items():
        if k not in c.setdefault("carteras", {}):
            c["carteras"][k] = v
            cambio = True
        elif "motor" in v and "motor" not in c["carteras"][k]:
            c["carteras"][k]["motor"] = v["motor"]
            cambio = True
    if cambio:
        guardar_json(CONFIG, c)
    return c


# ----------------------------------------------------------------------- BD
def leer_env():
    valores = {}
    ruta = CARPETA / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, _, v = linea.partition("=")
                valores[k.strip()] = v.strip().strip("'\"")
    return valores


def conectar():
    try:
        import pymysql
    except ImportError:
        raise Aviso("Falta el paquete pymysql (pip install pymysql).")
    env = leer_env()
    leer = lambda n: os.environ.get(n) or env.get(n, "")
    faltan = [n for n in ("DB_HOST", "DB_USER", "DB_PASSWORD") if not leer(n)]
    if faltan:
        raise Aviso(f"Faltan {', '.join(faltan)} en el .env de esta carpeta.")
    try:
        return pymysql.connect(host=leer("DB_HOST"), port=int(leer("DB_PORT") or 3306), user=leer("DB_USER"),
                               password=leer("DB_PASSWORD"), database=leer("DB_NAME") or "bd_crm",
                               charset="utf8mb4", connect_timeout=15, read_timeout=120)
    except Exception as e:
        raise Aviso(f"No se pudo conectar a la base de datos: {type(e).__name__}: {e}")


def consultar(sql, params=()):
    """DataFrame de un SELECT. Se puede reemplazar en las pruebas (BD simulada)."""
    conn = conectar()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        conn.close()


def campanas(carteras):
    ids = ",".join(str(int(c)) for c in carteras)
    df = consultar(f"""
        SELECT ca.idCampana, ca.Cartera_id, ca.nombre, DATE_FORMAT(ca.fecha_inicio, '%%Y-%%m-%%d') AS fecha_inicio,
               DATE_FORMAT(ca.fecha_fin, '%%Y-%%m-%%d') AS fecha_fin, ca.activo
        FROM campana ca
        WHERE ca.eliminado = 0 AND ca.Cartera_id IN ({ids}) AND ca.fecha_inicio >= '2026-05-01'
        ORDER BY ca.Cartera_id, ca.fecha_inicio DESC, ca.idCampana DESC""")
    df["idCampana"] = df["idCampana"].astype(str)
    df["Cartera_id"] = df["Cartera_id"].astype(str)
    return df


def pagos_bd(campana, anio, mes, cuarentena):
    """Pagos de la campaña con fecha de pago en el mes, en soles. Columnas: idPago, deudor_id, doc, fp, m."""
    ini = date(anio, mes, 1)
    fin = date(anio + (mes == 12), mes % 12 + 1, 1)
    excl = ",".join(str(int(x)) for x in cuarentena) or "0"
    df = consultar(f"""
        SELECT p.idPago, p.Deudor_id, d.documento, p.fecha_pago, p.monto, p.moneda, p.tipo_cambio
        FROM pago p JOIN deudor d ON d.idDeudor = p.Deudor_id
        WHERE p.Campana_id = %s AND p.eliminado = 0 AND p.idPago NOT IN ({excl})
          AND p.fecha_pago >= %s AND p.fecha_pago < %s""", (int(campana), ini.isoformat(), fin.isoformat()))
    return normalizar_pagos(df)


def normalizar_pagos(df):
    if df.empty:
        return pd.DataFrame(columns=["idPago", "deudor_id", "doc", "fp", "m"])
    m = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
    if "moneda" in df.columns:
        tc = pd.to_numeric(df.get("tipo_cambio"), errors="coerce").fillna(1.0)
        m = m.where(df["moneda"].astype(str).str.strip().isin(["S", ""]), (m * tc).round(2))
    out = pd.DataFrame({
        "idPago": df["idPago"].astype(str) if "idPago" in df.columns else "",
        "deudor_id": df["Deudor_id"].astype(str) if "Deudor_id" in df.columns else "",
        "doc": df["documento"].astype(str).str.strip(),
        "fp": pd.to_datetime(df["fecha_pago"].astype(str).str.slice(0, 19), errors="coerce"),
        "m": m.astype(float)})
    return out[(out["doc"] != "") & out["fp"].notna()].reset_index(drop=True)


def pagos_csv(carpetas, campana, anio, mes):
    """Respaldo sin BD: el Pagos.csv más reciente del mes (solo trae documento, fecha y monto)."""
    for k in sorted(carpetas, key=orden, reverse=True):
        p = carpetas[k] / "Pagos.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype=str, encoding="utf-8-sig", keep_default_na=False)
        if "idCampana" in df.columns:
            df = df[df["idCampana"].str.strip() == str(campana)]
        if {"moneda", "total_monto"} <= set(df.columns):
            df = df.assign(monto=[t if str(mo).strip() not in ("S", "") else m
                                  for m, mo, t in zip(df["monto"], df["moneda"], df["total_monto"])])
        df = df.assign(moneda="S", tipo_cambio=1)
        out = normalizar_pagos(df)
        out = out[(out["fp"].dt.year == anio) & (out["fp"].dt.month == mes)].reset_index(drop=True)
        if not out.empty:
            return out, k
    raise Aviso("No hay pagos de la campaña en la BD ni en los Pagos.csv del mes.")


# ------------------------------------------------------------------- fotos
def buscar_carpetas(cfg, anio, mes):
    raiz = Path(cfg["raiz"])
    if not raiz.exists():
        raise Aviso(f"No existe la carpeta de estrategias {raiz}.")
    enc = {}
    for r, dirs, _ in os.walk(raiz):
        dirs.sort()
        seguir = []
        for d in dirs:
            m = PAT.match(d)
            if m:
                if int(m.group(2)) == mes and cfg["patron"] in m.group(3):
                    k = m.group(1) + m.group(2)
                    p = Path(r) / d
                    if k not in enc and (p / cfg["foto"]).exists() and \
                            datetime(anio, mes, 1) <= lima((p / cfg["foto"]).stat().st_mtime) < datetime(anio, mes, 1) + timedelta(days=45):
                        enc[k] = p
            elif not d.startswith("_"):
                seguir.append(d)
        dirs[:] = seguir
    return enc


def version_de(cfg, ajustes, k, carpeta, previa):
    if cfg["tipo"] == "cartera_c":
        for p in sorted(carpeta.glob("modelo_meta_*.json")):
            v = leer_json(p, {}).get("version")
            if v:
                return str(v)
        return previa or "v1"
    v = cfg.get("version", "xgb")
    for d, nombre in ajustes.get("versiones", []):
        if orden(d) <= orden(k):
            v = nombre
    return v


def leer_foto(cfg, ajustes, k, carpeta, previa, cache, anio):
    """Una pasada por cliente de la foto; la guarda en cache. Devuelve su metadato, o None si cambió mientras se leía."""
    src = carpeta / cfg["foto"]
    st0 = src.stat()
    t = time.time()
    hdr = pd.read_csv(src, nrows=0, encoding="utf-8-sig").columns.tolist()
    base = {"f": k, "fecha": "%d-%s-%s" % (anio, k[2:], k[:2]), "asof": lima(st0.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "src": str(src), "src_mtime": st0.st_mtime, "src_size": st0.st_size}
    if cfg["tipo"] == "cartera_a":
        if "prioridad" not in hdr or "Doc_Cartera" not in hdr or "idCartera" not in hdr:
            return dict(base, sin_prioridad=True)
        cols = [c for c in ("Doc_Cartera", "idCartera", "prioridad", "score_modelo") if c in hdr]
        partes = []
        for ch in pd.read_csv(src, usecols=cols, dtype=str, encoding="utf-8-sig", chunksize=400000):
            ch = ch[ch["idCartera"].fillna("").str.strip() == cfg.get("cartera_id", "57")].copy()
            ch["Doc_Cartera"] = ch["Doc_Cartera"].fillna("").str.strip()
            partes.append(ch.drop_duplicates("Doc_Cartera"))
        df = pd.concat(partes, ignore_index=True).drop_duplicates("Doc_Cartera")
        pr = df["prioridad"].fillna("").str.strip()
        if not (pr != "").any():
            return dict(base, sin_prioridad=True)
        out = pd.DataFrame({"doc": df["Doc_Cartera"].values,
                            "Q": [p[1] if p in ("P1", "P2", "P3", "P4") else ("PAG" if p == "PAGO_EN_EL_MES" else "NA") for p in pr]})
        seg = None
        al = carpeta / "Alarmas.csv"
        if al.exists():
            a = pd.read_csv(al, dtype=str, encoding="utf-8-sig", sep=None, engine="python")
            if "Documento" in a.columns:
                if "nombre" in a.columns:
                    a = a[a["nombre"].fillna("").str.contains("Cartera_A", case=False)]
                out["seg"] = out["doc"].isin(set(a["Documento"].fillna("").str.strip())).astype(int)
                seg = int(out["seg"].sum())
        if seg is None:
            out["seg"] = ""
        p1_hasta = None
        if "score_modelo" in df.columns:
            s = pd.to_numeric(df["score_modelo"], errors="coerce")
            out["pct"] = [round(100 - float(x), 2) if x == x else "" for x in s]
            p1 = [v for v, q in zip(out["pct"], out["Q"]) if q == "1" and v != ""]
            p1_hasta = round(max(p1), 1) if p1 else None
        else:
            out["pct"] = ""
    else:   # cartera_c: motor de priorización (Cuadrante_Cobranza)
        for c in ("Doc_Cartera", "Cuadrante_Cobranza"):
            if c not in hdr:
                raise Aviso("la foto " + dm(k) + " no tiene la columna " + c)
        cols = [c for c in ("Doc_Cartera", "Cuadrante_Cobranza", "En_Seguimiento", "valor_negociacion") if c in hdr]
        partes = []
        for ch in pd.read_csv(src, usecols=cols, dtype=str, encoding="utf-8-sig", chunksize=400000):
            ch["Doc_Cartera"] = ch["Doc_Cartera"].fillna("").str.strip()
            partes.append(ch.drop_duplicates("Doc_Cartera"))
        df = pd.concat(partes, ignore_index=True).drop_duplicates("Doc_Cartera")
        out = pd.DataFrame({"doc": df["Doc_Cartera"].values,
                            "Q": df["Cuadrante_Cobranza"].str.extract(r"^\s*(?:Prioridad\s*|P)([1-4])\b", expand=False).fillna("NA").values})
        seg = None
        if "En_Seguimiento" in df.columns:
            s = pd.to_numeric(df["En_Seguimiento"], errors="coerce").fillna(0).astype(int)
            out["seg"] = s.values
            seg = int(s.sum())
        else:
            out["seg"] = ""
        if "valor_negociacion" in df.columns:
            v = pd.to_numeric(df["valor_negociacion"], errors="coerce").fillna(0)
            out["pct"] = [round(float(x) * 100, 2) for x in v.rank(ascending=False, pct=True, method="first")]
        else:
            out["pct"] = ""
        p1_hasta = 8.5
    st1 = src.stat()
    if st1.st_mtime != st0.st_mtime or st1.st_size != st0.st_size:
        return None
    tmp = cache / ("foto_" + k + ".csv.gz.tmp")
    out.to_csv(tmp, index=False, compression="gzip")
    os.replace(tmp, cache / ("foto_" + k + ".csv.gz"))
    return dict(base, base=base["asof"], version=version_de(cfg, ajustes, k, carpeta, previa),
                n={str(q): int(c) for q, c in out["Q"].value_counts().items()}, seg=seg, p1_hasta=p1_hasta,
                clientes=int(len(out)), segundos=round(time.time() - t, 1))


# ------------------------------------------------- fotos de la noche (Cartera_A, Analista 18-11)
PAT_NOCHE = re.compile(r"^foto_(\d+)_(\d{4})-(\d{2})-(\d{2})\.csv$")   # sin «_tarde» ni repeticiones
INICIO_GESTION = 8          # hora desde la que se gestiona: una lista publicada antes vale para ese mismo día


def carpeta_noche(conf):
    return Path(conf.get("modelo_cartera_a", {}).get("fotos") or (PV + r"\app_modelo_cartera_a\salidas\oficial\fotos"))


def buscar_noche(conf, campana, anio, mes):
    """Fotos que publica «Prioridades noche» para la campaña: {DDMM de la noche: archivo}. Es la prioridad que queda en la BD."""
    raiz = carpeta_noche(conf)
    # TAREA-085 (Analista, 18-11-2026): desde el cambio, cada foto queda en OneDrive dentro de su noche
    # (BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA\AAAA-MM\Estrategia DD-MM (57-Cartera_A)\); se leen las dos ubicaciones.
    od = Path(conf.get("modelo_cartera_a", {}).get("noche_onedrive") or (OD + r"\BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA"))
    dirs = [raiz] if raiz.exists() else []
    mes_od = od / ("%d-%02d" % (anio, mes))
    if mes_od.exists():
        dirs += sorted(p for p in mes_od.iterdir() if p.is_dir() and p.name.endswith("(57-Cartera_A)"))
    if not dirs:
        raise Aviso(f"No existe la carpeta de fotos de la noche {raiz} ni {mes_od}.")
    enc = {}
    for d in dirs:
        for p in d.iterdir():
            m = PAT_NOCHE.match(p.name)
            if m and m.group(1) == str(campana) and int(m.group(2)) == anio and int(m.group(3)) == mes:
                enc[m.group(4) + m.group(3)] = p
    return enc


def leer_noche(k, src, cache, anio):
    """Una fila por deudor de la foto de la noche (clave = deudor_id). La lista de la noche k rige desde que se publica."""
    st0 = src.stat()
    t = time.time()
    hdr = pd.read_csv(src, nrows=0, encoding="utf-8-sig").columns.tolist()
    noche = date(anio, int(k[2:]), int(k[:2]))
    base = {"f": k, "fecha": (noche + timedelta(days=1)).isoformat(), "asof": lima(st0.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "src": str(src), "src_mtime": st0.st_mtime, "src_size": st0.st_size, "fuente": "noche"}
    if "deudor_id" not in hdr or "prioridad" not in hdr:
        return dict(base, sin_prioridad=True)
    cols = [c for c in ("deudor_id", "prioridad", "posicion", "tipo_puntaje") if c in hdr]
    df = pd.read_csv(src, usecols=cols, dtype=str, encoding="utf-8-sig")
    df["deudor_id"] = df["deudor_id"].fillna("").str.strip()
    df = df[df["deudor_id"] != ""].drop_duplicates("deudor_id")
    pr = df["prioridad"].fillna("").str.strip()
    if not (pr != "").any():
        return dict(base, sin_prioridad=True)
    out = pd.DataFrame({"doc": df["deudor_id"].values,
                        "Q": [p[1] if p in ("P1", "P2", "P3", "P4") else ("PAG" if p == "PAGO_EN_EL_MES" else "NA") for p in pr],
                        "seg": ""})
    p1_hasta = None
    if "posicion" in df.columns:
        pos = pd.to_numeric(df["posicion"], errors="coerce")
        tope = pos.max()
        out["pct"] = [round(float(x) / tope * 100, 2) if x == x and tope == tope and tope > 0 else "" for x in pos]
        p1 = [v for v, q in zip(out["pct"], out["Q"]) if q == "1" and v != ""]
        p1_hasta = round(max(p1), 1) if p1 else None
    else:
        out["pct"] = ""
    tipo = df["tipo_puntaje"].dropna().iloc[0] if "tipo_puntaje" in df.columns and df["tipo_puntaje"].notna().any() else ""
    st1 = src.stat()
    if st1.st_mtime != st0.st_mtime or st1.st_size != st0.st_size:
        return None
    tmp = cache / ("foto_" + k + ".csv.gz.tmp")
    out.to_csv(tmp, index=False, compression="gzip")
    os.replace(tmp, cache / ("foto_" + k + ".csv.gz"))
    return dict(base, base=base["asof"], version="xgb" if tipo == "modelo" else "simple",
                n={str(q): int(c) for q, c in out["Q"].value_counts().items()}, seg=None, p1_hasta=p1_hasta,
                clientes=int(len(out)), segundos=round(time.time() - t, 1))


def fotos_noche_del_mes(cfg, conf, campana, anio, mes, avisos):
    """Como fotos_del_mes, con las fotos de la noche. Las carpetas Estrategia solo se usan para el Pagos.csv de respaldo."""
    cache = CACHE / (cfg["clave"] + "_noche") / ("%d-%02d" % (anio, mes))
    cache.mkdir(parents=True, exist_ok=True)
    meta = leer_json(cache / "fotos.json", None) or {}
    archivos = buscar_noche(conf, campana, anio, mes)
    nuevas = 0
    for k in sorted(archivos, key=orden):
        src = archivos[k]
        st = src.stat()
        if k in meta:
            cambio = abs(st.st_mtime - meta[k]["src_mtime"]) > 2 or st.st_size != meta[k]["src_size"]
            if not cambio:
                continue
            if not meta[k].get("sin_prioridad"):
                avisos.append("La foto de la noche del %s se volvió a escribir el %s: se mantiene la primera versión (%s)."
                              % (dm(k), lima(st.st_mtime).strftime("%d-%m %H:%M"), meta[k]["asof"]))
                continue
            del meta[k]
        if ahora() - lima(st.st_mtime) < timedelta(minutes=MIN_ESTABLE):
            avisos.append("La foto de la noche del %s todavía se está escribiendo: entra en la próxima actualización." % dm(k))
            continue
        try:
            m = leer_noche(k, src, cache, anio)
        except Exception as e:
            avisos.append("No se pudo leer la foto de la noche del %s (%s: %s)." % (dm(k), type(e).__name__, str(e)[:120]))
            continue
        if m is None:
            avisos.append("La foto de la noche del %s cambió mientras se leía: entra en la próxima actualización." % dm(k))
            continue
        meta[k] = m
        nuevas += 1
        guardar_json(cache / "fotos.json", meta)
    fotos = sorted([k for k in meta if not meta[k].get("sin_prioridad") and (cache / ("foto_" + k + ".csv.gz")).exists()],
                   key=orden)
    try:
        carpetas = buscar_carpetas(cfg, anio, mes)
    except Aviso:
        carpetas = {}
    return fotos, meta, carpetas, cache, nuevas


def sembrar_cache(cfg, cache, anio, mes):
    """Primera vez: copia las fotos ya leídas por el tablero de OneDrive del mismo mes (evita releerlas)."""
    previo = Path(cfg.get("cache_previo", ""))
    meta = leer_json(previo / "fotos.json", {}) if cfg.get("cache_previo") else {}
    copiadas = {}
    for k, m in meta.items():
        if int(k[2:]) != mes or not str(m.get("fecha", "")).startswith(str(anio)):
            continue
        if m.get("sin_prioridad"):
            copiadas[k] = m
            continue
        f = previo / ("foto_" + k + ".csv.gz")
        if f.exists() and "n" in m:
            shutil.copyfile(f, cache / f.name)
            copiadas[k] = m
    return copiadas


def fotos_del_mes(cfg, anio, mes, ajustes, avisos):
    """Lee las fotos nuevas del mes y devuelve (claves usables, meta, carpetas)."""
    cache = CACHE / cfg["clave"] / ("%d-%02d" % (anio, mes))
    cache.mkdir(parents=True, exist_ok=True)
    meta = leer_json(cache / "fotos.json", None)
    if meta is None:
        meta = sembrar_cache(cfg, cache, anio, mes)
        guardar_json(cache / "fotos.json", meta)
    carpetas = buscar_carpetas(cfg, anio, mes)
    nuevas = 0
    for k in sorted(carpetas, key=orden):
        src = carpetas[k] / cfg["foto"]
        st = src.stat()
        if k in meta:
            cambio = abs(st.st_mtime - meta[k]["src_mtime"]) > 2 or st.st_size != meta[k]["src_size"]
            if cambio and meta[k].get("sin_prioridad"):
                del meta[k]
            elif cambio:
                avisos.append("La foto del %s se volvió a calcular el %s: se mantiene la primera versión (%s)."
                              % (dm(k), lima(st.st_mtime).strftime("%d-%m %H:%M"), meta[k]["asof"]))
                continue
            else:
                continue
        if ahora() - lima(st.st_mtime) < timedelta(minutes=MIN_ESTABLE):
            avisos.append("La foto del %s todavía se está escribiendo: entra en la próxima actualización." % dm(k))
            continue
        previas = [x for x in sorted(meta, key=orden) if orden(x) < orden(k) and not meta[x].get("sin_prioridad")]
        try:
            m = leer_foto(cfg, ajustes, k, carpetas[k], meta[previas[-1]].get("version") if previas else None, cache, anio)
        except Aviso as e:
            avisos.append(str(e))
            continue
        except Exception as e:
            avisos.append("No se pudo leer la foto del %s (%s: %s)." % (dm(k), type(e).__name__, str(e)[:120]))
            continue
        if m is None:
            avisos.append("La foto del %s cambió mientras se leía: entra en la próxima actualización." % dm(k))
            continue
        meta[k] = m
        nuevas += 1
        guardar_json(cache / "fotos.json", meta)
    fotos = sorted([k for k in meta if not meta[k].get("sin_prioridad") and (cache / ("foto_" + k + ".csv.gz")).exists()],
                   key=orden)
    return fotos, meta, carpetas, cache, nuevas


def cargar_foto(cache, k):
    x = pd.read_csv(cache / ("foto_" + k + ".csv.gz"), dtype=str, keep_default_na=False, compression="gzip")
    return x.drop_duplicates("doc").set_index("doc")


# ----------------------------------------------------------------- tablero
def codigos(cache, pagos):
    ruta = cache / "codigos.csv"
    reg = {}
    if ruta.exists():
        with open(ruta, encoding="utf-8", newline="") as fh:
            reg = {r["codigo"]: r["documento"] for r in csv.DictReader(fh)}
    d2c = {d: c for c, d in reg.items()}
    sig = max([int(c[1:]) for c in reg if c[1:].isdigit()] + [0]) + 1
    nuevo = False
    for d in pagos.sort_values(["fp", "doc"], kind="mergesort").drop_duplicates("doc")["doc"]:
        if d not in d2c:
            c = "C%02d" % sig
            sig += 1
            reg[c] = d
            d2c[d] = c
            nuevo = True
    if nuevo or not ruta.exists():
        tmp = ruta.with_name(ruta.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["codigo", "documento"])
            for c in sorted(reg, key=lambda x: int(x[1:]) if x[1:].isdigit() else 10 ** 9):
                w.writerow([c, reg[c]])
        os.replace(tmp, ruta)
    return d2c


def construir(cache, fotos, meta, pagos, d2c, foto_base, clave_foto="doc"):
    c2d = {d2c[d]: d for d in pagos["doc"].unique()}
    if clave_foto == "doc":
        c2k = dict(c2d)
    else:   # fotos de la noche: el cliente se busca por su deudor_id (el DNI sigue saliendo de los pagos)
        d2k = pagos.drop_duplicates("doc").set_index("doc")[clave_foto].astype(str).str.strip().to_dict()
        c2k = {c: d2k.get(d, "") for c, d in c2d.items()}
    ids = sorted(c2d, key=lambda c: int(c[1:]))
    D = {}
    for c in ids:
        g = pagos[pagos["doc"] == c2d[c]].sort_values(["fp", "m"], kind="mergesort")
        D[c] = {"id": c, "pagos": [[a.strftime("%Y-%m-%d"), float(b)] for a, b in zip(g["fp"], g["m"])],
                "Q": {}, "seg": {}, "pct": {}}
    churn, mb, prev, base = [], {}, None, None
    for k in fotos:
        x = cargar_foto(cache, k)
        for c, d in c2k.items():
            if d and d in x.index:
                r = x.loc[d]
                D[c]["Q"][k] = r["Q"]
                D[c]["seg"][k] = int(r["seg"]) if r["seg"] != "" else None
                D[c]["pct"][k] = float(r["pct"]) if r["pct"] != "" else None
            else:
                D[c]["Q"][k], D[c]["seg"][k], D[c]["pct"][k] = "AUS", None, None
        q = x[["Q"]]
        if prev is not None:
            j = prev[1].join(q, how="inner", lsuffix="_a", rsuffix="_b")
            j = j[j["Q_a"].isin(list("1234")) & j["Q_b"].isin(list("1234"))]
            cam = int((j["Q_a"] != j["Q_b"]).sum())
            churn.append({"a": prev[0], "b": k, "comunes": int(len(j)), "cambian": cam,
                          "pct": round(cam / len(j) * 100, 3) if len(j) else 0.0,
                          "entran_p1": int(((j["Q_a"] != "1") & (j["Q_b"] == "1")).sum()),
                          "salen_p1": int(((j["Q_a"] == "1") & (j["Q_b"] != "1")).sum())})
        if k == foto_base:
            base = q
        if base is not None and (k != foto_base or k == fotos[-1]):
            j = base.join(q, how="inner", lsuffix="_a", rsuffix="_b")
            mt = pd.crosstab(j["Q_a"], j["Q_b"]).reindex(index=list("1234"), columns=list("1234"), fill_value=0)
            mb[k] = [[int(v) for v in fila] for fila in mt.values.tolist()]
        prev = (k, q)
    DATA = {"fotos": [{x: meta[k].get(x) for x in ("f", "fecha", "asof", "base", "version", "n", "seg", "p1_hasta", "clientes")}
                      for k in fotos], "deudores": [D[c] for c in ids]}
    POP = {"churn": churn, "m03": mb, "nota": "Agregados por cliente (sin datos personales)."}
    return DATA, POP, c2d


def tablero(clave, campana, anio, mes, usar_bd=True):
    """HTML del tablero de una cartera, campaña y mes, y un resumen. Lanza Aviso con un texto para la página."""
    conf = config()
    if clave not in conf["carteras"]:
        raise Aviso("Cartera no configurada: " + clave)
    cfg = dict(conf["carteras"][clave], clave=clave, cartera_id=clave)
    ajustes = cfg.get("meses", {}).get("%d-%02d" % (anio, mes), {})
    avisos = []
    noche = cfg.get("fuente") == "noche"
    if noche:
        fotos, meta, carpetas, cache, nuevas = fotos_noche_del_mes(cfg, conf, campana, anio, mes, avisos)
    else:
        fotos, meta, carpetas, cache, nuevas = fotos_del_mes(cfg, anio, mes, ajustes, avisos)
    if not fotos:
        raise Aviso("Todavía no hay estrategias de %s de %s %d con prioridades." % (cfg["nombre"], MESES[mes].lower(), anio))
    sinprio = sorted([k for k in meta if meta[k].get("sin_prioridad")], key=orden)
    # pagos: BD en el momento; si no responde, el Pagos.csv más reciente
    fuente = ""
    if usar_bd:
        try:
            pagos = pagos_bd(campana, anio, mes, conf.get("pagos_cuarentena", []))
            fuente = "BD a las " + ahora().strftime("%H:%M")
        except Aviso as e:
            avisos.append(str(e) + " Se usó el Pagos.csv más reciente.")
            pagos = None
    else:
        pagos = None
    if pagos is None:
        pagos, kp = pagos_csv(carpetas, campana, anio, mes)
        fuente = "Pagos.csv de la carpeta %s" % dm(kp)
    if pagos.empty:
        raise Aviso("La campaña %s no tiene pagos en %s de %d." % (campana, MESES[mes].lower(), anio))
    if noche and (pagos["deudor_id"].astype(str).str.strip() == "").any():
        avisos.append("Los pagos salieron del Pagos.csv (sin deudor_id): no se pueden cruzar con la foto de la noche; "
                      "pulsa Actualizar cuando la BD responda.")
    foto_base = ajustes.get("base") or fotos[0]
    if foto_base not in fotos:
        foto_base = fotos[0]
    dia0 = pd.Timestamp(meta[fotos[0]]["fecha"])
    primero = pagos.groupby("doc")["fp"].min()
    antes = primero[primero.dt.normalize() < dia0]
    monto_antes = float(pagos[pagos["doc"].isin(antes.index)]["m"].sum())
    pagos = pagos[~pagos["doc"].isin(antes.index)].reset_index(drop=True)
    if pagos.empty:
        raise Aviso("Ningún cliente pagó por primera vez desde el %s." % dm(fotos[0]))
    d2c = codigos(cache, pagos)
    DATA, POP, c2d = construir(cache, fotos, meta, pagos, d2c, foto_base, "deudor_id" if noche else "doc")
    DNI = {c: c2d[c] for c in sorted(c2d, key=lambda x: int(x[1:]))}
    fin_mes = date(anio + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1)
    ult_asof = max(datetime.strptime(meta[k]["asof"], "%Y-%m-%d %H:%M") for k in fotos)
    ult_pago = pagos["fp"].max().date()
    t1 = max(ult_asof.date(), ult_pago, min(ahora().date(), fin_mes)) + timedelta(days=1)
    vlab = cfg.get("vlab", {})
    META = {"t0": dia0.strftime("%Y-%m-%d"), "t1": t1.isoformat(),
            "dias_tasa": [date(anio, mes, d).isoformat() for d in range(dia0.day + 1, ult_pago.day + 1)],
            "ultima": fotos[-1], "ultima_txt": dm(fotos[-1]), "base": foto_base, "base_txt": dm(foto_base),
            "vlab": vlab, "eventos": ajustes.get("eventos", {}), "t": TEXTOS.get(cfg["tipo"], {})}
    gen = ahora()
    n_pagos, n_deud, total = len(pagos), len(c2d), float(pagos["m"].sum())
    texto = ("<b>Actualizado el %s.</b> %d fotos (del %s al %s) y pagos de la %s: %d pagos de %d deudores, S/ %s, hasta el %s. "
             % (gen.strftime("%d-%m-%Y %H:%M"), len(fotos), dm(fotos[0]), dm(fotos[-1]), fuente, n_pagos, n_deud,
                "{:,.2f}".format(total), ult_pago.strftime("%d-%m")))
    if len(antes):
        texto += ("Desde el %s, primera estrategia con prioridades: %d deudores que pagaron antes (S/ %s) no se muestran. "
                  % (dm(fotos[0]), len(antes), "{:,.2f}".format(monto_antes)))
    texto += "<b>Incluye el DNI de cada cliente: no lo copies fuera de esta PC.</b> No hay nombres, operaciones ni teléfonos."
    if avisos:
        texto += '<ul class="avisos">' + "".join("<li>⚠ " + html.escape(x) + "</li>" for x in avisos) + "</ul>"
    textos = {
        "__CARTERA__": html.escape("%s · campaña %s" % (cfg["nombre"], campana)),
        "__MES__": "%s %d" % (MESES[mes], anio),
        "__BANNER__": '<div class="banner">' + texto + "</div>",
        "__N_CARTERA__": "{:,} clientes".format(meta[fotos[-1]].get("clientes") or 0),
        "__NOTA_TASA__": "Días hasta el %s con una foto del orden actual vigente (desde la base, %s)." % (ult_pago.strftime("%d-%m"), dm(foto_base)),
        "__FUENTES__": (("<li><b>Fuentes:</b> fotos de la noche <code>foto_%s_AAAA-MM-DD.csv</code> de «Prioridades noche» "
                         "(%d noches, del %s al %s; es la prioridad que queda en la BD) y pagos de la %s (campaña %s, sin pagos en "
                         "cuarentena). Hora de cada foto = hora en que se publicó (Lima). Sin punto de alarma: la foto de la noche "
                         "no la trae.%s</li>"
                         % (campana, len(fotos), dm(fotos[0]), dm(fotos[-1]), fuente, campana,
                            (" Noches sin prioridad: %s." % ", ".join(dm(k) for k in sinprio)) if sinprio else "")) if noche else
                        ("<li><b>Fuentes:</b> <code>%s</code> de %d carpetas Estrategia (del %s al %s) y pagos de la %s "
                        "(campaña %s, sin pagos en cuarentena). Hora de cada foto = hora del archivo (Lima).%s</li>"
                        % (cfg["foto"], len(fotos), dm(fotos[0]), dm(fotos[-1]), fuente, campana,
                           (" Estrategias sin prioridad: %s." % ", ".join(dm(k) for k in sinprio)) if sinprio else ""))),
    }
    h = PLANTILLA.read_text(encoding="utf-8")
    rep = dict(textos, __DATA__=js(DATA), __POP__=js(POP), __DNI__=js(DNI), __META__=js(META))
    for k, v in rep.items():
        if h.count(k) != 1:
            raise Aviso("La plantilla no tiene exactamente un " + k)
        h = h.replace(k, v)
    # prioridad antes de pagar (regla Equipo: última foto armada antes de las 08:00 del día del primer pago en la que el deudor tuvo P1–P4), sin DNI
    asof = [(k, datetime.strptime(meta[k]["asof"], "%Y-%m-%d %H:%M")) for k in fotos]
    por = {}
    for c in DATA["deudores"]:
        dia = datetime.strptime(c["pagos"][0][0], "%Y-%m-%d")
        prev = [k for k, t in asof if t < dia + timedelta(hours=INICIO_GESTION)]   # Analista 18-11: publicada antes de las 08:00 del día del pago
        clas = [k for k in prev if c["Q"].get(k) in ("1", "2", "3", "4")]   # Analista 18-11: última clasificación antes del pago
        if clas:
            prev = clas
        q = c["Q"][prev[-1]] if prev else "sin foto previa"
        q = ("P" + q) if q in ("1", "2", "3", "4") else {"AUS": "fuera de la foto", "PAG": "ya figuraba pagado", "NA": "sin prioridad"}.get(q, q)
        x = por.setdefault(q, {"clientes": 0, "monto": 0.0, "con_punto": 0})
        x["clientes"] += 1
        x["monto"] = round(x["monto"] + sum(p[1] for p in c["pagos"]), 2)
        x["con_punto"] += 1 if prev and c["seg"].get(prev[-1]) == 1 else 0
    resumen = {"fotos": len(fotos), "desde": dm(fotos[0]), "hasta": dm(fotos[-1]), "pagos": n_pagos, "deudores": n_deud,
               "monto": total, "fuente": fuente, "fotos_nuevas": nuevas, "avisos": avisos, "base": dm(foto_base),
               "excluidos_antes": {"deudores": int(len(antes)), "monto": round(monto_antes, 2)},
               "prioridad_antes_de_pagar": por, "cambio_de_prioridad_por_foto": POP["churn"]}
    return h, resumen
