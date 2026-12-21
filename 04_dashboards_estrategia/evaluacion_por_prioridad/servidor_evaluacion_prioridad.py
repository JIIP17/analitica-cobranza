# -*- coding: utf-8 -*-
"""Evaluación por prioridad · Cartera_C Masiva / Cartera_R (19): página local con datos en vivo de bd_crm.

Equipo, 2026-11-25, pedido de Analista (TAREA-093). Es la hermana de «Evaluacion por Rango» (Cartera_A, por rango de monto
campaña), con la PRIORIDAD del motor (P1–P4 y «Pagó en el mes») como eje principal.

Doble clic en «Abrir Evaluacion por Prioridad.vbs»: se abre http://127.0.0.1:5006/. El botón «Actualizar desde la BD»
corre las consultas del Informe de KPIs para la cartera 19 (solo SELECT, sesión de solo lectura) con la conexión de un
.env que ya existe (no se copia ni se muestra), lee las listas diarias del motor (las fotos de la noche en OneDrive) y
guarda todo dentro de «Evaluacion por Prioridad.html», que así también se abre sin conexión con lo último que se trajo.
El programa se apaga solo unos segundos después de cerrar la pestaña (5 minutos si el navegador se cae).

Por consola: `python servidor_evaluacion_prioridad.py --actualizar` trae los datos y los guarda sin abrir la página.
"""
import argparse
import datetime
import json
import os
import re
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

import numpy as np
import pandas as pd

CARPETA = Path(__file__).resolve().parent
PAGINA = CARPETA / "Evaluacion por Prioridad.html"
PLANTILLA = CARPETA / "Evaluacion por Prioridad.plantilla.html"   # versión sin datos que trae el repo
if not PAGINA.exists() and PLANTILLA.exists():
    import shutil; shutil.copyfile(PLANTILLA, PAGINA)
ESCRITORIO = CARPETA.parent
ENV_RUTAS = [CARPETA / ".env", CARPETA.parents[1] / "05_kpi_reportes" / "kpi_gestiones_diaria" / ".env"]          # el primero que exista
LOG = CARPETA / "evaluacion_prioridad.log"
CACHE = CARPETA / "_cache_listas"              # una copia chica de la prioridad de cada lista (solo en esta PC)
PUERTO = 5006
CARTERA = 19                                   # Cartera_C Masiva (Cartera_R)
N_CAMPANAS = 2                                 # la campaña más reciente y la anterior (para comparar)
TIPOS_GESTION = (1, 3, 8, 10, 13, 14, 15)      # los mismos del Informe de KPIs
TIPO_CAMBIO_USD = 3.5                          # obligaciones en dólares (moneda 'D') a soles: TC 3.5 siempre
CONTACTADO = "Contacto Directo"
MARCA_DATOS = '<script id="datos" type="application/json">'
# Listas del motor: la foto de cada noche en OneDrive (histórico de la noche, regla de Analista del 18-11).
RAIZ_LISTAS = Path.home() / "OneDrive - EMPRESA_SAC" / "BD_HISTORICO_Cartera_C" / "ESTRATEGIA_DIARIA"
FOTO = "telefono_manejo_scoring_tel.csv"
PATRON_CARPETA = re.compile(r"^Estrategia (\d{2})-(\d{2}) \(19-Cartera_C Masiva\)$")
# Código de prioridad: 1–4 = P1–P4, 5 = pagó en el mes, 6 = no está en la lista, 0 = no había lista ese día.
PRIO_CODIGO = {"P1": 1, "P2": 2, "P3": 3, "P4": 4, "PAGO_EN_EL_MES": 5}
RE_CUADRANTE = re.compile(r"^\s*(?:Prioridad\s*|P)([1-4])\b")
CORTES_RANGO = ((500, 1), (1000, 2), (3000, 3), (5000, 4), (15000, 5))   # rango de capital, como RangoCapital
CAMBIOS_MAX = 0.2                              # si cambia más del 20 % de una lista a otra, se guarda entera


def log(msg: str) -> None:
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


# --------------------------------------------------------------------------- conexión (igual que el Informe de KPIs)
def leer_env() -> dict:
    for ruta in ENV_RUTAS:
        if ruta.exists():
            valores = {}
            for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
                linea = linea.strip()
                if not linea or linea.startswith("#") or "=" not in linea:
                    continue
                clave, _, valor = linea.partition("=")
                valores[clave.strip()] = valor.strip().strip("'\"")
            return valores
    return {}


def conectar():
    import pymysql
    env = leer_env()

    def var(nombre, defecto=""):
        return os.environ.get(nombre) or env.get(nombre, defecto)

    faltan = [k for k in ("DB_HOST", "DB_USER", "DB_PASSWORD") if not var(k)]
    if faltan:
        raise RuntimeError("Faltan datos de conexión (" + ", ".join(faltan) + "). Se buscan en: " +
                           " o ".join(str(r) for r in ENV_RUTAS))
    conn = pymysql.connect(host=var("DB_HOST"), port=int(var("DB_PORT", "3306") or 3306), user=var("DB_USER"),
                           password=var("DB_PASSWORD"), database=var("DB_NAME", "bd_crm") or "bd_crm",
                           charset="utf8mb4", connect_timeout=15, read_timeout=600)
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
    except Exception:   # si la BD no lo admite, igual solo se corren SELECT
        pass
    return conn


def consultar(conn, sql: str, params: tuple) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columnas = [c[0] for c in cur.description]
        return pd.DataFrame(list(cur.fetchall()), columns=columnas)


def marcas(n: int) -> str:
    return ", ".join(["%s"] * n)


# --------------------------------------------------------------------------- consultas (las del Informe de KPIs)
SQL_CAMPANAS = """
    SELECT ca.idCampana, ca.nombre AS Campana, ca.fecha_inicio, ca.fecha_fin, ca.activo
    FROM campana ca
    WHERE ca.Cartera_id = %s AND ca.eliminado = 0
    ORDER BY ca.fecha_inicio DESC, ca.idCampana DESC
    LIMIT %s
"""


def consultar_bd(conn) -> dict:
    camp = consultar(conn, SQL_CAMPANAS, (CARTERA, N_CAMPANAS))
    if camp.empty:
        raise RuntimeError(f"No hay campañas de la cartera {CARTERA} en Crm_Sistema.")
    ids = [int(x) for x in camp["idCampana"]]
    desde = pd.to_datetime(camp["fecha_inicio"]).min().normalize().strftime("%Y-%m-%d")
    hasta_excl = (pd.Timestamp.now().normalize() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    tipos = marcas(len(TIPOS_GESTION))
    G = consultar(conn, f"""
        SELECT STRAIGHT_JOIN gestion.Deudor_id, gestion.Gestor_id AS Agente_id, gestion.fecha_gestion,
               contactabilidad.descripcion AS estado_contabilidad, gestion.origenCrm_Sistema_id AS origen
        FROM gestion
        INNER JOIN campana ON campana.idCampana = gestion.Campana_id
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        INNER JOIN tipogestion ON tipogestion.idtipogestion = gestion.tipogestion_id
        INNER JOIN resultado ON resultado.idResultado = gestion.Resultado_id
        INNER JOIN contactabilidad ON contactabilidad.idContactabilidad = resultado.Contactabilidad_id
        WHERE gestion.eliminado = 0
          AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
          AND gestion.cartera_id IN (%s) AND gestion.tipogestion_id IN ({tipos})
        """, (desde, hasta_excl, CARTERA, *TIPOS_GESTION))
    K = consultar(conn, """
        SELECT STRAIGHT_JOIN compromiso.Deudor_id, compromiso.Gestor_id AS Agente_id, compromiso.monto,
               gestion.fecha_gestion, gestion.origenCrm_Sistema_id AS origen
        FROM gestion
        INNER JOIN compromiso ON compromiso.Gestion_id = gestion.idGestion
        INNER JOIN campana ON campana.idCampana = compromiso.Campana_id
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        WHERE campana.cartera_id IN (%s) AND compromiso.eliminado = 0
          AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
        """, (CARTERA, desde, hasta_excl))
    P = consultar(conn, """
        SELECT pago.Deudor_id, pago.Gestor_id AS Agente_id, pago.fecha_pago, pago.importe_mn AS importe
        FROM pago
        INNER JOIN campana ON campana.idCampana = pago.Campana_id
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        WHERE pago.eliminado = 0
          AND pago.fecha_pago >= %s AND pago.fecha_pago < %s
          AND cartera.idcartera IN (%s)
        """, (desde, hasta_excl, CARTERA))
    Agente_Ejecutor = consultar(conn, f"""
        SELECT persona.idPersona AS idAgente, MAX(persona.PrimNomyApePat) AS nombre_apellido
        FROM campana_gestor
        INNER JOIN persona ON persona.idPersona = campana_gestor.Persona_id
        WHERE campana_gestor.campana_id IN ({marcas(len(ids))})
        GROUP BY persona.idPersona
        """, tuple(ids))
    OB = consultar(conn, f"""
        SELECT STRAIGHT_JOIN obligacion.idObligacion, obligacion.Campana_id AS campana_id,
               obligacion.Deudor_id AS deudor_id, obligacion.moneda, obligacion.capital, obligacion.cosecha,
               obligacion.Tipo_InicioGestion, obligacion.prioridad
        FROM obligacion
        INNER JOIN campana ON campana.idCampana = obligacion.Campana_id
        INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
        WHERE obligacion.eliminado = 0 AND obligacion.Campana_id IN ({marcas(len(ids))})
        """, tuple(ids))
    # Teléfonos: NO se consulta la tabla telefono (MyISAM, millones de filas): por lotes de 2,000 deudores tarda
    # ~15 s cada uno (~30 min para Cartera_C) y frena las escrituras. «Sin clasificación» sale de
    # obligacion.prioridad: la noche solo prioriza a quien tiene celular activo (Analista 25-11: solo la BD).
    return {"camp": camp, "ob": OB, "G": G, "K": K, "P": P, "Agente_Ejecutor": Agente_Ejecutor}


# --------------------------------------------------------------------------- listas diarias del motor
def carpetas_listas(desde: pd.Timestamp, hasta: pd.Timestamp) -> list:
    """(fecha de la lista, ruta de la foto) de cada «Estrategia DD-MM (19-Cartera_C Masiva)» entre desde y hasta."""
    salida = []
    if not RAIZ_LISTAS.is_dir():
        return salida
    for mes in sorted(RAIZ_LISTAS.iterdir()):
        if not (mes.is_dir() and re.fullmatch(r"\d{4}-\d{2}", mes.name)):
            continue
        anio = int(mes.name[:4])
        for d in sorted(mes.iterdir()):
            m = PATRON_CARPETA.match(d.name)
            foto = d / FOTO
            if not m or not foto.is_file():
                continue
            try:
                fecha = pd.Timestamp(year=anio, month=int(m.group(2)), day=int(m.group(1)))
            except ValueError:
                continue
            if desde <= fecha <= hasta:
                salida.append((fecha, foto))
    return salida


def codigo_prioridad(prioridad: pd.Series, cuadrante: pd.Series) -> pd.Series:
    """`prioridad` (P1–P4, PAGO_EN_EL_MES: lo que la noche escribe en obligacion.prioridad, desde el 03-11); si viene
    vacía (octubre), el número de `Cuadrante_Cobranza` («Prioridad 1: …» o «P1»). 0 = sin prioridad."""
    cod = prioridad.fillna("").str.strip().map(PRIO_CODIGO)
    if cuadrante is not None:
        alt = pd.to_numeric(cuadrante.fillna("").str.extract(RE_CUADRANTE, expand=False), errors="coerce")
        cod = cod.fillna(alt)
    return cod.fillna(0).astype("int8")


def leer_lista(fecha: pd.Timestamp, foto: Path) -> pd.DataFrame:
    """idObligacion, campana_id y código de prioridad de una foto; con copia chica en _cache_listas."""
    CACHE.mkdir(exist_ok=True)
    st = foto.stat()
    destino = CACHE / f"lista_{fecha:%Y-%m-%d}.csv.gz"
    meta = CACHE / f"lista_{fecha:%Y-%m-%d}.json"
    try:
        if destino.exists() and meta.exists():
            m = json.loads(meta.read_text(encoding="utf-8"))
            if m.get("mtime") == st.st_mtime and m.get("size") == st.st_size:
                return pd.read_csv(destino, dtype={"idObligacion": "int64", "campana_id": "int64", "cod": "int8"})
    except Exception:
        pass
    t = time.time()
    hdr = pd.read_csv(foto, nrows=0, encoding="utf-8-sig").columns.tolist()
    cols = [c for c in ("idObligacion", "campana_id", "prioridad", "Cuadrante_Cobranza") if c in hdr]
    if "idObligacion" not in cols or "campana_id" not in cols:
        raise RuntimeError(f"La foto {foto} no tiene idObligacion o campana_id.")
    partes = []
    for ch in pd.read_csv(foto, usecols=cols, dtype=str, encoding="utf-8-sig", chunksize=500000):
        partes.append(ch.drop_duplicates("idObligacion"))
    df = pd.concat(partes, ignore_index=True).drop_duplicates("idObligacion")
    out = pd.DataFrame({
        "idObligacion": pd.to_numeric(df["idObligacion"], errors="coerce"),
        "campana_id": pd.to_numeric(df["campana_id"], errors="coerce"),
        "cod": codigo_prioridad(df["prioridad"] if "prioridad" in df else pd.Series("", index=df.index),
                                df["Cuadrante_Cobranza"] if "Cuadrante_Cobranza" in df else None)})
    out = out.dropna(subset=["idObligacion", "campana_id"]).astype({"idObligacion": "int64", "campana_id": "int64"})
    if os.stat(foto).st_mtime == st.st_mtime:   # no se guarda si la foto cambió mientras se leía
        tmp = destino.with_name(destino.name + ".tmp")
        out.to_csv(tmp, index=False, compression="gzip")
        os.replace(tmp, destino)
        meta.write_text(json.dumps({"foto": str(foto), "mtime": st.st_mtime, "size": st.st_size,
                                    "segundos": round(time.time() - t, 1)}), encoding="utf-8")
    log(f"lista {fecha:%Y-%m-%d} leída de la foto ({len(out)} obligaciones, {time.time() - t:.1f} s)")
    return out


def listas_por_deudor(camp: pd.DataFrame, ob: pd.DataFrame):
    """Una fila por lista y deudor: campaña, fecha de la lista, vigente desde (fecha + 1) y código. Por deudor: 5 si
    alguna de sus obligaciones dice «pagó en el mes»; si no, la mejor prioridad (en la práctica es la misma)."""
    ini, fin = camp["ini"].min(), camp["fin"].max()
    deudor_de = pd.Series(ob["deudor_id"].values, index=ob["idObligacion"].values)
    deudor_de = deudor_de[~deudor_de.index.duplicated()]
    campanas = set(int(x) for x in camp["idCampana"])
    filas = []
    for fecha, foto in carpetas_listas(ini - pd.Timedelta(days=1), fin):
        L = leer_lista(fecha, foto)
        if L.empty:
            continue
        c = int(L["campana_id"].mode().iloc[0])
        if c not in campanas:
            continue
        L = L[(L["campana_id"] == c) & (L["cod"] > 0)].copy()
        L["deudor_id"] = L["idObligacion"].map(deudor_de)
        L = L.dropna(subset=["deudor_id"])
        if L.empty:
            continue
        g = L.groupby("deudor_id")["cod"]
        cod = g.min().where(g.max() < 5, 5)
        filas.append(pd.DataFrame({"camp": c, "fecha": fecha, "vigente": fecha + pd.Timedelta(days=1),
                                   "deudor_id": cod.index.astype("int64"), "cod": cod.values.astype("int8")}))
    if not filas:
        return pd.DataFrame(columns=["camp", "fecha", "vigente", "deudor_id", "cod"])
    return pd.concat(filas, ignore_index=True)


# --------------------------------------------------------------------------- de las consultas a los datos de la página
def _moda(s: pd.Series):
    s = s.dropna()
    if s.empty:
        return -1
    vc = s.value_counts()
    return int(sorted(vc[vc == vc.max()].index.tolist(), key=str)[0])


def _min_texto(s: pd.Series):
    s = s.dropna().astype(str).str.strip()
    s = s[s != ""]
    return s.min() if not s.empty else None


def _rango(x) -> int:
    if pd.isna(x):
        return 0
    for tope, r in CORTES_RANGO:
        if x <= tope:
            return r
    return 6


def _limpiar(df: pd.DataFrame, col_fecha: str) -> pd.DataFrame:
    df = df.copy()
    for c in ("Deudor_id", "Agente_id"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["dia"] = pd.to_datetime(df[col_fecha], errors="coerce").dt.normalize()
    df = df.dropna(subset=["Deudor_id", "Agente_id", "dia"])
    df[["Deudor_id", "Agente_id"]] = df[["Deudor_id", "Agente_id"]].astype("int64")
    return df


LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"   # cosechas en una letra ('-' = sin cosecha)


def armar_datos(camp, ob, G, K, P, Agente_Ejecutor, corte: str, fuente: str, listas=None) -> dict:
    camp = camp.copy()
    camp["idCampana"] = pd.to_numeric(camp["idCampana"]).astype(int)
    camp["ini"] = pd.to_datetime(camp["fecha_inicio"]).dt.normalize()
    camp["fin"] = pd.to_datetime(camp["fecha_fin"]).dt.normalize()

    ob = ob.copy()
    ob["campana_id"] = pd.to_numeric(ob["campana_id"]).astype(int)
    ob["deudor_id"] = pd.to_numeric(ob["deudor_id"]).astype("int64")
    ob["idObligacion"] = pd.to_numeric(ob["idObligacion"]).astype("int64")
    dolares = ob["moneda"].astype(str).str.strip().str.upper().eq("D")
    v = pd.to_numeric(ob["capital"], errors="coerce").fillna(0.0)
    ob["capital_s"] = v.where(~dolares, v * TIPO_CAMBIO_USD)
    ob["Tipo_InicioGestion"] = pd.to_numeric(ob["Tipo_InicioGestion"], errors="coerce")
    # mismas reglas que _min_texto y _moda (Evaluacion por Rango), pero vectorizadas: Cartera_C tiene cientos de miles de
    # pares campaña-deudor y con funciones Python por grupo tardaba más de 10 minutos
    llave = ["campana_id", "deudor_id"]
    cli = ob.groupby(llave, sort=True).agg(capital=("capital_s", "sum")).reset_index()
    cos = ob[llave].assign(cosecha=ob["cosecha"].astype("string").str.strip())
    cos = cos[cos["cosecha"].notna() & (cos["cosecha"] != "")].groupby(llave)["cosecha"].min()
    cli["cosecha"] = pd.MultiIndex.from_frame(cli[llave]).map(cos.to_dict().get)
    tp = ob[llave].assign(tipo=ob["Tipo_InicioGestion"]).dropna(subset=["tipo"])
    tp = tp.groupby(llave + ["tipo"]).size().reset_index(name="n")
    tp["txt"] = tp["tipo"].astype(int).astype(str)
    tp = tp.sort_values(llave + ["n", "txt"], ascending=[True, True, False, True]).drop_duplicates(llave)
    moda = dict(zip(zip(tp["campana_id"], tp["deudor_id"]), tp["tipo"].astype(int)))
    cli["tipo"] = [moda.get(k, -1) for k in zip(cli["campana_id"], cli["deudor_id"])]

    G = _limpiar(G, "fecha_gestion")
    K = _limpiar(K, "fecha_gestion")
    P = _limpiar(P, "fecha_pago")
    G["cd"] = G["estado_contabilidad"].astype(str).str.strip().eq(CONTACTADO).astype(int)
    G["origen"] = pd.to_numeric(G["origen"], errors="coerce").fillna(0).astype(int)
    K["origen"] = pd.to_numeric(K["origen"], errors="coerce").fillna(0).astype(int)
    K["monto"] = pd.to_numeric(K["monto"], errors="coerce").fillna(0.0)
    P["importe"] = pd.to_numeric(P["importe"], errors="coerce").fillna(0.0)

    if listas is None:
        listas = listas_por_deudor(camp, ob)
    # clasificados hoy según la BD: deudor con alguna obligación con obligacion.prioridad
    pr_bd = ob["prioridad"].fillna("").astype(str).str.strip() != ""
    clasif_bd = ob[pr_bd].groupby("campana_id")["deudor_id"].agg(set).to_dict()

    fechas = [camp["ini"].min()] + [df["dia"].min() for df in (G, K, P) if not df.empty]
    base = min(fechas)
    ids = sorted(set(cli["deudor_id"]) | set(G["Deudor_id"]) | set(K["Deudor_id"]) | set(P["Deudor_id"]))
    ix = {d: i for i, d in enumerate(ids)}
    cosechas = sorted(cli["cosecha"].dropna().unique().tolist())
    if len(cosechas) > len(LETRAS):
        raise RuntimeError(f"Hay {len(cosechas)} cosechas; la página admite hasta {len(LETRAS)}.")
    cix = {c: LETRAS[i] for i, c in enumerate(cosechas)}
    dia = lambda serie: ((serie - base).dt.days).astype(int)

    datos_camp, resumen_listas = {}, {}
    for c, s in cli.groupby("campana_id"):
        s = s.assign(i=s["deudor_id"].map(ix)).sort_values("i")
        idx = s["i"].to_numpy()
        pos = pd.Series(np.arange(len(s)), index=s["deudor_id"].to_numpy())
        dc = {
            "n": int(len(s)),
            "didx": np.diff(idx, prepend=0).astype(int).tolist(),                 # índices de cliente, en diferencias
            "rng": "".join(str(_rango(x)) for x in s["capital"]),
            "cos": "".join(cix.get(x, "-") if x is not None else "-" for x in s["cosecha"]),
            "tipo": "".join(str(int(x)) if 0 <= int(x) <= 9 else "-" for x in s["tipo"]),
            "cap": [int(round(float(x))) for x in s["capital"]],
            "listas": [],
        }
        # listas del motor de esta campaña: la primera entera y las siguientes solo con lo que cambió
        Lc = listas[listas["camp"] == c] if len(listas) else listas
        previa, res = None, []
        for (fecha, vig), Lf in Lc.groupby(["fecha", "vigente"], sort=True):
            arr = np.full(len(s), 6, dtype=np.int8)
            p = Lf["deudor_id"].map(pos)
            ok = p.notna()
            arr[p[ok].astype(int).to_numpy()] = Lf.loc[ok, "cod"].to_numpy()
            entrada = {"fecha": fecha.strftime("%Y-%m-%d"), "vig": int((vig - base).days)}
            cambio = None if previa is None else np.flatnonzero(arr != previa)
            if cambio is None or len(cambio) > CAMBIOS_MAX * len(s):
                entrada["todo"] = "".join(map(str, arr.tolist()))
            else:
                entrada["cambios"] = np.column_stack([cambio, arr[cambio]]).ravel().astype(int).tolist()
            dc["listas"].append(entrada)
            cuenta = np.bincount(arr, minlength=7)
            res.append({"fecha": entrada["fecha"], "vigente": vig.strftime("%Y-%m-%d"),
                        "n": {str(k): int(cuenta[k]) for k in range(1, 7)},
                        "fuera": int((~ok).sum()), "cambios": None if cambio is None else int(len(cambio))})
            previa = arr
        # 1 = clasificado hoy: el deudor tiene obligacion.prioridad en la BD (la noche solo prioriza a quien tiene
        # celular activo). Si la campaña no tiene ninguna prioridad en la BD (campañas viejas), no se calcula.
        cb = clasif_bd.get(c, set())
        dc["tel"] = "".join("1" if d in cb else "0" for d in s["deudor_id"]) if cb else ""
        resumen_listas[str(c)] = res
        datos_camp[str(c)] = dc

    gg = G.groupby(["dia", "Deudor_id", "Agente_id", "cd", "origen"]).size().reset_index(name="n")
    filas_G = [[int(a), ix[b], int(c), int(d), int(o), int(n)]
               for a, b, c, d, o, n in zip(dia(gg["dia"]), gg["Deudor_id"], gg["Agente_id"], gg["cd"], gg["origen"], gg["n"])]
    filas_K = [[int(a), ix[b], int(c), round(float(m), 2), int(o)]
               for a, b, c, m, o in zip(dia(K["dia"]), K["Deudor_id"], K["Agente_id"], K["monto"], K["origen"])]
    filas_P = [[int(a), ix[b], int(c), round(float(m), 2)]
               for a, b, c, m in zip(dia(P["dia"]), P["Deudor_id"], P["Agente_id"], P["importe"])]

    nombres = {}
    for i, n in zip(pd.to_numeric(Agente_Ejecutor["idAgente"], errors="coerce"), Agente_Ejecutor["nombre_apellido"]):
        if pd.notna(i) and isinstance(n, str) and n.strip():
            nombres[str(int(i))] = n.strip()
    for a in {r[2] for r in filas_G + filas_K + filas_P}:
        nombres.setdefault(str(a), f"Agente {a}")

    campanas = {str(int(r.idCampana)): {"nombre": str(r.Campana).strip(), "desde": r.ini.strftime("%Y-%m-%d"),
                                         "hasta": r.fin.strftime("%Y-%m-%d")} for r in camp.itertuples()}
    dias_datos = [r[0] for r in filas_G + filas_K + filas_P]
    ultimo = (base + pd.Timedelta(days=max(dias_datos))) if dias_datos else pd.Timestamp(corte[:10])
    return {
        "meta": {"corte": corte, "base": base.strftime("%Y-%m-%d"), "fuente": fuente, "n": len(ids),
                 "campanas": campanas, "ultimo_dia": ultimo.strftime("%Y-%m-%d"), "tipos": list(TIPOS_GESTION),
                 "listas": resumen_listas, "raiz_listas": str(RAIZ_LISTAS), "tc": TIPO_CAMBIO_USD},
        "cosechas": cosechas, "agentes": nombres, "camp": datos_camp, "G": filas_G, "K": filas_K, "P": filas_P,
    }


def guardar_en_pagina(datos: dict) -> None:
    html = PAGINA.read_text(encoding="utf-8")
    i = html.index(MARCA_DATOS) + len(MARCA_DATOS)
    j = html.index("</script>", i)
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tmp = PAGINA.with_name(PAGINA.name + ".tmp")
    tmp.write_text(html[:i] + texto + html[j:], encoding="utf-8")
    os.replace(tmp, PAGINA)


def traer_de_bd() -> dict:
    t0 = time.time()
    conn = conectar()
    try:
        dfs = consultar_bd(conn)
    finally:
        conn.close()
    t1 = time.time()
    corte = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    datos = armar_datos(**dfs, corte=corte, fuente="bd_crm en vivo (solo SELECT; consultas del Informe de KPIs)")
    guardar_en_pagina(datos)
    n_listas = sum(len(v) for v in datos["meta"]["listas"].values())
    log(f"datos de la BD: {len(dfs['G'])} gestiones, {len(dfs['K'])} promesas, {len(dfs['P'])} pagos, "
        f"{len(dfs['ob'])} obligaciones, campañas {list(datos['meta']['campanas'])}, "
        f"{n_listas} listas del motor; BD {t1 - t0:.1f} s, total {time.time() - t0:.1f} s")
    return datos


# --------------------------------------------------------------------------- página local
def crear_app():
    from flask import Flask, Response, jsonify

    app = Flask(__name__)
    inicio = time.time()
    estado = {"latido": inicio, "visto": False, "adios": None, "consultando": False}
    candado = threading.Lock()

    @app.get("/")
    def pagina():
        r = Response(PAGINA.read_text(encoding="utf-8"), mimetype="text/html")
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.post("/datos")
    def datos():
        if not candado.acquire(blocking=False):
            return jsonify(ok=False, error="Ya hay una consulta en curso; espera unos segundos."), 409
        estado["consultando"] = True
        t0 = time.time()
        try:
            d = traer_de_bd()
            return jsonify(ok=True, datos=d, segundos=round(time.time() - t0, 1))
        except Exception as e:
            log("ERROR " + traceback.format_exc())
            return jsonify(ok=False, error=f"{type(e).__name__}: {e}"), 500
        finally:
            estado["consultando"] = False
            estado["latido"] = time.time()
            candado.release()

    @app.post("/latido")
    def latido():
        estado.update(latido=time.time(), visto=True, adios=None)
        return ("", 204)

    @app.post("/adios")
    def adios():
        estado["adios"] = time.time()
        return ("", 204)

    def vigilante():
        while True:
            time.sleep(2)
            ahora = time.time()
            if estado["consultando"]:
                continue
            cerrar = ((estado["adios"] and ahora - estado["adios"] > 15 and ahora - estado["latido"] > 15) or
                      (estado["visto"] and ahora - estado["latido"] > 300) or
                      (not estado["visto"] and ahora - inicio > 600))
            if cerrar:
                log("fin: sin pestañas abiertas")
                os._exit(0)

    threading.Thread(target=vigilante, daemon=True).start()
    return app


def puerto_ocupado() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PUERTO), timeout=1):
            return True
    except OSError:
        return False


def main() -> int:
    if sys.stdout is None or sys.stderr is None:   # pythonw (sin ventana): lo que se imprima va al log
        salida = open(LOG, "a", encoding="utf-8")
        sys.stdout = sys.stdout or salida
        sys.stderr = sys.stderr or salida
    ap = argparse.ArgumentParser(description="Evaluación por prioridad · Cartera_C (página local)")
    ap.add_argument("--abrir", action="store_true", help="abre la página en el navegador")
    ap.add_argument("--actualizar", action="store_true", help="solo trae los datos de la BD y los guarda en la página")
    args = ap.parse_args()
    if args.actualizar:
        d = traer_de_bd()
        print("Listo:", d["meta"]["corte"], "· campañas", list(d["meta"]["campanas"]),
              "· listas", {c: len(v) for c, v in d["meta"]["listas"].items()})
        return 0
    url = f"http://127.0.0.1:{PUERTO}/"
    if puerto_ocupado():   # ya está corriendo: solo se abre la página
        if args.abrir:
            webbrowser.open(url)
        return 0
    app = crear_app()
    if args.abrir:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    log("inicio " + url)
    app.run(host="127.0.0.1", port=PUERTO, debug=False, use_reloader=False, threaded=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
