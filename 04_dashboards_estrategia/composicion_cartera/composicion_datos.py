"""
composicion_datos.py — arma las bases de la página «Composición de cartera y estrategia».

QUÉ HACE, por cartera (CARTERA_B Castigo, Cartera_C Masiva y cualquier otra de cartera_config.CARTERAS
que tenga motor y una carpeta del día reciente):

 1. Busca la carpeta del día más reciente  <EMPRESA_DATA_ROOT>\\<CARTERA>\\Estrategia DD-MM (...)  que ya tenga
    telefono_manejo_scoring_tel.csv, la última salida del pipeline (telefonos1 -> motor -> 03_scoring_telefonos).
    Es el mismo archivo del que dashboard_masivo exporta el pred y el gen: la página cuenta a los mismos
    clientes que la estrategia. Solo trae clientes con al menos un celular válido (así lo arma telefonos1).
 2. Lee de ese archivo, por lotes y solo las columnas que usa, una fila por obligación (Doc_Cartera,
    idObligacion) con los datos del cliente: prioridad del motor (Cuadrante_Cobranza, Cuadrante_Motivo,
    p_negociacion, valor_negociacion, En_Seguimiento), gestión del mes (NroGestiones, MejorCodigo,
    FechaUltimaGestion, Tipo_InicioGestion), Operador_id, Sueldo y NUEVO.
 3. Se conecta a la BD (solo SELECT, con db_config.get_engine y el .env de Scripts) y trae cada obligación de
    la campaña desde `obligacion`: deuda_total, monto_campania y moneda, una vez por obligación (sin el JOIN a
    obligacioncartera que multiplicaba los montos: TAREA-041). De ahí salen los montos de la página y el total de
    clientes y obligaciones de la campaña en la BD. Si la BD no responde, usa los montos del archivo y lo avisa.
 4. Marca alarma y pago con Alarmas.csv y Pagos.csv de la misma carpeta (dashboard_masivo saca a esos clientes
    de sus exports).
 5. Guarda la base comprimida en datos\\<CARTERA>.json con la «firma» de los archivos que usó. app.py la vuelve a
    armar sola cuando aparece una carpeta nueva o cambian Alarmas/Pagos; el botón «Actualizar» de la página la
    rehace al momento y vuelve a consultar la BD.

La prioridad (P1-P4) NO está en la BD: la calcula el motor (00_motor_priorizacion.py) cada día y queda en el
archivo del día. Por eso la página depende de que el pipeline haya corrido.

USO
  python composicion_datos.py                  todas las carteras, solo si hay datos nuevos
  python composicion_datos.py --forzar         todas, aunque no haya cambios (vuelve a consultar la BD)
  python composicion_datos.py --cartera CARTERA_B    una sola cartera
  python composicion_datos.py --sin-bd         sin consultar la BD (montos del archivo)

Formato de datos\\<CARTERA>.json (lo lee pagina\\composicion.html): {"meta", "dic", "z"}; z = gzip + base64 de un
binario columnar: claves de 48 bits del DOC (cyrb53, semilla EMPRESA; la página guarda el DOC codificado), columnas de
1 byte del cliente (meta.u8), montos uint32 del cliente (deuda, monto de campaña), columnas de 1 byte de cada
deuda (meta.ou8), montos uint32 de cada deuda y columnas uint32 extra del cliente (meta.cu32).
"""
import argparse
import ast
import base64
import gzip
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = AQUI            # db_config.py y cartera_config.py viven en esta misma carpeta
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

VERSION = "1.0"           # formato de datos\<CARTERA>.json: si cambia, las bases se rehacen solas
DATOS = os.path.join(AQUI, "datos")
SEED = 0x1A2B3C           # semilla de la clave del DOC; la página usa la misma
M48 = 1 << 48
TC = 3.5                  # convención EMPRESA para pasar dólares a soles (20-empresa-datos.md)
ARCHIVO_DIA = "telefono_manejo_scoring_tel.csv"
DIAS_VIGENCIA = 15        # una cartera sale en la página si su última carpeta del día tiene 15 días o menos
LOTE = 250_000            # filas por lote al leer el archivo del día (Cartera_C: millones)
ESPERA_ESTABLE = 120      # segundos sin cambios antes de usar un archivo del día nuevo (el pipeline puede estar escribiéndolo)
CATALOGO_XLSX = ("OTROS", "Código de Tipificación Prejudicial 2019 V 3.0.2.xlsx")   # dentro de EMPRESA_DATA_ROOT
CATALOGO_JSON = os.path.join(AQUI, "catalogo_tipificacion.json")                      # copia de respaldo
ETIQUETAS = {"CARTERA_B": "CARTERA_B - Castigo", "CARTERA_C": "Cartera_C Masiva", "CARTERA_B_ACTIVA": "CARTERA_B - Activa",
             "CARTERA_H": "Cartera_H"}

# Columnas del archivo del día que usa la página (las demás no se leen)
COLS = ["idObligacion", "Doc_Cartera", "Operador_id", "producto", "moneda", "desc_campania", "monto_campania",
        "TotalDeuda", "anio_castigo", "MejorCodigo", "FechaUltimaGestion", "NroGestiones", "Tipo_InicioGestion",
        "Sueldo", "campana_id", "idCartera", "Cartera", "Mes", "p_negociacion", "valor_negociacion",
        "En_Seguimiento", "Cuadrante_Cobranza", "Cuadrante_Motivo", "NUEVO"]
OBLIGATORIAS = ["idObligacion", "Doc_Cartera", "campana_id", "Cuadrante_Cobranza"]

# Una fila por obligación de la campaña, sin JOIN a obligacioncartera (TAREA-041). Solo lectura.
SQL_OBLIGACIONES = """
    SELECT o.idObligacion, d.documento, o.moneda, o.monto_campania, o.deuda_total
    FROM obligacion o
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    WHERE o.campana_id = :campana
      AND o.eliminado  = 0
      AND o.activo     = 1
"""

MOTIVOS = ["seg", "top", "p2", "p3", "p4", "sin", "nd"]


def _aviso(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ----------------------------------------------------------------------------- configuración
def config():
    """cartera_config (CARTERAS, CUADRANTES, DATA_ROOT). Necesita EMPRESA_DATA_ROOT, igual que el pipeline."""
    import cartera_config
    return cartera_config


def p1_max_del_motor():
    """Tope de P1 por cartera (P1_MAX_CUENTAS del motor), leído del texto del script para no importar el motor."""
    ruta = os.path.join(SCRIPTS, "00_motor_priorizacion.py")
    try:
        txt = open(ruta, encoding="utf-8").read()
        m = re.search(r"^P1_MAX_CUENTAS\s*=\s*(\{[^}]*\})", txt, re.M)
        return {str(k).upper(): int(v) for k, v in ast.literal_eval(m.group(1)).items()} if m else {}
    except Exception:  # noqa: BLE001 — sin tope conocido la página explica el 20 %
        return {}


# ----------------------------------------------------------------------------- carpeta del día
_PATRON = re.compile(r"^Estrategia (\d{1,2})-(\d{1,2})\b")


def carpeta_del_dia(dir_cartera, hoy=None):
    """(fecha, ruta) de la carpeta 'Estrategia DD-MM (...)' más reciente que ya tenga el archivo del día."""
    hoy = hoy or date.today()
    if not os.path.isdir(dir_cartera):
        return None
    candidatas = []
    for root, dirs, _ in os.walk(dir_cartera):
        dirs[:] = [sub for sub in dirs if not sub.startswith("_")]
        nombre = os.path.basename(root)
        m = _PATRON.match(nombre)
        if m:
            dirs.clear()  # no descender dentro de la carpeta Estrategia
            archivo = os.path.join(root, ARCHIVO_DIA)
            if not os.path.isfile(archivo):
                continue
            dia, mes = int(m.group(1)), int(m.group(2))
            try:
                f = date(hoy.year, mes, dia)
            except ValueError:
                continue
            if f > hoy + timedelta(days=1):          # carpeta de diciembre vista en enero
                f = date(hoy.year - 1, mes, dia)
            candidatas.append((f, os.path.getmtime(archivo), root))
    if not candidatas:
        return None
    f, _, ruta = max(candidatas)
    return f, ruta


def carteras(cc=None, hoy=None):
    """Carteras que salen en la página: con motor y con carpeta del día de los últimos DIAS_VIGENCIA días."""
    cc = cc or config()
    hoy = hoy or date.today()
    out = []
    for nombre, cfg in cc.CARTERAS.items():
        if cfg.get("excluir_motor"):             # sin prioridades del motor (CARTERA_B Activa)
            continue
        c = carpeta_del_dia(cfg["dir"], hoy)
        if c and (hoy - c[0]).days <= DIAS_VIGENCIA:
            out.append(nombre)
    return out


def _mtime(ruta):
    return round(os.path.getmtime(ruta), 3) if os.path.isfile(ruta) else None


def firma(cfg, hoy=None):
    """Lo que, si cambia, obliga a rehacer la base: el archivo del día, Alarmas.csv, Pagos.csv y el formato."""
    c = carpeta_del_dia(cfg["dir"], hoy)
    if not c:
        return None
    archivo = os.path.join(c[1], ARCHIVO_DIA)
    return {"version": VERSION, "carpeta": os.path.basename(c[1]), "archivo_tam": os.path.getsize(archivo),
            "archivo_mtime": _mtime(archivo), "alarmas_mtime": _mtime(os.path.join(c[1], "Alarmas.csv")),
            "pagos_mtime": _mtime(os.path.join(c[1], "Pagos.csv"))}


def ruta_datos(nombre):
    return os.path.join(DATOS, f"{nombre}.json")


def meta_guardada(nombre):
    """meta de datos\\<CARTERA>.json, o None si no existe o no se puede leer."""
    ruta = ruta_datos(nombre)
    if not os.path.isfile(ruta):
        return None
    try:
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh).get("meta")
    except Exception:  # noqa: BLE001 — archivo a medio escribir o dañado: se rehace
        return None


def necesita_actualizar(nombre, cc=None):
    """True si la carpeta del día, Alarmas.csv o Pagos.csv cambiaron desde la última base (y el archivo del día
    ya lleva ESPERA_ESTABLE segundos sin cambios)."""
    cc = cc or config()
    f = firma(cc.CARTERAS[nombre])
    if f is None or time.time() - (f["archivo_mtime"] or 0) < ESPERA_ESTABLE:
        return False
    m = meta_guardada(nombre)
    return m is None or m.get("firma") != f


# ----------------------------------------------------------------------------- normalización
def norm_doc(v):
    """Un DNI es texto: se limpia y se reponen los ceros perdidos (8 dígitos). Nunca se recortan ceros."""
    s = re.sub(r"\.0$", "", str(v).strip())
    return s.zfill(8) if re.fullmatch(r"\d{1,7}", s) else s


def _imul(a, b):
    return (a * b) & 0xFFFFFFFF


def cyrb53(s, seed=0):
    """Hash cyrb53, idéntico al de la página (la página codifica los DOC del archivo de estrategia igual)."""
    h1 = (0xDEADBEEF ^ seed) & 0xFFFFFFFF
    h2 = (0x41C6CE57 ^ seed) & 0xFFFFFFFF
    for ch in s:
        c = ord(ch)
        h1 = _imul(h1 ^ c, 2654435761)
        h2 = _imul(h2 ^ c, 1597334677)
    h1 = _imul(h1 ^ (h1 >> 16), 2246822507)
    h1 ^= _imul(h2 ^ (h2 >> 13), 3266489909)
    h1 &= 0xFFFFFFFF
    h2 = _imul(h2 ^ (h2 >> 16), 2246822507)
    h2 ^= _imul(h1 ^ (h1 >> 13), 3266489909)
    h2 &= 0xFFFFFFFF
    return 4294967296 * (2097151 & h2) + h1


def k48(doc):
    return cyrb53(norm_doc(doc), SEED) % M48


def sueldo_rango(v):
    try:
        v = float(str(v).replace(",", "."))
    except Exception:  # noqa: BLE001
        return "0.- [Sin dato / 0]"
    if not np.isfinite(v) or v <= 0:
        return "0.- [Sin dato / 0]"
    for lim, lab in [(1000, "1.- [1 - 1000]"), (2000, "2.- [1001 - 2000]"), (3000, "3.- [2001 - 3000]"),
                     (5000, "4.- [3001 - 5000]"), (8000, "5.- [5001 - 8000]")]:
        if v <= lim:
            return lab
    return "6.- [+8000]"


def fix_txt(s):
    s = str(s).strip()
    s = re.sub(r"(?i)cr\?dito", lambda m: "Crédito" if m.group(0)[0] == "C" else "crédito", s)
    return s.replace("CR»DITO", "CREDITO")


def producto(p):
    """Familia del producto (lo que va antes de ' - '): Cartera_C trae 'Crédito - ...'; CARTERA_B, el nombre solo."""
    p = fix_txt(p)
    if " -/- " in p:
        return "Varios productos"
    if p in ("", "NoDefinido", "No definido"):
        return "No definido"
    f0 = p.split(" - ")[0].strip()
    return {"Credito": "Crédito", "NoDefinido": "No definido"}.get(f0, f0)


def desc_norm(s):
    s = str(s).strip()
    if not s:
        return "Sin dato"
    low = s.lower().replace("_", " ")
    if low == "al instante":
        return "Al instante"
    if low.startswith("al instante") and "grati" in low:
        return "Al instante (Grati)"
    return s


def moneda(s):
    """'S' soles o 'D' dólares (lo que empiece con D, USD o $ es dólar)."""
    m = s.astype(str).str.strip().str.upper()
    return np.where(m.str.startswith("D") | m.str.startswith("USD") | m.str.startswith("$"), "D", "S")


def motivo(s):
    """Cuadrante_Motivo del motor -> código corto (la página trae la explicación de cada uno)."""
    s = str(s).strip().lower()
    if s.startswith("en seguimiento"):
        return "seg"
    if s.startswith("valor de negociacion alto"):
        return "top"
    if s.startswith("valor medio-alto"):
        return "p2"
    if s.startswith("valor medio"):
        return "p3"
    if s.startswith("valor bajo"):
        return "p4"
    if s.startswith("sin valor"):
        return "sin"
    return "nd"


def cuadrante(s, nombres):
    """'Prioridad N: ...' con el nombre vigente de cartera_config.CUADRANTES (P4 se llamaba 'No Contactar')."""
    m = re.search(r"^\s*(?:prioridad\s*|p)(\d)", str(s), re.I)   # TAREA-083: "P1" o "Prioridad 1: ..."
    if m and f"P{m.group(1)}" in nombres:
        return nombres[f"P{m.group(1)}"]
    s = str(s).strip()
    return s or "Sin cuadrante"


num = lambda s: pd.to_numeric(s, errors="coerce").fillna(0.0)  # noqa: E731
anio = lambda s: pd.to_numeric(s, errors="coerce").fillna(0).astype(int)  # noqa: E731


# ----------------------------------------------------------------------------- lectura
def leer_dia(archivo, aviso=_aviso):
    """Una fila por (Doc_Cartera, idObligacion) del archivo del día, en el orden del archivo."""
    cab = list(pd.read_csv(archivo, nrows=0, encoding="utf-8-sig").columns)
    faltan = [c for c in OBLIGATORIAS if c not in cab]
    if faltan:
        raise ValueError(f"{os.path.basename(archivo)} no trae {', '.join(faltan)}: el pipeline no terminó "
                         f"o el motor no corrió en esa carpeta.")
    usar = [c for c in COLS if c in cab]
    partes, n, t0 = [], 0, time.time()
    for lote in pd.read_csv(archivo, usecols=usar, dtype=str, encoding="utf-8-sig", keep_default_na=False,
                            chunksize=LOTE):
        n += len(lote)
        partes.append(lote.drop_duplicates(["Doc_Cartera", "idObligacion"]))
        aviso(f"Leyendo {os.path.basename(archivo)}: {n:,} filas ({time.time() - t0:.0f} s)")
    df = pd.concat(partes, ignore_index=True).drop_duplicates(["Doc_Cartera", "idObligacion"])
    for c in COLS:
        if c not in df.columns:
            df[c] = ""
    return df.reset_index(drop=True), n, "NUEVO" in cab


def leer_docs(ruta, col):
    """Documentos de Alarmas.csv / Pagos.csv (vacío si no existe)."""
    if not os.path.isfile(ruta):
        return set()
    df = pd.read_csv(ruta, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    cols = {c.strip().lower(): c for c in df.columns}
    if col.lower() not in cols or not len(df):
        return set()
    return set(df[cols[col.lower()]].map(norm_doc))


def leer_catalogo(cc=None):
    """Catálogo oficial de tipificación: código -> [tipificación, contactabilidad, análisis, tipo de contacto]."""
    try:
        root = (cc or config()).DATA_ROOT
        xlsx = os.path.join(root, *CATALOGO_XLSX)
        if os.path.isfile(xlsx):
            cat = pd.read_excel(xlsx, sheet_name="Codigos de Tipificación", header=0, dtype=str).dropna(how="all")
            cat.columns = [str(c).strip() for c in cat.columns]
            c0 = cat.columns[0]
            cat = cat[cat[c0].str.fullmatch(r"\d{4}", na=False)]
            out = {r[c0]: [str(r["Tipificación"]).strip(), str(r["Contactabilidad"]).strip(),
                           str(r["Análisis Tipo de deudor según Resultado"]).strip(), str(r["Tipo Contacto"]).strip()]
                   for _, r in cat.iterrows()}
            if out:
                return out, "xlsx"
    except Exception:  # noqa: BLE001 — se usa la copia guardada junto a este script
        pass
    with open(CATALOGO_JSON, encoding="utf-8") as fh:
        return json.load(fh)["codigos"], "json"


def consultar_bd(campana, aviso=_aviso):
    """Obligaciones de la campaña en la BD (solo SELECT). Devuelve un DataFrame con idObligacion como texto."""
    from sqlalchemy import text
    from db_config import get_engine
    t0 = time.time()
    aviso(f"Consultando la BD (campaña {campana})…")
    eng = get_engine(pool_pre_ping=True, connect_args={"connect_timeout": 10})
    try:
        with eng.connect() as conn:
            bd = pd.read_sql(text(SQL_OBLIGACIONES), conn, params={"campana": int(campana)})
    finally:
        eng.dispose()
    bd["idObligacion"] = bd["idObligacion"].astype("int64").astype(str)
    bd["documento"] = bd["documento"].map(norm_doc)
    aviso(f"BD: {len(bd):,} obligaciones de {bd['documento'].nunique():,} clientes ({time.time() - t0:.1f} s)")
    return bd


def estado_bd():
    """Prueba la conexión con un SELECT 1 (no lee datos). La usa el indicador de la página."""
    t0 = time.time()
    try:
        from sqlalchemy import text
        from db_config import get_engine
        eng = get_engine(pool_pre_ping=True, connect_args={"connect_timeout": 6})
        try:
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
        finally:
            eng.dispose()
        return {"conectado": True, "ms": int((time.time() - t0) * 1000), "error": None}
    except Exception as e:  # noqa: BLE001 — se informa en pantalla
        msg = str(getattr(e, "orig", None) or e).split("\n")[0].strip()
        return {"conectado": False, "ms": None, "error": msg[:200] or type(e).__name__}


# ----------------------------------------------------------------------------- armado
def de_obligaciones(ob):
    """Campos del cliente que salen de sus deudas: producto y descuento de la de mayor deuda, castigo más antiguo,
    monedas, sumas y cantidad."""
    o = ob.sort_values(["doc", "dt"], ascending=[True, False])
    g = o.groupby("doc", sort=False)
    f0 = g.first()
    ca = o[o.ca > 0].groupby("doc").ca.min()
    mon = pd.Series(np.where(g.mo.nunique() > 1, "S+D", f0.mo), index=f0.index)
    out = pd.DataFrame({"pr": f0.pr, "de": f0.de, "mo": mon, "dt": g.dt.sum(), "mt": g.mt.sum(), "no": g.size()})
    out["ca"] = ca.reindex(out.index).fillna(0).astype(int)
    return out


def encode(cl, ob, codes, meta):
    """Binario columnar comprimido (ver el docstring del módulo)."""
    cl = cl.reset_index(drop=True).copy()
    cl["k"] = cl.doc.map(k48)
    if not cl.k.is_unique:
        raise ValueError("dos DOC distintos dieron la misma clave de 48 bits")
    pos = pd.Series(np.arange(len(cl)), index=cl.doc)
    ob = ob.copy()
    ob["pos"] = ob.doc.map(pos)
    if ob.pos.isna().any():
        raise ValueError("hay deudas sin cliente")
    ob = ob.sort_values(["pos", "dt"], ascending=[True, False], kind="mergesort").reset_index(drop=True)
    cnt = ob.groupby("pos").size().reindex(range(len(cl))).fillna(0).astype(int)
    if not (cnt.values == cl.no.values).all():
        raise ValueError("no coincide el número de deudas por cliente")
    if cl.no.max() > 255:
        raise ValueError("un cliente tiene más de 255 deudas: el formato guarda la cantidad en 1 byte")
    n, m = len(cl), len(ob)
    dic = {}

    def col_u8(df, name, key, order=None):
        vals = order if order is not None else sorted(df[name].unique().tolist())
        if len(vals) > 255:
            raise ValueError(f"{name}: {len(vals)} valores distintos (máximo 255)")
        dic[key] = vals
        mp = {v: i for i, v in enumerate(vals)}
        return df[name].map(mp).astype(np.uint8).to_numpy()

    u8 = {"cu": col_u8(cl, "cu", "cu")}
    des = pd.concat([cl.de, ob.de]).value_counts().index.tolist()
    u8["de"] = col_u8(cl, "de", "de", des)
    prs = pd.concat([cl.pr, ob.pr]).value_counts().index.tolist()
    u8["pr"] = col_u8(cl, "pr", "pr", prs)
    u8["op"] = col_u8(cl, "op", "op", sorted(cl.op.unique(), key=lambda s: (len(s), s)))
    u8["ti"] = col_u8(cl, "ti", "ti", cl.ti.value_counts().index.tolist())
    u8["su"] = col_u8(cl, "su", "su")
    mons = [x for x in ["S", "D", "S+D"] if x in set(cl.mo) | set(ob.mo)]
    u8["mo"] = col_u8(cl, "mo", "mo", mons)
    u8["nu"] = col_u8(cl, "nu", "nu", [v for v in ["SI", "NO", ""] if v in set(cl.nu)] or [""])
    fechas = sorted(v for v in cl.fu.unique() if v)[-254:]
    dic["fu"] = fechas
    idx_f = {v: i + 1 for i, v in enumerate(fechas)}
    u8["fu"] = np.array([idx_f.get(v, 0) for v in cl.fu], dtype=np.uint8)
    u8["fl"] = (cl.sg.astype(int).to_numpy() | (cl.al.astype(int).to_numpy() * 2)
                | (cl.pa.astype(int).to_numpy() * 4)).astype(np.uint8)
    u8["no"] = cl.no.astype(np.uint8).to_numpy()
    u8["ng"] = cl.ng.clip(0, 255).astype(np.uint8).to_numpy()
    yr = lambda s: s.map(lambda y: 0 if not y else int(y) - 1900).clip(0, 255).astype(np.uint8).to_numpy()  # noqa: E731
    u8["ca"] = yr(cl.ca)
    cidx = {c: i for i, c in enumerate(codes)}
    u8["mc"] = cl.mc.map(lambda c: cidx.get(str(c), 255)).astype(np.uint8).to_numpy()
    u8["mv"] = col_u8(cl, "mv", "mv", [x for x in MOTIVOS if x in set(cl.mv)])
    U8 = ["cu", "de", "pr", "op", "ti", "su", "mo", "nu", "fu", "fl", "no", "ng", "ca", "mc", "mv"]
    ou8 = {"pr": ob.pr.map({v: i for i, v in enumerate(dic["pr"])}).astype(np.uint8).to_numpy(),
           "mo": ob.mo.map({v: i for i, v in enumerate(dic["mo"])}).astype(np.uint8).to_numpy(),
           "ca": yr(ob.ca),
           "de": ob.de.map({v: i for i, v in enumerate(dic["de"])}).astype(np.uint8).to_numpy()}
    OU8 = ["pr", "mo", "ca", "de"]
    CU32 = ["pn", "pu"]
    u32 = lambda s: np.asarray(s, dtype=np.float64).clip(0, 4294967295).astype("<u4").tobytes()  # noqa: E731
    buf = bytearray()
    kk = cl.k.to_numpy(dtype=np.uint64)
    keyb = np.zeros((n, 6), dtype=np.uint8)
    for j in range(6):
        keyb[:, j] = ((kk >> np.uint64(8 * j)) & np.uint64(255)).astype(np.uint8)
    buf += keyb.tobytes()
    for c in U8:
        buf += u8[c].tobytes()
    buf += u32(cl.dt)
    buf += u32(cl.mt)
    for c in OU8:
        buf += ou8[c].tobytes()
    buf += u32(ob.dt)
    buf += u32(ob.mt)
    for c in CU32:
        buf += u32(cl[c])
    z = base64.b64encode(gzip.compress(bytes(buf), 6)).decode()
    meta = dict(meta, n=n, nOb=m, u8=U8, ou8=OU8, cu32=CU32, seed=SEED, tc=TC)
    return {"meta": meta, "dic": dic, "z": z}


def construir(nombre, cc=None, usar_bd=True, aviso=_aviso):
    """Arma y guarda datos\\<nombre>.json. Devuelve su meta."""
    t0 = time.time()
    cc = cc or config()
    cfg = cc.CARTERAS[nombre]
    c = carpeta_del_dia(cfg["dir"])
    if not c:
        raise FileNotFoundError(f"{nombre}: no hay carpeta 'Estrategia DD-MM' con {ARCHIVO_DIA} en {cfg['dir']}")
    fecha, carpeta = c
    archivo = os.path.join(carpeta, ARCHIVO_DIA)
    fir = firma(cfg)
    aviso(f"Carpeta {os.path.basename(carpeta)}")
    df, filas, hay_nuevo = leer_dia(archivo, aviso)

    df["doc"] = df.Doc_Cartera.map(norm_doc)
    df = df[df.doc != ""]
    campana = df.campana_id.replace("", np.nan).dropna().mode()
    campana = str(campana.iloc[0]).split(".")[0] if len(campana) else ""

    # montos: BD (una vez por obligación) o, si no responde, el archivo
    montos, nota, n_bd, nob_bd, sin_bd = "archivo", "", None, None, 0
    mon, dt0, mt0 = moneda(df.moneda), num(df.TotalDeuda), num(df.monto_campania)
    if usar_bd and campana:
        try:
            bd = consultar_bd(campana, aviso).drop_duplicates("idObligacion").set_index("idObligacion")
            n_bd, nob_bd = int(bd.documento.nunique()), int(len(bd))
            j = bd.reindex(df.idObligacion.astype(str).str.split(".").str[0])
            en_bd = j.deuda_total.notna().to_numpy()
            sin_bd = int((~en_bd).sum())
            mon = np.where(en_bd, moneda(j.moneda.fillna("")), mon)
            dt0 = np.where(en_bd, pd.to_numeric(j.deuda_total, errors="coerce").fillna(0).to_numpy(), dt0)
            mt0 = np.where(en_bd, pd.to_numeric(j.monto_campania, errors="coerce").fillna(0).to_numpy(), mt0)
            montos = "bd"
            if sin_bd:
                nota = (f"{sin_bd:,} obligaciones del archivo ya no están activas en la BD; para ellas se usan los "
                        f"montos del archivo." if sin_bd > 1 else
                        "1 obligación del archivo ya no está activa en la BD; para ella se usan los montos del archivo.")
        except Exception as e:  # noqa: BLE001 — la página se arma igual, con los montos del archivo
            msg = str(getattr(e, "orig", None) or e).split("\n")[0][:200]
            aviso(f"[Aviso] la BD no respondió ({msg}); se usan los montos del archivo")
            nota = f"La BD no respondió al armar esta base ({msg}): los montos son los del archivo del pipeline."
    elif usar_bd:
        nota = "El archivo no trae campana_id: los montos son los del archivo del pipeline."
    fx = np.where(mon == "D", TC, 1.0)

    ob = pd.DataFrame({"doc": df.doc.values, "pr": df.producto.map(producto).values, "mo": mon,
                       "ca": anio(df.anio_castigo).values, "de": df.desc_campania.map(desc_norm).values,
                       "dt": np.round(np.asarray(dt0, dtype=float) * fx), "mt": np.round(np.asarray(mt0, dtype=float) * fx)})

    al = leer_docs(os.path.join(carpeta, "Alarmas.csv"), "Documento")
    pg = leer_docs(os.path.join(carpeta, "Pagos.csv"), "documento")
    f0 = df.drop_duplicates("doc").set_index("doc")
    pn = num(f0.p_negociacion)
    vn = num(f0.valor_negociacion)
    cli = pd.DataFrame({
        "doc": f0.index,
        "cu": f0.Cuadrante_Cobranza.map({v: cuadrante(v, cc.CUADRANTES) for v in f0.Cuadrante_Cobranza.unique()}).values,
        "op": f0.Operador_id.str.strip().replace("", "—").values,
        "ti": f0.Tipo_InicioGestion.str.strip().str.upper().replace("", "SIN DATO").values,
        "ng": num(f0.NroGestiones).astype(int).values,
        "fu": f0.FechaUltimaGestion.str[:10].values,
        "mc": pd.to_numeric(f0.MejorCodigo, errors="coerce").fillna(1157).astype(int).values,
        "su": f0.Sueldo.map(sueldo_rango).values,
        "nu": f0.NUEVO.str.strip().str.upper().values if hay_nuevo else "",
        "sg": num(f0.En_Seguimiento).astype(int).values,
        "mv": f0.Cuadrante_Motivo.map({v: motivo(v) for v in f0.Cuadrante_Motivo.unique()}).values,
        "al": f0.index.isin(list(al)).astype(int),
        "pa": f0.index.isin(list(pg)).astype(int),
        # probabilidad de negociar (partes por millón) y puesto por valor de negociación, como ordena el motor
        "pn": np.round(pn.values * 1e6),
        "pu": vn.rank(ascending=False, method="first").astype(int).values,
    })
    d = de_obligaciones(ob)
    cl = cli.set_index("doc").join(d, how="inner").reset_index()
    if len(cl) != len(cli):
        raise ValueError("no cuadran los clientes con sus deudas")

    codes_cat, fuente_cat = leer_catalogo(cc)
    codes = sorted(codes_cat, key=int)
    hora = datetime.fromtimestamp(os.path.getmtime(archivo)).strftime("%H:%M")
    p1 = p1_max_del_motor().get(nombre.upper())
    cartera = (df.Cartera.replace("", np.nan).dropna().mode().iloc[0] if df.Cartera.str.len().gt(0).any()
               else nombre)
    meta = dict(
        clave=nombre, cartera=str(cartera).strip(), etiqueta=ETIQUETAS.get(nombre, str(cartera).strip().title()),
        idCartera=str(cfg.get("id_cartera", "")), campana=campana,
        mes=str(df.Mes.replace("", np.nan).dropna().mode().iloc[0]) if df.Mes.str.len().gt(0).any() else "",
        fuente=ARCHIVO_DIA, carpeta=os.path.basename(carpeta), corte=fecha.isoformat(), hora=hora,
        filas=filas, deudaOk=True, hasNuevo=bool(hay_nuevo and (cl.nu != "").any()),
        nBD=n_bd, nObBD=nob_bd, montos=montos, sinBD=sin_bd, p1Max=p1, nota=nota,
        notaPie=("Deuda y monto de campaña de cada obligación tomados de la BD (tabla obligacion, una vez por "
                 "obligación) al armar esta base." if montos == "bd" else
                 "Deuda y monto de campaña tomados del archivo del pipeline."),
        catalogo=fuente_cat, firma=fir, construido=datetime.now().isoformat(timespec="seconds"),
        segundos=None, version=VERSION)
    out = encode(cl, ob, codes, meta)
    out["meta"]["segundos"] = round(time.time() - t0, 1)
    out["catalogo"] = codes_cat
    out["codes"] = codes
    guardar(nombre, out)
    aviso(f"Lista: {len(cl):,} clientes, {len(ob):,} deudas, montos de {'la BD' if montos == 'bd' else 'el archivo'} "
          f"({out['meta']['segundos']} s)")
    return out["meta"]


def guardar(nombre, data):
    """Escribe datos\\<nombre>.json de forma atómica (archivo temporal + reemplazo)."""
    os.makedirs(DATOS, exist_ok=True)
    ruta = ruta_datos(nombre)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    for intento in range(10):                    # en Windows el reemplazo falla si alguien lo está leyendo
        try:
            os.replace(tmp, ruta)
            return
        except PermissionError:
            time.sleep(0.5 * (intento + 1))
    os.replace(tmp, ruta)


# ----------------------------------------------------------------------------- consola
def main(argv=None):
    ap = argparse.ArgumentParser(description="Arma las bases de la página de Composición.")
    ap.add_argument("--cartera", help="solo esta cartera (CARTERA_B, CARTERA_C, ...)")
    ap.add_argument("--forzar", action="store_true", help="rehacer aunque no haya datos nuevos")
    ap.add_argument("--sin-bd", action="store_true", help="no consultar la BD (montos del archivo)")
    a = ap.parse_args(argv)
    cc = config()
    nombres = [a.cartera.upper()] if a.cartera else carteras(cc)
    if not nombres:
        _aviso("No hay carteras con carpeta del día reciente.")
        return 1
    errores = 0
    for nombre in nombres:
        if nombre not in cc.CARTERAS:
            _aviso(f"[Error] {nombre} no está en cartera_config.CARTERAS")
            errores += 1
            continue
        if not a.forzar and not necesita_actualizar(nombre, cc):
            _aviso(f"{nombre}: sin cambios desde la última vez (usa --forzar para rehacerla)")
            continue
        try:
            construir(nombre, cc, usar_bd=not a.sin_bd, aviso=lambda m, n=nombre: _aviso(f"{n}: {m}"))
        except Exception as e:  # noqa: BLE001
            _aviso(f"[Error] {nombre}: {e}")
            errores += 1
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
