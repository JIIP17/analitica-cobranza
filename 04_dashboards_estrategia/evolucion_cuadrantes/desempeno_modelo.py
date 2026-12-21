# -*- coding: utf-8 -*-
"""Pestaña «Desempeño del Modelo»: informe técnico del modelo XGBoost de cada cartera. Equipo, 2-nov-2026, pedido de Analista.

Carteras y fuentes:
  - Cartera_A (57): fotos de la tarde del modelo (app_modelo_cartera_a\\salidas\\oficial\\fotos); comparación con el puntaje
    simple (prioridad_reglas). Julio a setiembre: prueba retrospectiva de Revision (auditoria_externa\\metricas_mensuales.csv).
  - Cartera_C (19) y CARTERA_B Castigo (50): motor de priorización (XGBoost desde junio de 2026). Lista = el
    telefono_manejo_scoring_tel.csv de cada carpeta «Estrategia DD-MM» (p_pago, Cuadrante_Cobranza, RangoCapital).
    Además, el histórico de validación que el motor escribe cada día en reporte_motor_<CARTERA>.txt.
Medición real del mes: universo = clientes de la lista que aún no habían pagado; «pagó» = pago de la campaña desde el
día en que se usó la lista y dentro del mes (pagos de la BD). Solo lee.
Contenido (Analista, 2-nov): dictamen con criterios y umbrales; AUC; matriz de confusión P1–P4; ganancia; pago por decil;
pago por rango de capital; importancia de variables; detalle por mes.
"""
import html
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

import evolucion_datos as ed
import historial_motor as hm

PAT_FOTO = re.compile(r"^foto_(\d+)_(\d{4}-\d{2}-\d{2})_tarde(?:_repeticion_(\d{6}))?\.csv$")
COLS_V = ["deudor_id", "ya_pago_mes", "probabilidad_pago", "puntaje", "prioridad", "prioridad_reglas", "fecha_corte",
          "campana_id", "tipo_puntaje", "modelo_sha", "capital_soles", "tramo_capital"]
COLS_M = ["Doc_Cartera", "idCartera", "p_pago", "Cuadrante_Cobranza", "RangoCapital", "En_Seguimiento"]
MIN_PAGADORES = 5          # listas con menos pagadores después no se evalúan (el AUC no se puede leer)
MIN_ESTABLE = 20           # para la estabilidad del AUC solo cuentan listas con 20 o más pagadores después
MIN_JUICIO = 20            # con menos pagadores después de la lista, sus indicadores se muestran pero no se juzgan
MIN_COBERTURA = 0.80       # una lista que no contiene al 80 % de los pagadores posteriores no es de la base de la campaña
TOPE_TODAS_MB = 300        # fotos más pesadas que esto: se evalúan la inicial, una por semana y la última
MES_CORTO = ["", "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]
RETRO = {"777": (2026, 7), "782": (2026, 8), "788": (2026, 9)}   # campañas de la prueba de Revision (Cartera_A)

# Umbrales del dictamen (se pueden cambiar aquí; quedan escritos en el informe)
UMBRAL = {
    "auc": (0.80, 0.70),            # cumple ≥ 0,80 · aceptable ≥ 0,70
    "lift_d1": (3.0, 2.0),          # decil 1: cumple ≥ 3× · aceptable ≥ 2×
    "lift_p1": (3.0, 2.0),          # % del monto en P1 / % de clientes en P1: cumple ≥ 3× · aceptable ≥ 2×
    "rho": (-0.80, -0.50),          # monotonía de deciles (Spearman): cumple ≤ −0,80 · aceptable ≤ −0,50
    "vs_simple_pp": (0.0, -5.0),    # Cartera_A: modelo − puntaje simple en P1: cumple ≥ 0 · aceptable ≥ −5 pp
    "rango_auc": (0.05, 0.10),      # estabilidad del AUC día a día: cumple ≤ 0,05 · aceptable ≤ 0,10
    "calib": ((0.8, 1.25), (0.6, 1.5)),   # motor: pagadores observados / esperados en su validación
}

NOMBRES_VAR = {   # variables del motor de priorización (Cartera_C y CARTERA_B)
    "TotalCapital": "Capital total", "TotalDeuda": "Deuda total", "Sueldo": "Sueldo", "Edad": "Edad",
    "monto_campania": "Monto de la campaña", "Ratio_Deuda_Sueldo": "Deuda / sueldo", "Dias_Desde_Castigo": "Días desde el castigo",
    "Dias_Desde_Compra": "Días desde la compra", "anio_castigo": "Año de castigo", "tel_n": "N.º de teléfonos",
    "tel_est_max": "Mejor estado de teléfono", "tel_con_contacto": "Teléfonos con contacto", "tel_validos": "Teléfonos válidos",
    "tel_registros_log": "Registros de teléfono (log)", "h_en_cartera": "Historial: en cartera", "h_pago": "Historial: pagos",
    "h_monto_log": "Historial: monto pagado (log)", "h_mejor_codigo": "Historial: mejor código de gestión",
    "h_negociacion": "Historial: negociaciones", "h_contacto": "Historial: contactos", "h_gestiones": "Historial: gestiones",
    "h_alarma": "Historial: alarmas", "h_meses_cartera": "Historial: meses en cartera", "h_meses_pago": "Historial: meses con pago",
}
GRUPOS_VAR = {"producto": "Producto", "ORIGEN": "Origen de la cartera", "PLAZO": "Plazo", "Tipo_InicioGestion": "Tipo de inicio de gestión",
              "plan_regulador": "Plan REGULADOR", "Segmento": "Segmento"}


# ------------------------------------------------------------------ cálculo común
def auc(y, s):
    y = np.asarray(y).astype(int)
    r = pd.Series(np.asarray(s, dtype=float)).rank(method="average").values
    n1 = int(y.sum()); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else None


def pct(a, b):
    return float(a / b * 100) if b else 0.0


def evaluar(act, desde, pagos, clave, dia):
    """Métricas de una lista contra los pagos del mes desde `desde` (inclusive).
    act: una fila por cliente con la clave, prob, prioridad (P1–P4) y, si hay, prioridad_reglas y rango."""
    act = act.copy()
    pos = pagos[pagos["fp"].dt.normalize() >= pd.Timestamp(desde)]
    monto = pos.groupby(clave)["m"].sum()
    act["monto"] = act[clave].map(monto).fillna(0.0)
    act["y"] = (act["monto"] > 0).astype(int)
    tot_n, tot_m = int(act["y"].sum()), float(act["monto"].sum())
    r = {"dia": dia, "desde": str(pd.Timestamp(desde).date()), "clientes": int(len(act)), "pagadores": tot_n, "monto": tot_m,
         "auc": auc(act["y"], act["prob"]), "con_simple": "prioridad_reglas" in act}
    for col, tag in (("prioridad", "m"), ("prioridad_reglas", "s")):
        for nombre, ps in (("p1", ["P1"]), ("p12", ["P1", "P2"]), ("p123", ["P1", "P2", "P3"])):
            sel = act[col].isin(ps) if col in act else pd.Series(False, index=act.index)
            r[f"{tag}_{nombre}_n"] = int(act.loc[sel, "y"].sum())
            r[f"{tag}_{nombre}_m"] = float(act.loc[sel, "monto"].sum())
            r[f"{tag}_{nombre}_c"] = int(sel.sum())
    # pago real por decil de probabilidad (decil 1 = el 10 % con mayor probabilidad)
    rk = act["prob"].rank(ascending=False, method="first")
    act["decil"] = np.ceil(rk / len(act) * 10).clip(1, 10).astype(int)
    tasa = tot_n / len(act) if len(act) else 0
    r["deciles"] = [{"decil": int(k), "clientes": int(len(g)), "pagadores": int(g["y"].sum()),
                     "tasa": float(g["y"].mean() * 100), "lift": float(g["y"].mean() / tasa) if tasa else 0.0,
                     "monto": float(g["monto"].sum())} for k, g in act.groupby("decil")]
    # matriz de confusión: prioridad asignada contra pagó / no pagó
    r["prio"] = {}
    for col, tag in (("prioridad", "m"), ("prioridad_reglas", "s")):
        if col in act:
            r["prio"][tag] = [{"q": q, "clientes": int((act[col] == q).sum()), "pagadores": int(act.loc[act[col] == q, "y"].sum()),
                               "monto": float(act.loc[act[col] == q, "monto"].sum())} for q in ("P1", "P2", "P3", "P4")]
    # pago por rango de capital (RangoCapital / tramo_capital de la base)
    r["rangos"] = []
    if "rango" in act and act["rango"].notna().any():
        for et, g in sorted(act.groupby(act["rango"].fillna("sin rango").astype(str).str.strip()), key=lambda x: x[0]):
            s_m = g["prioridad"].eq("P1")
            s_s = g["prioridad_reglas"].eq("P1") if "prioridad_reglas" in g else None
            r["rangos"].append({
                "rango": re.sub(r"^\d+\.-\s*", "", et), "clientes": int(len(g)), "pagadores": int(g["y"].sum()),
                "tasa": float(g["y"].mean() * 100), "monto": float(g["monto"].sum()), "pct_pagadores": pct(g["y"].sum(), tot_n),
                "pct_monto": pct(g["monto"].sum(), tot_m), "m_p1_c": int(s_m.sum()), "m_p1_n": int(g.loc[s_m, "y"].sum()),
                "m_p1_m": float(g.loc[s_m, "monto"].sum()),
                "s_p1_n": int(g.loc[s_s, "y"].sum()) if s_s is not None else None, "auc": auc(g["y"], g["prob"])})
    return r


def ultima_evaluable(serie):
    """La lista más reciente con pagadores suficientes para juzgarla (a fin de mes las últimas tienen muy pocos)."""
    ok = [s for s in serie if s["pagadores"] >= MIN_JUICIO]
    return ok[-1] if ok else serie[-1]


def spearman_deciles(dec):
    if len(dec) < 3:
        return None
    a = pd.Series([d["decil"] for d in dec], dtype=float)
    b = pd.Series([d["tasa"] for d in dec], dtype=float)
    if b.nunique() < 2:
        return None
    return float(a.rank().corr(b.rank()))


# ------------------------------------------------------------------ Cartera_A (57)
def fotos_tarde(carpeta):
    """{campaña: {fecha: ruta}} con la foto de la tarde que quedó escrita (corte 16:00; si hay repeticiones, la última)."""
    out = {}
    for p in Path(carpeta).glob("foto_*_tarde*.csv"):
        m = PAT_FOTO.match(p.name)
        if not m:
            continue
        camp, dia, rep = m.group(1), m.group(2), m.group(3) or ""
        try:
            corte = pd.read_csv(p, usecols=["fecha_corte"], nrows=1, encoding="utf-8-sig")["fecha_corte"].iloc[0]
        except Exception:
            continue
        if not str(corte).endswith("16:00:00"):
            continue   # p. ej. la corrida de prueba del 22-10 a las 03:00
        prev = out.setdefault(camp, {}).get(dia)
        if prev is None or rep > prev[1]:
            out[camp][dia] = (p, rep)
    return {c: {d: v[0] for d, v in sorted(x.items())} for c, x in out.items()}


PAT_NOCHE = re.compile(r"^foto_(\d+)_(\d{4}-\d{2}-\d{2})\.csv$")


def fotos_lista(carpeta):
    """{campaña: {fecha: ruta}}: la foto de la tarde de cada día y, los días sin tarde (desde el 3-11 solo corre la noche,
    Analista 18-11), la foto de la noche. Las dos rigen desde el día siguiente."""
    out = fotos_tarde(carpeta)
    for p in Path(carpeta).glob("foto_*.csv"):
        m = PAT_NOCHE.match(p.name)
        if m and m.group(2) not in out.get(m.group(1), {}):
            out.setdefault(m.group(1), {})[m.group(2)] = p
    return {c: dict(sorted(x.items())) for c, x in out.items()}


def lista_cartera_a(ruta):
    d = pd.read_csv(ruta, encoding="utf-8-sig", low_memory=False, usecols=lambda c: c in COLS_V)
    if str(d["tipo_puntaje"].iloc[0]) != "modelo":
        return None
    d = d[d["ya_pago_mes"] == 0]
    out = pd.DataFrame({"deudor_id": d["deudor_id"].astype(str).values, "prob": d["probabilidad_pago"].astype(float).values,
                        "prioridad": d["prioridad"].astype(str).values})
    if "prioridad_reglas" in d:
        out["prioridad_reglas"] = d["prioridad_reglas"].astype(str).values
    if "tramo_capital" in d:
        out["rango"] = d["tramo_capital"].values
    return out


def retro_as(ruta):
    p = Path(ruta)
    if not p.exists():
        return []
    d = pd.read_csv(p, encoding="utf-8-sig")
    d = d[(d["protocolo"] == "Revision_cierre_disponible") & (d["enfoque"] == "XGB_cap_0.25")]
    out = []
    for _, r in d.iterrows():
        a, m = RETRO.get(str(r["prueba"]), (None, None))
        if a:
            out.append({"anio": a, "mes": m, "campana": str(r["prueba"]), "auc": float(r["auc_prob"]),
                        "p1_m_pct": float(r["P1"]), "p1_n": int(r["pagadores_P1"]), "fuente": "retro"})
    return sorted(out, key=lambda x: (x["anio"], x["mes"]))


def calcular_cartera_a(campana, conf):
    mv = conf["modelo_cartera_a"]
    carpeta = Path(mv["fotos"])
    if not carpeta.exists():
        raise ed.Aviso(f"No se encuentra la carpeta de fotos del modelo: {carpeta}")
    tardes = fotos_lista(carpeta)
    cuar = conf.get("pagos_cuarentena", [])
    meses, elegido = [], None
    for camp, dias in sorted(tardes.items(), key=lambda x: min(x[1])):
        primero = min(dias)
        anio, mes = int(primero[:4]), int(primero[5:7])
        pag = ed.pagos_bd(camp, anio, mes, cuar)
        pag = pag[pag["deudor_id"] != ""]
        serie = []
        for dia, ruta in dias.items():
            act = lista_cartera_a(ruta)
            if act is None:
                continue
            r = evaluar(act, pd.Timestamp(dia) + timedelta(days=1), pag, "deudor_id", dia)
            if r["pagadores"] >= MIN_PAGADORES:
                serie.append(r)
        if not serie:
            continue
        ini = serie[0]
        meses.append({"anio": anio, "mes": mes, "campana": camp, "auc": ini["auc"], "p1_m_pct": pct(ini["m_p1_m"], ini["monto"]),
                      "s_p1_m_pct": pct(ini["s_p1_m"], ini["monto"]), "p1_n": ini["m_p1_n"], "desde": ini["dia"], "fuente": "vivo"})
        if camp == str(campana):
            elegido = {"campana": camp, "anio": anio, "mes": mes, "inicial": ini, "serie": serie, "ultima": ultima_evaluable(serie),
                       "pagos_hasta": pag["fp"].max().strftime("%d-%m") if not pag.empty else "—"}
    if elegido is None:
        raise ed.Aviso("Todavía no hay listas del modelo con al menos %d pagos posteriores para la campaña %s."
                       % (MIN_PAGADORES, campana))
    imp = Path(mv.get("importancia", ""))
    imp = imp if imp.is_absolute() else ed.CARPETA / imp
    importancia, imp_mes = [], None
    if imp.exists():
        t = pd.read_csv(imp, encoding="utf-8-sig")
        importancia = t.head(10).to_dict("records")
        f = t.index[t.get("nombre_tecnico", pd.Series(dtype=str)) == "mejor_cod_mes_hasta_corte"]
        if len(f):
            imp_mes = dict(t.loc[f[0]].to_dict(), puesto=int(f[0]) + 1)
    return {"tipo": "cartera_a", "cartera": "Cartera_A (57)", "modelo": str(mv.get("nombre", "XGBoost A2v2-XGB-20261022")),
            "lista_txt": "la foto del modelo de cada día: la de la tarde (16:00) si existe y, si no, la de la noche (la que queda en la BD)",
            "desde_txt": "el día siguiente al de la lista", "elegido": elegido, "meses": retro_as(mv.get("retro_as", "")) + meses,
            "importancia": importancia, "importancia_mes": imp_mes, "validacion": [], "avisos": []}


# ------------------------------------------------------------------ Cartera_C (19) y CARTERA_B Castigo (50)
def fecha_uso(carpeta_fecha, asof):
    """Día desde el que la lista se pudo usar: el de la carpeta, o el siguiente si el archivo se terminó después de mediodía."""
    uso = asof.date() + timedelta(days=1) if asof.hour >= 12 else asof.date()
    return max(carpeta_fecha, uso)


def lista_motor(cfg, k, carpeta, anio, cache):
    """Una fila por cliente de la foto del motor (doc, prob, prioridad, rango, seg). Se guarda en cache (primera versión)."""
    src = carpeta / cfg["foto"]
    gz, js = cache / f"lista_{k}.csv.gz", cache / f"lista_{k}.json"
    meta = ed.leer_json(js, None)
    if meta and gz.exists():
        return pd.read_csv(gz, dtype={"doc": str, "prioridad": str, "rango": str}, compression="gzip"), meta
    st = src.stat()
    hdr = pd.read_csv(src, nrows=0, encoding="utf-8-sig").columns.tolist()
    if "p_pago" not in hdr or "Cuadrante_Cobranza" not in hdr or "Doc_Cartera" not in hdr:
        return None, None
    cols = [c for c in COLS_M if c in hdr]
    partes = []
    for ch in pd.read_csv(src, usecols=cols, dtype=str, encoding="utf-8-sig", chunksize=400000):
        if "idCartera" in ch:
            ch = ch[ch["idCartera"].fillna("").str.strip().isin(["", cfg["clave"]])]
        ch["Doc_Cartera"] = ch["Doc_Cartera"].fillna("").str.strip()
        partes.append(ch[ch["Doc_Cartera"] != ""].drop_duplicates("Doc_Cartera"))
    d = pd.concat(partes, ignore_index=True).drop_duplicates("Doc_Cartera")
    out = pd.DataFrame({"doc": d["Doc_Cartera"].values, "prob": pd.to_numeric(d["p_pago"], errors="coerce").fillna(0.0).values,
                        "prioridad": ("P" + d["Cuadrante_Cobranza"].str.extract(r"^\s*(?:Prioridad\s*|P)([1-4])\b", expand=False).fillna("0")).values})
    if "RangoCapital" in d:
        out["rango"] = d["RangoCapital"].fillna("").str.strip().replace("", np.nan).values
    out["seg"] = pd.to_numeric(d["En_Seguimiento"], errors="coerce").fillna(0).astype(int).values if "En_Seguimiento" in d else 0
    asof = ed.lima(st.st_mtime)
    cf = date(anio, int(k[2:]), int(k[:2]))
    meta = {"k": k, "asof": asof.strftime("%Y-%m-%d %H:%M"), "uso": str(fecha_uso(cf, asof)), "clientes": int(len(out)),
            "version": ed.version_de(cfg, {}, k, carpeta, None)}
    cache.mkdir(parents=True, exist_ok=True)
    tmp = cache / f"lista_{k}.tmp.gz"
    out.to_csv(tmp, index=False, compression="gzip")
    tmp.replace(gz)
    ed.guardar_json(js, meta)
    return out, meta


def elegir_listas(carpetas, cfg, base):
    """Todas las listas si las fotos son livianas; si no, la inicial, una por semana y la última."""
    ks = sorted(carpetas, key=ed.orden)
    if base in ks:
        ks = ks[ks.index(base):]
    if not ks:
        return []
    pesado = max((carpetas[k] / cfg["foto"]).stat().st_size for k in ks) > TOPE_TODAS_MB * 1e6
    if not pesado:
        return ks
    dias = lambda k: ed.orden(k)[0] * 31 + ed.orden(k)[1]
    sel, ult = [ks[0]], ks[0]
    for k in ks[1:-1]:
        if dias(k) - dias(ult) >= 7:
            sel.append(k)
            ult = k
    if ks[-1] not in sel:
        sel.append(ks[-1])
    return sel


def importancia_xgb(ruta, n=10):
    """Importancia por ganancia total de los árboles del modelo de pago (XGBoost JSON), con las dummies agrupadas."""
    try:
        m = json.loads(Path(ruta).read_text(encoding="utf-8"))
        nombres = m["learner"]["feature_names"]
        trees = m["learner"]["gradient_booster"]["model"]["trees"]
    except Exception:
        return []
    gan = np.zeros(len(nombres))
    for t in trees:
        izq = np.asarray(t["left_children"])
        nodo = izq != -1
        np.add.at(gan, np.asarray(t["split_indices"])[nodo], np.asarray(t["loss_changes"], dtype=float)[nodo])
    tot = gan.sum() or 1.0
    agr = {}
    for nm, g in zip(nombres, gan):
        grupo = next((v for p, v in GRUPOS_VAR.items() if nm.startswith(p + "_")), None)
        et = grupo or NOMBRES_VAR.get(nm, nm)
        agr[et] = agr.get(et, 0.0) + g / tot
    return [{"variable": k, "importancia": v} for k, v in sorted(agr.items(), key=lambda x: -x[1])[:n]]


def calcular_motor(clave, campana, anio, mes, conf):
    cfg = dict(conf["carteras"][clave], clave=clave)
    raiz = Path(cfg["raiz"])
    diaria = raiz / "ESTRATEGIA_DIARIA" if (raiz / "ESTRATEGIA_DIARIA").exists() else raiz
    validacion = hm.historial(diaria, cfg["motor"]) if cfg.get("motor") and diaria.exists() else []
    carpetas = ed.buscar_carpetas(cfg, anio, mes)
    if not carpetas:
        raise ed.Aviso("No hay estrategias de %s en %s de %d." % (cfg["nombre"], ed.MESES[mes].lower(), anio))
    base = cfg.get("meses", {}).get("%d-%02d" % (anio, mes), {}).get("base")
    pag = ed.pagos_bd(campana, anio, mes, conf.get("pagos_cuarentena", []))
    cache = ed.CACHE / clave / ("%d-%02d" % (anio, mes)) / "desempeno"
    serie, avisos = [], []
    for k in elegir_listas(carpetas, cfg, base):
        try:
            act, meta = lista_motor(cfg, k, carpetas[k], anio, cache)
        except Exception as e:
            avisos.append("No se pudo leer la lista del %s (%s)." % (ed.dm(k), type(e).__name__))
            continue
        if act is None:
            continue
        uso = pd.Timestamp(meta["uso"])
        if uso.month != mes:
            continue
        antes = set(pag.loc[pag["fp"].dt.normalize() < uso, "doc"])
        act = act[~act["doc"].isin(antes)]
        r = evaluar(act, uso, pag, "doc", "%d-%s-%s" % (anio, k[2:], k[:2]))
        r["version"], r["asof"] = meta.get("version"), meta.get("asof")
        # ¿la lista es de la base de la campaña? (p. ej. la del 01-10 de CARTERA_B se armó con la base de setiembre)
        total = pag.loc[pag["fp"].dt.normalize() >= uso, "doc"].nunique()
        r["cobertura"] = r["pagadores"] / total if total else None
        if r["cobertura"] is not None and total >= MIN_PAGADORES and r["cobertura"] < MIN_COBERTURA:
            avisos.append("Lista del %s fuera del informe: tiene %d clientes y solo %d de los %d que pagaron después; no es la base "
                          "de la campaña %s (probablemente la del mes anterior)." % (ed.dm(k), r["clientes"], r["pagadores"], total, campana))
            continue
        if r["pagadores"] >= MIN_PAGADORES:
            serie.append(r)
    if not serie:
        raise ed.Aviso("Todavía no hay listas de %s con al menos %d pagos posteriores en la campaña %s."
                       % (cfg["nombre"], MIN_PAGADORES, campana))
    ult_k = sorted(carpetas, key=ed.orden)[-1]
    imp = importancia_xgb(next(iter(sorted(carpetas[ult_k].glob("modelo_pago_*.json"))), ""))
    ini = serie[0]
    por_mes = {}
    for v in validacion:   # último reporte de cada mes
        if v.get("auc") is not None:
            por_mes[v["mes"]] = v
    meses = [{"anio": int(m[:4]), "mes": int(m[5:7]), "campana": "", "auc": v["auc"], "fuente": "validacion",
              "version": v.get("version"), "metodo": v.get("metodo"), "captura": v.get("captura"), "top": v.get("top"),
              "eventos": v.get("eventos"), "esperados": v.get("esperados"), "auc_regla": v.get("auc_regla"),
              "ic": [v.get("ic_bajo"), v.get("ic_alto")], "mes_validado": v.get("mes_validado")} for m, v in sorted(por_mes.items())]
    return {"tipo": "motor", "cartera": cfg["nombre"], "modelo": "Motor de priorización %s (XGBoost)" % (serie[-1].get("version") or ""),
            "lista_txt": "el telefono_manejo_scoring_tel.csv de cada estrategia diaria (p_pago y Cuadrante_Cobranza)",
            "desde_txt": "el día en que se usó la lista (el de la carpeta, o el siguiente si el motor terminó después de mediodía)",
            "elegido": {"campana": str(campana), "anio": anio, "mes": mes, "inicial": ini, "serie": serie, "ultima": ultima_evaluable(serie),
                        "pagos_hasta": pag["fp"].max().strftime("%d-%m") if not pag.empty else "—"},
            "meses": meses, "importancia": imp, "importancia_mes": None, "validacion": validacion, "avisos": avisos}


def calcular(clave, campana, anio, mes):
    conf = ed.config()
    if clave == "57":
        return calcular_cartera_a(campana, conf)
    if conf["carteras"].get(clave, {}).get("tipo") == "cartera_c":
        return calcular_motor(clave, campana, anio, mes, conf)
    raise ed.Aviso("Esta cartera no tiene un modelo configurado para medir.")
# ------------------------------------------------------------------- dibujo
# Gráficos en SVG hechos aquí (sin librerías): líneas para lo que evoluciona, curva de ganancia para la captura,
# columnas solo para los deciles y barras horizontales para la importancia. Toda marca lleva su número (Analista).
def f1(v, d=1):
    return ("{:,.%df}" % d).format(v).replace(",", " ").replace(".", ",").replace(" ", ".") if v is not None else "—"


def dec(mx):
    """Decimales para porcentajes pequeños (Cartera_C paga 0,02 %)."""
    return 3 if mx < 0.1 else 2 if mx < 1 else 1


def esc(t):
    return html.escape(str(t))


def _ejes_y(W, H, ml, mr, mt, mb, lo, hi, pasos, fmt):
    out = []
    for k in range(pasos + 1):
        v = lo + (hi - lo) * k / pasos
        y = mt + (1 - (v - lo) / (hi - lo)) * (H - mt - mb)
        out.append(f'<line x1="{ml}" x2="{W - mr}" y1="{y:.1f}" y2="{y:.1f}" class="gr"/>'
                   f'<text x="{ml - 8}" y="{y + 4:.1f}" class="ay">{esc(fmt(v))}</text>')
    return "".join(out)


def linea(etiquetas, series, lo=0.5, hi=1.0, fmt=lambda v: f1(v, 2), ref=None, W=560, H=250, area=True, huecos=None):
    """Líneas con puntos y su valor. series: [(nombre, clase, valores, hueco)] (hueco = punto vacío, p. ej. prueba de Revision)."""
    ml, mr, mt, mb = 44, 18, 26, 34
    n = len(etiquetas)
    X = lambda i: ml + (W - ml - mr) * (i + 0.5) / max(n, 1)
    Y = lambda v: mt + (1 - (min(max(v, lo), hi) - lo) / (hi - lo)) * (H - mt - mb)
    s = [f'<svg viewBox="0 0 {W} {H}" class="ch" role="img">', _ejes_y(W, H, ml, mr, mt, mb, lo, hi, 5, fmt)]
    if ref is not None:
        v, txt = ref
        s.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="ref"/>'
                 f'<text x="{W - mr}" y="{Y(v) - 6:.1f}" class="reft">{esc(txt)}</text>')
    for j, (nombre, clase, vals, vacios) in enumerate(series):
        pts = [(X(i), Y(v)) for i, v in enumerate(vals) if v is not None]
        if not pts:
            continue
        if area and j == 0 and len(pts) > 1:
            base = Y(lo)
            d = f"M{pts[0][0]:.1f},{base:.1f} " + " ".join(f"L{x:.1f},{y:.1f}" for x, y in pts) + f" L{pts[-1][0]:.1f},{base:.1f} Z"
            s.append(f'<path d="{d}" class="ar {clase}"/>')
        if len(pts) > 1:
            s.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" class="ln {clase}"/>')
        otra = series[1 - j][2] if len(series) == 2 else None
        for i, v in enumerate(vals):
            if v is None:
                continue
            hueco = vacios and vacios[i]
            arriba = True if otra is None or otra[i] is None else (v >= otra[i]) if j == 0 else (v > otra[i])
            dy = -11 if arriba else 19
            s.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="5" class="pt {clase}{" hueco" if hueco else ""}"/>'
                     f'<text x="{X(i):.1f}" y="{Y(v) + dy:.1f}" class="vl {clase}">{esc(fmt(v))}</text>')
    for i, e in enumerate(etiquetas):
        s.append(f'<text x="{X(i):.1f}" y="{H - 10}" class="ax">{esc(e)}</text>')
    s.append("</svg>")
    return "".join(s)


def ganancia(puntos_m, puntos_s=None, W=560, H=300):
    """Curva de ganancia: x = % de clientes seleccionados (de mayor a menor puntaje), y = % capturado. Diagonal = azar."""
    ml, mr, mt, mb = 46, 18, 44, 40
    X = lambda v: ml + (W - ml - mr) * v / 100
    Y = lambda v: mt + (1 - v / 100) * (H - mt - mb)
    s = [f'<svg viewBox="0 0 {W} {H}" class="ch" role="img">', _ejes_y(W, H, ml, mr, mt, mb, 0, 100, 4, lambda v: f1(v, 0) + "%")]
    for v in (0, 25, 50, 75, 100):
        s.append(f'<text x="{X(v):.1f}" y="{H - 22}" class="ax">{f1(v, 0)}%</text>')
    s.append(f'<text x="{(ml + W - mr) / 2:.1f}" y="{H - 5}" class="ax ttl">% de clientes, de mayor a menor puntaje</text>')
    s.append(f'<line x1="{X(0)}" y1="{Y(0)}" x2="{X(100)}" y2="{Y(100)}" class="ref"/>'
             f'<text x="{X(97):.1f}" y="{Y(78):.1f}" class="reft">al azar</text>')
    series = ((("Puntaje simple", "s", puntos_s),) if puntos_s else ()) + (("Modelo", "m", puntos_m),)
    for nombre, clase, pts in series:
        todos = [(0, 0)] + [(x, y) for x, y, _ in pts] + [(100, 100)]
        s.append(f'<polyline points="{" ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in todos)}" class="ln {clase}"/>')
        otra = {e: yy for _, yy, e in ((puntos_s if clase == "m" else puntos_m) or [])}
        for x, y, et in pts:
            arriba = True if et not in otra else (y >= otra[et] if clase == "m" else y > otra[et])
            # arriba-izquierda / abajo-derecha: la curva entra por abajo-izq. y sale por arriba-der.
            tx, dy, anc = (X(x) - 8, -9, "end") if arriba else (X(x) + 9, 17, "start")
            if anc == "end" and tx - 34 < ml:   # pegado al eje: a la derecha, encima
                tx, dy, anc = X(x) + 9, -9, "start"
            s.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="5" class="pt {clase}"/>'
                     f'<text x="{tx:.1f}" y="{Y(y) + dy:.1f}" class="vl {clase}" style="text-anchor:{anc}">{f1(y, 0)}%</text>')
    for x, _, et in puntos_m:
        s.append(f'<line x1="{X(x):.1f}" x2="{X(x):.1f}" y1="{mt - 18}" y2="{H - mb}" class="gr v"/>'
                 f'<text x="{X(x):.1f}" y="{mt - 24}" class="tag" text-anchor="middle">{esc(et)}</text>')
    s.append("</svg>")
    return "".join(s)


def linea_larga(puntos, W=1100, H=280, eventos=()):
    """Serie diaria larga (histórico de validación del motor): AUC con su IC95 cuando existe, AUC de la regla, marcas
    de cambio de versión y el valor del último día de cada mes. puntos: [(fecha 'AAAA-MM-DD', auc, ic_lo, ic_hi, regla)]."""
    ml, mr, mt, mb = 44, 18, 30, 34
    if not puntos:
        return ""
    d0 = pd.Timestamp(puntos[0][0]); d1 = pd.Timestamp(puntos[-1][0])
    span = max((d1 - d0).days, 1)
    X = lambda f: ml + (W - ml - mr) * ((pd.Timestamp(f) - d0).days / span)
    lo, hi = 0.4, 1.0
    Y = lambda v: mt + (1 - (min(max(v, lo), hi) - lo) / (hi - lo)) * (H - mt - mb)
    s = [f'<svg viewBox="0 0 {W} {H}" class="ch" role="img">', _ejes_y(W, H, ml, mr, mt, mb, lo, hi, 6, lambda v: f1(v, 1))]
    s.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(0.5):.1f}" y2="{Y(0.5):.1f}" class="ref"/>'
             f'<text x="{W - mr}" y="{Y(0.5) - 6:.1f}" class="reft">0,5 = azar</text>')
    ic = [(f, a, b) for f, _, a, b, _ in puntos if a is not None and b is not None]
    if len(ic) > 1:
        d = "M" + " L".join(f"{X(f):.1f},{Y(b):.1f}" for f, a, b in ic) + " L" + " L".join(f"{X(f):.1f},{Y(a):.1f}" for f, a, b in reversed(ic)) + " Z"
        s.append(f'<path d="{d}" class="banda"/>')
    reg = [(f, r) for f, _, _, _, r in puntos if r is not None]
    if len(reg) > 1:
        s.append(f'<polyline points="{" ".join(f"{X(f):.1f},{Y(r):.1f}" for f, r in reg)}" class="ln s"/>')
    val = [(f, a) for f, a, _, _, _ in puntos if a is not None]
    s.append(f'<polyline points="{" ".join(f"{X(f):.1f},{Y(a):.1f}" for f, a in val)}" class="ln m fino"/>')
    for f, a in val:
        s.append(f'<circle cx="{X(f):.1f}" cy="{Y(a):.1f}" r="2.6" class="pt m chico"/>')
    ult = {}
    for f, a in val:
        ult[f[:7]] = (f, a)
    px = -1e9
    for f, a in ult.values():
        cerca = X(f) - px < 44
        s.append(f'<circle cx="{X(f):.1f}" cy="{Y(a):.1f}" r="5" class="pt m"/>'
                 f'<text x="{max(X(f), ml + 16):.1f}" y="{Y(a) + (19 if cerca else -10):.1f}" class="vl m">{f1(a, 2)}</text>')
        px = X(f)
    for f, et in eventos:
        s.append(f'<line x1="{X(f):.1f}" x2="{X(f):.1f}" y1="{mt - 6}" y2="{H - mb}" class="gr v ev"/>'
                 f'<text x="{X(f) + 4:.1f}" y="{mt - 10}" class="tag ev">{esc(et)}</text>')
    m = pd.Timestamp(d0.year, d0.month, 1)
    while m <= d1:
        if m >= d0:
            s.append(f'<line x1="{X(m):.1f}" x2="{X(m):.1f}" y1="{H - mb}" y2="{H - mb + 5}" class="gr"/>')
        mid = max(m, d0) + (min(m + pd.offsets.MonthEnd(0), d1) - max(m, d0)) / 2
        s.append(f'<text x="{X(mid):.1f}" y="{H - 10}" class="ax">{MES_CORTO[m.month]} {str(m.year)[2:]}</text>')
        m = m + pd.offsets.MonthBegin(1)
    s.append("</svg>")
    return "".join(s)


def deciles_svg(dec, W=1100, H=280):
    ml, mr, mt, mb = 50, 20, 30, 58
    n = len(dec)
    mx = max([d["tasa"] for d in dec] + [1e-6]) * 1.18
    prom = sum(d["pagadores"] for d in dec) / max(sum(d["clientes"] for d in dec), 1) * 100
    bw = (W - ml - mr) / n
    Y = lambda v: mt + (1 - v / mx) * (H - mt - mb)
    nd = globals()["dec"](mx)
    s = [f'<svg viewBox="0 0 {W} {H}" class="ch" role="img">', _ejes_y(W, H, ml, mr, mt, mb, 0, mx, 4, lambda v: f1(v, nd) + "%")]
    for i, d in enumerate(dec):
        x = ml + bw * i + bw * 0.18
        w = bw * 0.64
        y = Y(d["tasa"])
        nivel = min(5, int(d["lift"] // 0.5)) if d["lift"] < 2.5 else 5
        s.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{max(Y(0) - y, 1.5):.1f}" rx="6" class="dc d{nivel}"/>'
                 f'<text x="{x + w / 2:.1f}" y="{y - 8:.1f}" class="vl m">{f1(d["tasa"], nd)}%</text>'
                 f'<text x="{x + w / 2:.1f}" y="{H - mb + 18}" class="ax">Decil {d["decil"]}</text>'
                 f'<rect x="{x + w / 2 - 24:.1f}" y="{H - mb + 27}" width="48" height="19" rx="9.5" class="chip {"up" if d["lift"] >= 1 else "dn"}"/>'
                 f'<text x="{x + w / 2:.1f}" y="{H - mb + 40.5}" class="chipt">×{f1(d["lift"], 1)}</text>')
    s.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(prom):.1f}" y2="{Y(prom):.1f}" class="ref"/>'
             f'<text x="{W - mr}" y="{Y(prom) - 6:.1f}" class="reft">tasa de la lista: {f1(prom, nd)}%</text>')
    s.append("</svg>")
    return "".join(s)


def importancia_svg(items, extra=None, W=1100):
    fila = 30
    filas = items + ([extra] if extra else [])
    H = 16 + fila * len(filas) + (14 if extra else 0)
    lab_w, val_w = 330, 64
    mx = max([v for _, v, _ in filas] + [1e-9])
    s = [f'<svg viewBox="0 0 {W} {H}" class="ch" role="img">']
    y = 8
    for i, (lab, v, marca) in enumerate(filas):
        if extra and i == len(filas) - 1:
            s.append(f'<line x1="{lab_w - 10}" x2="{W - 10}" y1="{y + 4}" y2="{y + 4}" class="gr"/>')
            y += 14
        w = (W - lab_w - val_w - 10) * v / mx
        s.append(f'<text x="{lab_w - 12}" y="{y + 15}" class="il{" warn" if marca else ""}">{esc(lab)}</text>'
                 f'<rect x="{lab_w}" y="{y + 4}" width="{W - lab_w - val_w - 10}" height="14" rx="7" class="trk"/>'
                 f'<rect x="{lab_w}" y="{y + 4}" width="{max(w, 4):.1f}" height="14" rx="7" class="ib{" warn" if marca else ""}"/>'
                 f'<text x="{lab_w + max(w, 4) + 8:.1f}" y="{y + 15}" class="iv{" warn" if marca else ""}">{f1(v * 100, 1)}%</text>')
        y += fila
    s.append("</svg>")
    return "".join(s)




def rangos_svg(rg, W=1100, H=250):
    """Columnas: tasa de pago por rango de capital; debajo, cuántos de sus clientes están en P1."""
    ml, mr, mt, mb = 50, 20, 30, 58
    n = len(rg)
    mx = max([r["tasa"] for r in rg] + [1e-6]) * 1.2
    tot_c = sum(r["clientes"] for r in rg) or 1
    prom = sum(r["pagadores"] for r in rg) / tot_c * 100
    bw = (W - ml - mr) / max(n, 1)
    Y = lambda v: mt + (1 - v / mx) * (H - mt - mb)
    nd = dec(mx)
    s = [f'<svg viewBox="0 0 {W} {H}" class="ch" role="img">', _ejes_y(W, H, ml, mr, mt, mb, 0, mx, 4, lambda v: f1(v, nd) + "%")]
    for i, r in enumerate(rg):
        x = ml + bw * i + bw * 0.22
        w = bw * 0.56
        y = Y(r["tasa"])
        p1 = r["m_p1_c"] / r["clientes"] * 100 if r["clientes"] else 0
        s.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{max(Y(0) - y, 1.5):.1f}" rx="6" class="dc d3"/>'
                 f'<text x="{x + w / 2:.1f}" y="{y - 8:.1f}" class="vl m">{f1(r["tasa"], nd)}%</text>'
                 f'<text x="{x + w / 2:.1f}" y="{H - mb + 18}" class="ax">{esc(r["rango"])}</text>'
                 f'<text x="{x + w / 2:.1f}" y="{H - mb + 36}" class="ax ttl">{f1(r["clientes"], 0)} clientes · {f1(p1, 0)}% en P1</text>')
    s.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(prom):.1f}" y2="{Y(prom):.1f}" class="ref"/>')
    s.append("</svg>")
    return "".join(s)


ESTILO = """
:root{color-scheme:light;
 --page:#f4f6fa;--surface:#ffffff;--ink:#14213d;--ink2:#4a5672;--muted:#8a94a9;--grid:#e6eaf1;--ring:#e2e7ef;
 --m:#2563eb;--m-soft:rgba(37,99,235,.12);--s:#94a3b8;--warn:#ea6a2a;--ok:#15803d;--bad:#b42318;--mid:#b45309;
 --ok-soft:#dcfce7;--bad-soft:#fee2e2;--mid-soft:#fef3c7;
 --d0:#dbe7fd;--d1:#bcd3fb;--d2:#8fb4f6;--d3:#5b8ff0;--d4:#3170e6;--d5:#1d4ed8;--shadow:0 1px 2px rgba(20,33,61,.06),0 4px 14px rgba(20,33,61,.06)}
:root[data-theme="dark"]{color-scheme:dark;
 --page:#0e1320;--surface:#161d2e;--ink:#e8edf7;--ink2:#a9b4cc;--muted:#6f7a93;--grid:#253049;--ring:#253049;
 --m:#5b8ff0;--m-soft:rgba(91,143,240,.18);--s:#7c879e;--warn:#f08a4b;--ok:#4ade80;--bad:#f87171;--mid:#fbbf24;
 --ok-soft:rgba(74,222,128,.15);--bad-soft:rgba(248,113,113,.15);--mid-soft:rgba(251,191,36,.15);
 --d0:#1b2a4a;--d1:#20386a;--d2:#284b8f;--d3:#3463bd;--d4:#4a7fe0;--d5:#6f9cf2;--shadow:0 1px 2px rgba(0,0,0,.3)}
*{box-sizing:border-box}
html,body{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:18px 18px 28px}
.cab{background:var(--surface);border:1px solid var(--ring);border-radius:14px;padding:16px 18px;box-shadow:var(--shadow);margin:0 0 14px}
.cab .k{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600}
.cab h1{font-size:19px;margin:2px 0 10px;letter-spacing:-.01em}
.ficha{display:grid;grid-template-columns:200px 1fr;gap:4px 14px;font-size:12.5px;margin:0}
.ficha dt{color:var(--ink2)} .ficha dd{margin:0}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:0 0 6px}
.kpi{background:var(--surface);border:1px solid var(--ring);border-radius:14px;padding:14px 16px;box-shadow:var(--shadow)}
.kpi .l{font-size:12px;color:var(--ink2);text-transform:uppercase;letter-spacing:.04em}
.kpi .v{font-size:30px;font-weight:700;margin:4px 0 2px;letter-spacing:-.01em}
.kpi .n{font-size:12px;color:var(--ink2)}
.chipk{display:inline-block;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:600;margin-top:6px}
.chipk.up,.est.cumple{background:var(--ok-soft);color:var(--ok)} .chipk.dn,.est.no{background:var(--bad-soft);color:var(--bad)}
.est{display:inline-block;border-radius:999px;padding:2px 10px;font-size:12px;font-weight:700;white-space:nowrap}
.est.acept{background:var(--mid-soft);color:var(--mid)} .est.nd,.est.chica{background:var(--grid);color:var(--ink2)}
.dict{display:flex;align-items:center;gap:14px;padding:12px 16px;border-radius:12px;margin:0 0 12px;font-size:13.5px}
.dict b{font-size:15px} .dict.cumple{background:var(--ok-soft)} .dict.acept{background:var(--mid-soft)} .dict.no{background:var(--bad-soft)}
.dict.cumple b{color:var(--ok)} .dict.acept b{color:var(--mid)} .dict.no b{color:var(--bad)}
section{margin:26px 0 0}
h2{font-size:16.5px;margin:0 0 4px;display:flex;align-items:center;gap:10px}
h2 .num{display:inline-grid;place-items:center;width:26px;height:26px;border-radius:8px;background:var(--m);color:#fff;font-size:13px;flex:none}
.desc{color:var(--ink2);font-size:13px;margin:0 0 12px;max-width:1000px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:14px;padding:14px 16px 10px;box-shadow:var(--shadow)}
.card h3{font-size:13.5px;margin:0 0 6px;color:var(--ink)}
.ley{display:flex;gap:16px;font-size:12px;color:var(--ink2);margin:2px 0 6px;flex-wrap:wrap}
.ley i{display:inline-block;width:18px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
svg.ch{width:100%;height:auto;display:block}
svg .gr{stroke:var(--grid);stroke-width:1} svg .gr.v{stroke-dasharray:3 4} svg .gr.ev{stroke:var(--warn);stroke-dasharray:4 4}
svg .ay{font-size:11px;fill:var(--muted);text-anchor:end} svg .ax{font-size:11.5px;fill:var(--ink2);text-anchor:middle}
svg .ax.ttl{fill:var(--muted);font-size:11px} svg .tag{font-size:11px;fill:var(--muted)} svg .tag.ev{fill:var(--warn);font-weight:600}
svg .ref{stroke:var(--muted);stroke-dasharray:5 5;stroke-width:1.2} svg .reft{font-size:11px;fill:var(--muted);text-anchor:end}
svg .ln{fill:none;stroke-width:3;stroke-linejoin:round;stroke-linecap:round} svg .ln.m{stroke:var(--m)} svg .ln.s{stroke:var(--s);stroke-dasharray:7 5}
svg .ln.fino{stroke-width:1.8} svg .banda{fill:var(--m-soft)}
svg .ar.m{fill:var(--m-soft)} svg .pt{stroke:var(--surface);stroke-width:2.5} svg .pt.m{fill:var(--m)} svg .pt.s{fill:var(--s)}
svg .pt.chico{stroke-width:1} svg .pt.hueco{fill:var(--surface);stroke:var(--m);stroke-width:2.5}
svg .vl{font-size:12px;font-weight:700;text-anchor:middle} svg .vl.m{fill:var(--ink)} svg .vl.s{fill:var(--muted)}
svg .dc.d0{fill:var(--d0)} svg .dc.d1{fill:var(--d1)} svg .dc.d2{fill:var(--d2)} svg .dc.d3{fill:var(--d3)} svg .dc.d4{fill:var(--d4)} svg .dc.d5{fill:var(--d5)}
svg .chip.up{fill:var(--ok-soft)} svg .chip.dn{fill:var(--bad-soft)} svg .chipt{font-size:11.5px;font-weight:700;text-anchor:middle;fill:var(--ink)}
svg .il{font-size:12.5px;fill:var(--ink);text-anchor:end} svg .iv{font-size:12px;font-weight:700;fill:var(--ink)}
svg .trk{fill:var(--grid);opacity:.55} svg .ib{fill:var(--m)} svg .warn{fill:var(--warn)}
table{width:100%;border-collapse:separate;border-spacing:0;font-size:13px}
th{font-size:11.5px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);font-weight:600;text-align:right;padding:8px 10px;border-bottom:1px solid var(--ring)}
td{padding:8px 10px;text-align:right;border-bottom:1px solid var(--ring)} th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:0} td .pill{border-radius:999px;padding:2px 9px;font-size:11.5px;background:var(--grid);color:var(--ink2)}
td .pill.vivo{background:var(--m-soft);color:var(--m)}
td.izq,th.izq{text-align:left} td.cen,th.cen{text-align:center}
td small,th small{color:var(--muted);font-size:11px;text-transform:none;letter-spacing:0;font-weight:500}
td:not(.izq){white-space:nowrap}
.mz td.c{text-align:center;font-weight:700;font-size:14px;border-radius:8px;border:3px solid var(--surface)}
.mz td.c small{display:block;font-weight:500;font-size:11px;color:inherit;opacity:.8}
.nota{font-size:12px;color:var(--ink2);margin:10px 2px 4px}
@media (max-width:900px){.grid{grid-template-columns:1fr}.kpis{grid-template-columns:1fr 1fr}.ficha{grid-template-columns:1fr}}
@media print{html,body{background:#fff}.card,.kpi,.cab{box-shadow:none;break-inside:avoid}section{break-inside:avoid}}
"""


def chip_delta(a, b, unidad="pp"):
    d = a - b
    return (f'<span class="chipk {"up" if d >= 0 else "dn"}">{"+" if d >= 0 else "−"}{f1(abs(d), 0 if unidad != "pp" else 1)} '
            f'{unidad} vs. puntaje simple</span>')


ESTADOS = {"cumple": "Cumple", "acept": "Aceptable", "no": "No cumple", "nd": "Sin dato", "chica": "Muestra chica"}


def estado(v, cumple, acept, menor_mejor=False):
    if v is None:
        return "nd"
    if menor_mejor:
        return "cumple" if v <= cumple else "acept" if v <= acept else "no"
    return "cumple" if v >= cumple else "acept" if v >= acept else "no"


def lift_p1(L):
    return (pct(L["m_p1_m"], L["monto"]) / pct(L["m_p1_c"], L["clientes"])) if L["m_p1_c"] and L["monto"] else None


def criterios(R):
    """Filas del dictamen: (criterio, indicador, umbral, [(valor, estado) inicial, última] o (valor, estado) del mes)."""
    E = R["elegido"]
    ini, ult = E["inicial"], E["ultima"]
    U = UMBRAL
    filas = []
    def par(fn, fmt, umb, menor=False):
        out = []
        for L in (ini, ult):
            v = fn(L)
            if L["pagadores"] < MIN_JUICIO:   # se muestra, pero no se juzga
                out.append(((fmt(v) if v is not None else "—") + f" · {L['pagadores']} pag.", "chica"))
            else:
                out.append((fmt(v) if v is not None else "—", estado(v, umb[0], umb[1], menor)))
        return out
    filas.append(("Discriminación", "AUC de la lista contra el pago posterior", f"≥ {f1(U['auc'][0], 2)} · ≥ {f1(U['auc'][1], 2)}",
                  par(lambda L: L["auc"], lambda v: f1(v, 3), U["auc"])))
    filas.append(("Concentración del monto en P1", "% del monto en P1 ÷ % de clientes en P1",
                  f"≥ {f1(U['lift_p1'][0], 1)}× · ≥ {f1(U['lift_p1'][1], 1)}×", par(lift_p1, lambda v: f1(v, 1) + "×", U["lift_p1"])))
    filas.append(("Separación del decil superior", "Lift del decil 1 (tasa del decil ÷ tasa de la lista)",
                  f"≥ {f1(U['lift_d1'][0], 1)}× · ≥ {f1(U['lift_d1'][1], 1)}×",
                  par(lambda L: L["deciles"][0]["lift"] if L["deciles"] else None, lambda v: f1(v, 1) + "×", U["lift_d1"])))
    filas.append(("Orden de los deciles", "Correlación de Spearman entre decil y tasa de pago",
                  f"≤ {f1(U['rho'][0], 2)} · ≤ {f1(U['rho'][1], 2)}",
                  par(lambda L: spearman_deciles(L["deciles"]), lambda v: f1(v, 2), U["rho"], True)))
    if ini.get("con_simple"):
        filas.append(("Ventaja sobre el puntaje simple (monto)", "% del monto en P1: modelo − puntaje simple",
                      f"≥ {f1(U['vs_simple_pp'][0], 0)} pp · ≥ {f1(U['vs_simple_pp'][1], 0)} pp",
                      par(lambda L: pct(L["m_p1_m"], L["monto"]) - pct(L["s_p1_m"], L["monto"]), lambda v: ("+" if v >= 0 else "") + f1(v, 1) + " pp",
                          U["vs_simple_pp"])))
        filas.append(("Ventaja sobre el puntaje simple (pagadores)", "% de pagadores en P1: modelo − puntaje simple",
                      f"≥ {f1(U['vs_simple_pp'][0], 0)} pp · ≥ {f1(U['vs_simple_pp'][1], 0)} pp",
                      par(lambda L: pct(L["m_p1_n"], L["pagadores"]) - pct(L["s_p1_n"], L["pagadores"]),
                          lambda v: ("+" if v >= 0 else "") + f1(v, 1) + " pp", U["vs_simple_pp"])))
    aucs = [x["auc"] for x in E["serie"] if x["auc"] is not None and x["pagadores"] >= MIN_ESTABLE]
    if len(aucs) >= 3:
        rg = max(aucs) - min(aucs)
        filas.append(("Estabilidad en el mes", f"Rango del AUC en las {len(aucs)} listas con {MIN_ESTABLE} o más pagadores (máx − mín)",
                      f"≤ {f1(U['rango_auc'][0], 2)} · ≤ {f1(U['rango_auc'][1], 2)}",
                      (f"{f1(rg, 3)} ({f1(min(aucs), 2)} a {f1(max(aucs), 2)})", estado(rg, U["rango_auc"][0], U["rango_auc"][1], True))))
    val = [v for v in R.get("validacion", []) if v.get("auc") is not None and v.get("eventos") is not None]
    if val:
        v = val[-1]
        ok = v["auc"] >= U["auc"][0] and (v.get("auc_regla") is None or v["auc"] > v["auc_regla"])
        est = "cumple" if ok else ("acept" if v["auc"] >= U["auc"][1] else "no")
        filas.append(("Validación del motor fuera de tiempo", f"AUC del mes cerrado {v.get('mes_validado') or ''} (reporte del motor) frente a la regla",
                      f"≥ {f1(U['auc'][0], 2)} y mayor que la regla",
                      (f"{f1(v['auc'], 3)} (IC95 {f1(v.get('ic_bajo'), 2)}–{f1(v.get('ic_alto'), 2)}) · regla {f1(v.get('auc_regla'), 3)}", est)))
        if v.get("esperados"):
            c = v["eventos"] / v["esperados"]
            (a1, b1), (a2, b2) = U["calib"]
            est = "cumple" if a1 <= c <= b1 else "acept" if a2 <= c <= b2 else "no"
            filas.append(("Calibración", "Pagadores observados ÷ esperados (suma de p_pago) en la validación",
                          f"{f1(a1, 2)}–{f1(b1, 2)} · {f1(a2, 2)}–{f1(b2, 2)}",
                          (f"{f1(c, 2)} ({f1(v['eventos'], 0)} de {f1(v['esperados'], 1)})", est)))
    return filas


def html_criterios(R):
    E = R["elegido"]
    dm_ = lambda d: d[8:10] + "-" + d[5:7]
    filas = criterios(R)
    todos = [e for *_, c in filas for e in ([x[1] for x in c] if isinstance(c, list) else [c[1]]) if e != "nd"]
    n_ch = todos.count("chica")
    todos = [e for e in todos if e != "chica"]
    n_no, n_ac = todos.count("no"), todos.count("acept")
    g = "no" if n_no else "acept" if n_ac else "cumple"
    txt = {"cumple": "Desempeño satisfactorio", "acept": "Desempeño aceptable con observaciones", "no": "Desempeño que requiere revisión"}[g]
    det = f"{len(todos) - n_no - n_ac} indicadores cumplen, {n_ac} aceptables y {n_no} no cumplen."
    if n_ch:
        det += f" {n_ch} sin juzgar: la lista tiene menos de {MIN_JUICIO} pagadores posteriores."
    o = [f'<div class="dict {g}"><span class="est {g}">{ESTADOS[g]}</span><div><b>{txt}.</b> {det}</div></div>']
    o.append('<div class="card"><table><tr><th class="izq">Criterio</th><th class="izq">Indicador</th><th class="izq">Umbral (cumple · aceptable)</th>'
             f'<th class="cen">Lista inicial · {dm_(E["inicial"]["dia"])}</th><th class="cen">Última lista evaluable · {dm_(E["ultima"]["dia"])}</th></tr>')
    for nombre, ind, umb, c in filas:
        if isinstance(c, list):
            celdas = "".join(f'<td class="cen"><span class="est {e}">{esc(v)}</span></td>' for v, e in c)
        else:
            celdas = f'<td class="cen" colspan="2"><span class="est {c[1]}">{esc(c[0])}</span></td>'
        o.append(f'<tr><td class="izq"><b>{esc(nombre)}</b></td><td class="izq">{esc(ind)}</td><td class="izq">{esc(umb)}</td>{celdas}</tr>')
    o.append(f'</table><p class="nota">Verde: cumple · ámbar: aceptable · rojo: no cumple · gris: muestra chica (menos de {MIN_JUICIO} '
             'pagadores posteriores; con tan pocos eventos el indicador cambia mucho con un solo pago y no entra al dictamen). '
             'Última lista evaluable: la más reciente con ' + str(MIN_JUICIO) + ' o más pagadores posteriores. Umbrales: UMBRAL en '
             'desempeno_modelo.py, iguales para todas las carteras.</p></div>')
    return "".join(o)


def html_matriz(prio, titulo):
    tot_c = sum(r["clientes"] for r in prio) or 1
    tot_n = sum(r["pagadores"] for r in prio) or 1
    tot_m = sum(r["monto"] for r in prio) or 1
    base = tot_n / tot_c * 100
    nd = dec(base) + 1
    o = [f'<div class="card"><h3>{esc(titulo)}</h3><table class="mz"><tr><th class="izq">Prioridad</th><th class="cen">Pagó<br><small>% de los que pagaron</small></th>'
         '<th class="cen">No pagó<br><small>% de los que no</small></th><th>Tasa de pago</th><th>Lift</th><th>% del monto</th></tr>']
    for r in prio:
        np_ = r["clientes"] - r["pagadores"]
        tasa = r["pagadores"] / r["clientes"] * 100 if r["clientes"] else 0
        a = min(r["pagadores"] / tot_n, 1)
        b = min(np_ / (tot_c - tot_n or 1), 1)
        o.append(f'<tr><td class="izq"><b>{r["q"]}</b> <small>{f1(r["clientes"], 0)} clientes</small></td>'
                 f'<td class="c" style="background:rgba(22,163,74,{0.10 + 0.55 * a:.2f})">{f1(r["pagadores"], 0)}<small>{f1(pct(r["pagadores"], tot_n), 1)}%</small></td>'
                 f'<td class="c" style="background:rgba(148,163,184,{0.08 + 0.40 * b:.2f})">{f1(np_, 0)}<small>{f1(pct(np_, tot_c - tot_n), 1)}%</small></td>'
                 f'<td>{f1(tasa, nd)}%</td><td>{f1(tasa / base if base else 0, 1)}×</td>'
                 f'<td>{f1(pct(r["monto"], tot_m), 1)}%</td></tr>')
    o.append(f'<tr><td class="izq"><b>Total</b></td><td class="cen"><b>{f1(tot_n, 0)}</b></td><td class="cen"><b>{f1(tot_c - tot_n, 0)}</b></td>'
             f'<td>{f1(base, nd)}%</td><td>1,0×</td><td>100%</td></tr></table></div>')
    return "".join(o)


def metricas_corte(prio, qs):
    tot_c = sum(r["clientes"] for r in prio)
    tot_n = sum(r["pagadores"] for r in prio)
    sel = [r for r in prio if r["q"] in qs]
    vp = sum(r["pagadores"] for r in sel)
    fp = sum(r["clientes"] for r in sel) - vp
    fn, vn = tot_n - vp, (tot_c - tot_n) - fp
    prec = vp / (vp + fp) if vp + fp else None
    sens = vp / tot_n if tot_n else None
    esp = vn / (vn + fp) if vn + fp else None
    f1s = 2 * prec * sens / (prec + sens) if prec and sens else None
    lift = (prec / (tot_n / tot_c)) if prec is not None and tot_n else None
    return {"vp": vp, "fp": fp, "fn": fn, "vn": vn, "prec": prec, "sens": sens, "esp": esp, "f1": f1s, "lift": lift}


def html_metricas_clasif(L):
    cols = []
    for qs, et in ((("P1",), "P1"), (("P1", "P2"), "P1+P2")):
        cols.append((f"Modelo · {et}", metricas_corte(L["prio"]["m"], qs)))
        if "s" in L["prio"]:
            cols.append((f"Puntaje simple · {et}", metricas_corte(L["prio"]["s"], qs)))
    fil = [("Verdaderos positivos (pagaron y estaban en el grupo)", "vp", lambda v: f1(v, 0)),
           ("Falsos positivos (en el grupo y no pagaron)", "fp", lambda v: f1(v, 0)),
           ("Falsos negativos (pagaron fuera del grupo)", "fn", lambda v: f1(v, 0)),
           ("Precisión: tasa de pago del grupo", "prec", lambda v: f1(v * 100, dec(v * 100) + 1) + "%"),
           ("Sensibilidad (recall): % de pagadores en el grupo", "sens", lambda v: f1(v * 100, 1) + "%"),
           ("Especificidad: % de no pagadores fuera del grupo", "esp", lambda v: f1(v * 100, 1) + "%"),
           ("F1", "f1", lambda v: f1(v, 3)), ("Lift del grupo", "lift", lambda v: f1(v, 1) + "×")]
    o = ['<div class="card" style="margin-top:14px"><h3>Métricas de clasificación (el grupo se toma como «predice pago»)</h3><table><tr><th class="izq">Métrica</th>']
    o += [f"<th>{esc(c)}</th>" for c, _ in cols]
    o.append("</tr>")
    for nombre, k, fmt in fil:
        o.append(f'<tr><td class="izq">{esc(nombre)}</td>' + "".join(f"<td>{fmt(m[k]) if m[k] is not None else '—'}</td>" for _, m in cols) + "</tr>")
    o.append('</table><p class="nota">No se informa la exactitud: con tasas de pago menores al 2 %, marcar «no paga» a todos da '
             'más de 98 % y no distingue nada.</p></div>')
    return "".join(o)


def metodo_corto(t):
    t = (t or "").lower()
    if "split" in t:
        return "corte interno 70/30 del mes en curso"
    if "walk" in t:
        return "walk-forward sobre el mes en curso"
    if "fuera de tiempo" in t:
        return "fuera de tiempo, último mes cerrado"
    return t[:40]


def html_desempeno(R, nombre_mes, tema="light"):
    E = R["elegido"]
    ini, ult, serie = E["inicial"], E["ultima"], E["serie"]
    p = pct
    dm_ = lambda d: d[8:10] + "-" + d[5:7]
    M = R["meses"]
    simple = bool(ini.get("con_simple"))
    cartera_a = R["tipo"] == "cartera_a"
    sec = iter(range(1, 20))
    H2 = lambda t: f'<h2><span class="num">{next(sec)}</span>{esc(t)}</h2>'
    o = [f'<!doctype html><html lang="es" data-theme="{esc(tema)}"><head><meta charset="utf-8"><style>{ESTILO}</style></head><body><div class="wrap">']
    # cabecera técnica
    o.append(f'<div class="cab"><div class="k">Informe técnico · desempeño del modelo</div>'
             f'<h1>{esc(R["cartera"])} · campaña {esc(E["campana"])} · {esc(nombre_mes)}</h1><dl class="ficha">'
             f'<dt>Modelo</dt><dd>{esc(R["modelo"])}</dd>'
             f'<dt>Lista evaluada</dt><dd>{esc(R["lista_txt"])}</dd>'
             f'<dt>Universo</dt><dd>clientes de la lista que aún no habían pagado en el mes</dd>'
             f'<dt>Evento «pagó»</dt><dd>pago de la campaña desde {esc(R["desde_txt"])}, dentro del mes</dd>'
             f'<dt>Pagos</dt><dd>BD, hasta el {esc(E["pagos_hasta"])} (sin pagos en cuarentena)</dd>'
             f'<dt>Listas evaluadas</dt><dd>{len(serie)} (con {MIN_PAGADORES} o más pagadores posteriores): inicial {dm_(ini["dia"])}, '
             f'última evaluable {dm_(ult["dia"])}; la más reciente, {dm_(serie[-1]["dia"])} ({serie[-1]["pagadores"]} pagadores después)</dd></dl></div>')
    for a in R.get("avisos", []):
        o.append(f'<div class="dict acept"><span class="est acept">Aviso</span><div>{esc(a)}</div></div>')
    # indicadores
    m1 = p(ini["m_p1_m"], ini["monto"])
    k3 = (f'<div class="kpi"><div class="l">Monto en P1 · lista inicial</div><div class="v">{f1(m1)}%</div>'
          f'<div class="n">P1 = {f1(p(ini["m_p1_c"], ini["clientes"]))}% de la lista · S/ {f1(ini["monto"], 0)} pagados</div>'
          + (chip_delta(m1, p(ini["s_p1_m"], ini["monto"])) if simple else "") + '</div>')
    d1 = ini["deciles"][0]["lift"] if ini["deciles"] else None
    o.append('<div class="kpis">'
             f'<div class="kpi"><div class="l">AUC · lista inicial {dm_(ini["dia"])}</div><div class="v">{f1(ini["auc"], 3)}</div>'
             f'<div class="n">{f1(ini["pagadores"], 0)} pagadores de {f1(ini["clientes"], 0)} clientes</div></div>'
             f'<div class="kpi"><div class="l">AUC · última lista evaluable {dm_(ult["dia"])}</div><div class="v">{f1(ult["auc"], 3)}</div>'
             f'<div class="n">{f1(ult["pagadores"], 0)} pagadores después de esa lista</div></div>'
             + k3 +
             f'<div class="kpi"><div class="l">Lift del decil 1</div><div class="v">{f1(d1, 1)}×</div>'
             f'<div class="n">tasa de pago del 10 % superior ÷ tasa de la lista</div></div></div>')
    # 1 · dictamen
    o.append(f'<section>{H2("Dictamen y criterios de evaluación")}<p class="desc">Cada indicador se compara con un umbral fijo. '
             'La lista inicial mide el orden con todo el mes por delante; la última lista mide el orden vigente con los pagos '
             'que quedan. El dictamen toma el peor estado de los indicadores.</p>' + html_criterios(R) + '</section>')
    # 2 · discriminación
    ley_m = '<div class="ley"><span><i style="background:var(--m)"></i>modelo</span></div>'
    o.append(f'<section>{H2("Capacidad de discriminación (AUC)")}<p class="desc">Probabilidad de que un cliente que pagó tenga '
             'mayor puntaje que uno que no pagó (0,5 = azar; 1 = orden perfecto). Día a día: cada lista evaluada contra los pagos '
             f'posteriores hasta fin de mes; solo listas con {MIN_PAGADORES} o más pagadores posteriores.</p>')
    if cartera_a:
        etq = [f'{MES_CORTO[m["mes"]]} {str(m["anio"])[2:]}' for m in M]
        ley_auc = ('<div class="ley"><span><i style="background:var(--m)"></i>en vivo · lista inicial del mes</span>'
                   '<span><i style="background:transparent;border:2px solid var(--m);height:8px;width:8px;border-radius:50%"></i>prueba de Revision (día 1)</span></div>')
        o.append('<div class="grid">'
                 f'<div class="card"><h3>AUC por mes</h3>{ley_auc}'
                 + linea(etq, [("AUC", "m", [m["auc"] for m in M], [m["fuente"] == "retro" for m in M])], ref=(0.5, "")) + '</div>'
                 f'<div class="card"><h3>AUC por lista · {esc(nombre_mes)}</h3>{ley_m}'
                 + linea([dm_(s["dia"]) for s in serie], [("AUC", "m", [s["auc"] for s in serie], None)]) + '</div></div>')
    else:
        val = [v for v in R.get("validacion", []) if v.get("fecha_scoreada")]
        pts = [(v["fecha_scoreada"], v.get("auc"), v.get("ic_bajo"), v.get("ic_alto"), v.get("auc_regla")) for v in val]
        ev, prev = [], None
        for v in val:
            if v.get("version") != prev and prev is not None:
                ev.append((v["fecha_scoreada"], v.get("version")))
            prev = v.get("version")
        o.append(f'<div class="card"><h3>Validación que escribe el motor cada día (reporte_motor)</h3>'
                 '<div class="ley"><span><i style="background:var(--m)"></i>AUC de pago</span><span><i style="background:var(--m-soft);height:10px"></i>IC95</span>'
                 '<span><i style="background:var(--s)"></i>regla Tipo_InicioGestion</span><span><i style="background:var(--warn)"></i>cambio de versión</span></div>'
                 + linea_larga(pts, eventos=ev) +
                 '<p class="nota">v1 (hasta el 1-oct): AUC medido sobre el mes en curso con los pagos acumulados de pocos días, o con un '
                 'corte interno 70/30 en junio; por eso salta de un día a otro y no es comparable. v2.1 y v2.2 (desde el 3-oct): AUC '
                 'fuera de tiempo sobre el último mes cerrado completo, con IC95 y comparado con la regla; cambia solo al cerrar el mes. '
                 'Valor marcado: último reporte de cada mes.</p></div>')
        o.append(f'<div class="card" style="margin-top:14px"><h3>AUC real por lista · {esc(nombre_mes)}</h3>{ley_m}'
                 + linea([dm_(s["dia"]) for s in serie], [("AUC", "m", [s["auc"] for s in serie], None)], W=1100, H=230) + '</div>')
    o.append('</section>')
    # 3 · matriz de confusión
    o.append(f'<section>{H2("Matriz de confusión por prioridad")}<p class="desc">Lista inicial ({dm_(ini["dia"])}): cuántos '
             'clientes de cada prioridad pagaron y cuántos no. Un buen orden concentra los pagos en P1 y P2 con tasas que bajan '
             'de P1 a P4. Color: participación en el total de su columna.</p>')
    if simple and "s" in ini["prio"]:
        o.append('<div class="grid">' + html_matriz(ini["prio"]["m"], "Modelo") + html_matriz(ini["prio"]["s"], "Puntaje simple") + '</div>')
    elif "m" in ini["prio"]:
        o.append(html_matriz(ini["prio"]["m"], "Modelo"))
    if "m" in ini["prio"]:
        o.append(html_metricas_clasif(ini))
    o.append('</section>')
    # 4 · ganancia
    cl = [p(ini[f"m_{k}_c"], ini["clientes"]) for k in ("p1", "p12", "p123")]
    ets = ["P1", "P1+P2", "P1–P3"]
    def pts(tag, sfx, tot):
        return [(c, p(ini[f"{tag}_{k}_{sfx}"], tot), e) for c, k, e in zip(cl, ("p1", "p12", "p123"), ets)]
    ley = ('<div class="ley"><span><i style="background:var(--m)"></i>modelo</span>'
           + ('<span><i style="background:var(--s)"></i>puntaje simple</span>' if simple else "") + '</div>')
    o.append(f'<section>{H2("Concentración del pago por prioridad (curva de ganancia)")}<p class="desc">Lista inicial: parte del '
             'monto y de los pagadores posteriores que ya estaba en P1, P1+P2 y P1–P3, según el tamaño de cada grupo. La diagonal '
             'es una selección al azar.</p><div class="grid">'
             f'<div class="card"><h3>% del monto pagado</h3>{ley}' + ganancia(pts("m", "m", ini["monto"]), pts("s", "m", ini["monto"]) if simple else None) + '</div>'
             f'<div class="card"><h3>% de los clientes que pagaron</h3>{ley}' + ganancia(pts("m", "n", ini["pagadores"]), pts("s", "n", ini["pagadores"]) if simple else None) + '</div>'
             '</div>')
    ser = [("Modelo", "m", [p(s["m_p1_m"], s["monto"]) for s in serie], None)]
    if simple:
        ser.append(("Puntaje simple", "s", [p(s["s_p1_m"], s["monto"]) for s in serie], None))
    o.append(f'<div class="card" style="margin-top:14px"><h3>% del monto pagado después de cada lista que estaba en su P1</h3>{ley}'
             + linea([dm_(s["dia"]) for s in serie], ser, lo=0, hi=100, fmt=lambda v: f1(v, 0) + "%", W=1100, H=250, area=False)
             + '</div></section>')
    # 5 · deciles
    o.append(f'<section>{H2("Pago real por decil de probabilidad")}<p class="desc">Lista inicial en 10 grupos iguales según la '
             'probabilidad del modelo (decil 1 = el 10 % más alto). Columna: tasa de pago; etiqueta: lift (veces la tasa de la '
             'lista). Con un buen orden las columnas bajan de izquierda a derecha.</p>'
             f'<div class="card">{deciles_svg(ini["deciles"])}</div></section>')
    # 6 · rango de capital
    if ini.get("rangos"):
        rg = ini["rangos"]
        filas = "".join(
            f'<tr><td class="izq"><b>{esc(r["rango"])}</b></td><td>{f1(r["clientes"], 0)}</td><td>{f1(r["m_p1_c"], 0)} '
            f'<small>{f1(p(r["m_p1_c"], r["clientes"]), 0)}%</small></td><td>{f1(r["pagadores"], 0)}</td><td>{f1(r["tasa"], dec(r["tasa"] or 1) + 1)}%</td>'
            f'<td>{f1(r["pct_pagadores"], 1)}%</td><td>S/ {f1(r["monto"], 0)}</td><td>{f1(r["pct_monto"], 1)}%</td>'
            f'<td>{f1(r["m_p1_n"], 0)}{(" / " + f1(r["s_p1_n"], 0)) if simple and r.get("s_p1_n") is not None else ""}</td>'
            f'<td>{f1(r["auc"], 3) if r["auc"] is not None else "—"}</td></tr>' for r in rg)
        o.append(f'<section>{H2("Pago por rango de capital")}<p class="desc">Lista inicial por rango de capital de la base. Muestra '
                 'en qué rangos paga la cartera, cuánto de cada rango puso el modelo en P1 y si el modelo también ordena dentro de '
                 'cada rango (AUC del rango).</p>'
                 f'<div class="card"><div class="ley"><span><i style="background:var(--d3);height:10px"></i>tasa de pago del rango</span>'
                 f'<span><i style="background:transparent;border-top:2px dashed var(--muted);height:0"></i>tasa de la lista: '
                 f'{f1(p(ini["pagadores"], ini["clientes"]), dec(p(ini["pagadores"], ini["clientes"])) + 1)}%</span></div>{rangos_svg(rg)}</div>'
                 '<div class="card" style="margin-top:14px"><table><tr><th class="izq">Rango de capital</th><th>Clientes</th><th>En P1</th>'
                 '<th>Pagadores</th><th>Tasa de pago</th><th>% de pagadores</th><th>Monto pagado</th><th>% del monto</th>'
                 f'<th>Pagadores en P1{" (modelo / simple)" if simple else ""}</th><th>AUC del rango</th></tr>{filas}</table></div></section>')
    # 7 · importancia
    if R["importancia"]:
        items = [(r["variable"], float(r["importancia"]), False) for r in R["importancia"]]
        extra, nota = None, ""
        if R.get("importancia_mes"):
            x = R["importancia_mes"]
            extra = (f'Mejor resultado en el mes · puesto {x["puesto"]}', float(x["importancia"]), True)
            nota = ('<p class="nota">En naranja, la variable que recoge las promesas de pago del mes: pesa poco porque el modelo se '
                    'entrenó con la foto del día 1, cuando casi no hay promesas del mes.</p>')
        fuente = ("importancia_variables.csv (modelo instalado)" if cartera_a else
                  "modelo_pago_*.json de la última estrategia del mes; las variables binarias de producto, origen, plazo y "
                  "segmento se suman en su grupo")
        o.append(f'{"<section>"}{H2("Importancia de variables")}<p class="desc">Las 10 variables con mayor ganancia total en los '
                 f'árboles del modelo de pago (% del total). Fuente: {esc(fuente)}. Cambia solo cuando se reentrena el modelo.</p>'
                 f'<div class="card">{importancia_svg(items, extra)}{nota}</div></section>')
    # 8 · detalle por mes
    if cartera_a:
        filas = "".join(
            f'<tr><td class="izq"><b>{MES_CORTO[m["mes"]]} {str(m["anio"])[2:]}</b></td><td>{esc(m["campana"])}</td><td>{f1(m["auc"], 3)}</td>'
            f'<td>{f1(m["p1_m_pct"])}%</td><td>{f1(m["s_p1_m_pct"]) + "%" if m.get("s_p1_m_pct") is not None else "—"}</td><td>{m["p1_n"]}</td>'
            f'<td><span class="pill{"" if m["fuente"] == "retro" else " vivo"}">'
            f'{"prueba de Revision · día 1" if m["fuente"] == "retro" else "en vivo · lista del " + dm_(m["desde"])}</span></td></tr>' for m in M)
        o.append(f'<section>{H2("Detalle por mes")}<div class="card"><table><tr><th class="izq">Mes</th><th>Campaña</th>'
                 '<th>AUC</th><th>Monto en P1</th><th>P1 del puntaje simple</th><th>Pagadores en P1</th><th>Fuente</th></tr>'
                 f'{filas}</table><p class="nota">La prueba de Revision usa la lista del día 1 y todo el mes; las listas en vivo empiezan el '
                 'día en que el XGBoost empezó a ordenar (22-10 en octubre), así que no son igual de exigentes.</p></div></section>')
    else:
        filas = "".join(
            f'<tr><td class="izq"><b>{MES_CORTO[m["mes"]]} {str(m["anio"])[2:]}</b></td><td>{esc(m.get("version") or "")}</td>'
            f'<td class="izq">{esc(metodo_corto(m.get("metodo")))}</td><td>{f1(m["auc"], 3)}</td>'
            f'<td>{(f1(m["ic"][0], 2) + "–" + f1(m["ic"][1], 2)) if m.get("ic") and m["ic"][0] is not None else "—"}</td>'
            f'<td>{(f1(m["captura"], 0) + "% " + esc(m.get("top") or "")) if m.get("captura") is not None else "—"}</td>'
            f'<td>{(f1(m["eventos"], 0) + " / " + f1(m["esperados"], 1)) if m.get("esperados") else "—"}</td>'
            f'<td>{f1(m["auc_regla"], 3) if m.get("auc_regla") is not None else "—"}</td></tr>' for m in M)
        o.append(f'{"<section>"}{H2("Detalle por mes (validación del motor)")}<div class="card"><table><tr><th class="izq">Mes del reporte</th>'
                 '<th>Versión</th><th class="izq">Método</th><th>AUC</th><th>IC95</th><th>Captura</th><th>Pagadores / esperados</th>'
                 f'<th>AUC de la regla</th></tr>{filas}</table><p class="nota">Último reporte_motor de cada mes. La medición real de '
                 f'este informe (secciones 1 a 6) usa las listas y los pagos de la BD de {esc(nombre_mes)}.</p></div></section>')
    o.append("</div></body></html>")
    return "".join(o)
