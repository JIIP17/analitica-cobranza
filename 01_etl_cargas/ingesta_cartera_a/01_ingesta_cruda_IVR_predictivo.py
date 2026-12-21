# -*- coding: utf-8 -*-
"""
01_ingesta_cruda.py
───────────────────────────────────────────────────────────────────────────────
INGESTA DE CAPA CRUDA — Proyecto Score Cartera_A

Lee los CSV diarios que descarga el analista de las plataformas del proveedor
(PREDICTIVO e IVR), los valida, deduplica y escribe una CAPA CRUDA en parquet
particionada por canal/año/mes.

QUE HACE Y QUE NO HACE
  SI  → lee, valida, agrega metadatos de trazabilidad, deduplica, escribe.
  NO  → no mapea estados, no normaliza códigos, no cruza con la BD,
        no resume por cliente, no filtra filas.

  Cualquier transformación va en los scripts posteriores (02_features_tel.py,
  03_features_cli.py). La capa cruda es la fuente de verdad y se conserva
  UNA FILA POR LLAMADA, sin agregar.

NO REEMPLAZA a "Reporte_de_gestiones_-_GENERAL.py". Ese script sigue generando
el entregable del cliente. Este corre en paralelo sobre los mismos archivos y
alimenta el modelo interno.

USO
  Ingesta mensual normal (lee todo lo que haya en las carpetas):
      python 01_ingesta_cruda.py

  Backfill histórico (mismo comando; es idempotente, no duplica):
      python 01_ingesta_cruda.py

  Solo validar sin escribir nada:
      python 01_ingesta_cruda.py --dry-run

  Procesar un solo canal:
      python 01_ingesta_cruda.py --canal PREDICTIVO

REQUISITOS
      pip install pandas pyarrow
───────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from datetime import datetime
from io import StringIO
from pathlib import Path

import pandas as pd

# ═══════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN — lo único que se edita normalmente
# ═══════════════════════════════════════════════════════════════════════════

BASE = Path(r"C:\Users\usuario\OneDrive - EMPRESA_SAC\Escritorio\Area de datos\P1 - Análisis de datos cartera")

RUTAS_ENTRADA = {
    "PREDICTIVO": BASE / "Carpeta Predictivo",
    "IVR":        BASE / "Carpeta de IVR",
}

# Salida de la capa cruda. Puede ser local o en OneDrive si el equipo la necesita.
RUTA_SALIDA = BASE / "_CAPA_CRUDA"

# Busca archivos en subcarpetas además de la carpeta raíz.
# True  → recorre recursivamente (sirve si hay subcarpetas por mes)
# False → solo archivos sueltos en la carpeta
BUSQUEDA_RECURSIVA = True

EXTENSIONES = (".csv", ".xlsx")


# ═══════════════════════════════════════════════════════════════════════════
# ESQUEMAS POR CANAL
# ═══════════════════════════════════════════════════════════════════════════
# 'columnas_esperadas' cumple DOS funciones: detectar cuál fila del archivo es
# el encabezado real, y validar que el proveedor no cambió el formato.
# No se filtra nada: se conservan todas las columnas que vengan.
#
# 'llave' son las columnas que forman la huella única de cada llamada.
#   - PREDICTIVO: Uniqueid es único al 100% en los archivos revisados.
#   - IVR: 'Codigo-identificador' NO es único (se encontró colisión real en la
#     muestra del 10/08), por eso la llave es compuesta.

ESQUEMAS = {
    "PREDICTIVO": {
        "columnas_esperadas": [
            "Telefono", "Estado", "Anexo", "Agente", "Fecha", "Duracion",
            "Timbrado", "Intento", "bloqueo", "Uniqueid", "Codigo ISUP",
            "Definicion ISUP", "DOC", "Cliente", "idTelefono", "CAMPANA_ID",
        ],
        # Uniqueid NO se usa como llave: no es confiable entre archivos/días.
        # idTelefono + Telefono + Fecha + Intento identifica la llamada sin él
        # (verificado: N distintos sobre N filas).
        "llave": ["idTelefono", "Telefono", "Fecha", "Intento"],
        "llave_carga": ["idTelefono", "Telefono", "CAMPANA_ID"],
        "col_intento": "Intento",
        "cols_resultado": ["Estado", "Codigo ISUP"],
        "col_fecha": "Fecha",               # "2026-08-04 17:57:14"
        "formato_fecha": "%Y-%m-%d %H:%M:%S",
        "col_hora": None,
    },
    "IVR": {
        "columnas_esperadas": [
            "ID-Campana", "Nombre campana", "Numero marcado", "Digito marcado",
            "Codigo cliente", "Nombre cliente", "Campo 1", "Campo 2",
            "Segundos hablados", "Estado", "Codigo ISDN", "Destino",
            "Fecha de inicio", "Hora de inicio", "Codigo-identificador",
        ],
        # IVR no tiene 'Intento'; Codigo-identificador tampoco es único
        # (colisión real en la muestra del 10/08), por eso la llave es compuesta.
        "llave": ["Numero marcado", "Fecha de inicio", "Hora de inicio",
                  "Codigo-identificador"],
        "llave_carga": ["Numero marcado", "Codigo cliente", "ID-Campana"],
        "col_intento": None,
        "cols_resultado": ["Estado", "Codigo ISDN"],
        "col_fecha": "Fecha de inicio",     # "10/08/2026"
        "formato_fecha": "%d/%m/%Y",
        "col_hora": "Hora de inicio",       # "10:19:16"
    },
}

# Fecha embebida en el nombre del archivo: _20260804_ / -20260810_
PATRON_FECHA_ARCHIVO = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")


# ═══════════════════════════════════════════════════════════════════════════
# UTILIDADES
# ═══════════════════════════════════════════════════════════════════════════

def sep(titulo: str = "", char: str = "─") -> None:
    if titulo:
        print(f"\n{char * 4} {titulo} {char * max(0, 66 - len(titulo))}")
    else:
        print(char * 72)


def _normaliza_nombre(s: str) -> str:
    """Normaliza un nombre de columna para comparar sin importar tildes/espacios."""
    s = str(s).strip().strip('"').lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u")):
        s = s.replace(a, b)
    return re.sub(r"[\s_\-]+", "", s)


def detectar_fila_encabezado(lineas: list[str], columnas_esperadas: list[str],
                             max_escaneo: int = 15) -> int:
    """
    Busca cuál de las primeras líneas es el encabezado real, comparando contra
    las columnas esperadas del canal.

    Esto reemplaza el salto de filas a ciegas: algunos archivos del proveedor
    traen una fila vacía antes del encabezado y otros no. Asumir la posición
    hacía que en los archivos sin fila vacía se perdiera el encabezado real y
    la primera llamada se convirtiera en nombres de columna.
    """
    esperadas = {_normaliza_nombre(c) for c in columnas_esperadas}
    mejor_idx, mejor_puntaje = None, 0

    for i, ln in enumerate(lineas[:max_escaneo]):
        s = ln.rstrip("\n\r")
        if not s.strip().replace('"', "").replace(",", "").replace(";", ""):
            continue  # línea vacía o solo separadores
        sep_csv = "\t" if "\t" in s else (";" if s.count(";") > s.count(",") else ",")
        campos = [_normaliza_nombre(c) for c in s.split(sep_csv)]
        puntaje = len(esperadas & set(campos))
        if puntaje > mejor_puntaje:
            mejor_idx, mejor_puntaje = i, puntaje

    if mejor_idx is not None and mejor_puntaje >= 2:
        return mejor_idx

    # Respaldo: primera línea con contenido real (no solo separadores)
    for i, ln in enumerate(lineas):
        s = ln.strip().replace('"', "")
        if s and not set(s) <= {",", ";", "|", "\t", " "}:
            return i
    raise ValueError("No se encontró encabezado")


def leer_csv_robusto(ruta: Path, columnas_esperadas: list[str]) -> pd.DataFrame:
    """
    Lectura tolerante a los formatos del proveedor:
      - prueba varias codificaciones
      - DETECTA la fila de encabezado (no la asume por posición)
      - quita comillas envolventes de línea completa
      - detecta separador coma / punto y coma / tab
    Todo se lee como string: el tipado va en los scripts de features.
    """
    lineas: list[str] = []
    for enc in ("utf-8-sig", "utf-8", "latin1"):
        try:
            with open(ruta, "r", encoding=enc, errors="strict") as f:
                lineas = f.readlines()
            break
        except Exception:
            continue
    if not lineas:
        raise ValueError("Archivo vacío o ilegible")

    idx = detectar_fila_encabezado(lineas, columnas_esperadas)

    limpias = []
    for ln in lineas[idx:]:
        s = ln.rstrip("\n\r")
        if s.startswith('"') and s.endswith('"') and s.count('"') == 2:
            s = s[1:-1]
        limpias.append(s)

    cab = limpias[0]
    separador_csv = "\t" if "\t" in cab else (";" if cab.count(";") > cab.count(",") else ",")

    df = pd.read_csv(
        StringIO("\n".join(limpias)),
        sep=separador_csv,
        quotechar='"',
        engine="python",
        header=0,
        keep_default_na=False,
        na_values=[""],
        dtype=str,
    )
    df.columns = df.columns.str.strip().str.replace('"', "", regex=False)
    df = df.loc[:, ~df.columns.str.match(r"^Unnamed")]        # columnas fantasma
    df = df.dropna(how="all")                                  # filas totalmente vacías
    return df


def fecha_desde_nombre(nombre: str) -> str | None:
    """Extrae YYYY-MM-DD del nombre del archivo, si lo trae."""
    m = PATRON_FECHA_ARCHIVO.search(nombre)
    if not m:
        return None
    anio, mes, dia = m.groups()
    try:
        return datetime(int(anio), int(mes), int(dia)).strftime("%Y-%m-%d")
    except ValueError:
        return None


def construir_fecha_llamada(df: pd.DataFrame, esquema: dict) -> pd.Series:
    """Timestamp real de la llamada, a partir del contenido del archivo."""
    col_f, col_h = esquema["col_fecha"], esquema["col_hora"]
    if col_f not in df.columns:
        return pd.Series(pd.NaT, index=df.index)

    if col_h and col_h in df.columns:
        texto = (df[col_f].astype(str).str.strip() + " " +
                 df[col_h].astype(str).str.strip())
        fmt = esquema["formato_fecha"] + " %H:%M:%S"
    else:
        texto = df[col_f].astype(str).str.strip()
        fmt = esquema["formato_fecha"]

    ts = pd.to_datetime(texto, format=fmt, errors="coerce")
    faltantes = ts.isna()
    if faltantes.any():   # respaldo flexible para filas con formato irregular
        ts.loc[faltantes] = pd.to_datetime(
            texto[faltantes], errors="coerce", dayfirst=(col_h is not None)
        )
    return ts


def clasificar_registros(df: pd.DataFrame, esquema: dict) -> pd.Series:
    """
    Distingue tres cosas que en el archivo se ven parecidas pero NO son lo mismo.
    Esta es la distinción que evita reportar datos falsos de contactabilidad:

      LLAMADA                → se marcó y se registró el resultado.
      LLAMADA_SIN_RESULTADO  → se marcó pero el resultado no quedó registrado.
                               Suele pasar con llamadas cortadas al cerrar la
                               campaña (en el archivo del 04/08: N casos, todos
                               a las 18:00).
      CARGA_SIN_MARCAR       → el número estaba CARGADO en la campaña pero NUNCA
                               se marcó. Pasa cuando se cancela la campaña o no
                               alcanza el tiempo del día para recorrer la lista.

    CRITERIO: cuando el canal tiene columna de intento (PREDICTIVO), esa es la
    única señal que decide si se marcó. Intento = 0 o vacío → no se marcó, sin
    importar qué traigan las demás columnas. Es el criterio del operador y el
    más confiable.

    Los canales sin columna de intento (IVR) caen al criterio de respaldo:
    existencia de fecha de llamada.

    CARGA_SIN_MARCAR es el UNIVERSO: dice qué teléfonos estaban disponibles para
    marcar. Sirve como denominador de exposición, pero jamás debe contarse como
    intento — hacerlo haría parecer que un número "no contesta" cuando en
    realidad nunca se le llamó.
    """
    idx = df.index
    col_int = esquema.get("col_intento")

    if col_int and col_int in df.columns:
        intento = pd.to_numeric(df[col_int], errors="coerce").fillna(0)
        marcado = intento > 0
    else:
        # Respaldo para canales sin 'Intento': ¿hay fecha de llamada?
        marcado = pd.Series(False, index=idx)
        if esquema["col_fecha"] in df.columns:
            marcado = (df[esquema["col_fecha"]].notna() &
                       (df[esquema["col_fecha"]].astype(str).str.strip() != ""))

    # ¿Hay resultado registrado?
    con_resultado = pd.Series(False, index=idx)
    for c in esquema.get("cols_resultado", []):
        if c in df.columns:
            con_resultado |= df[c].notna() & (df[c].astype(str).str.strip() != "")

    tipo = pd.Series("CARGA_SIN_MARCAR", index=idx, dtype="object")
    tipo[marcado & ~con_resultado] = "LLAMADA_SIN_RESULTADO"
    tipo[marcado & con_resultado] = "LLAMADA"
    return tipo


def hash_fila(df: pd.DataFrame, esquema: dict, archivo: str,
              tipo: pd.Series, fecha_archivo: str | None) -> tuple[pd.Series, str]:
    """
    Huella única por registro.

    Usa dos llaves distintas según el tipo, porque los registros de carga no
    tienen Uniqueid: si se usara la llave de llamada, TODAS las filas de un
    archivo de carga producirían el mismo hash y el archivo entero se
    colapsaría a una sola fila al deduplicar.

      LLAMADA / LLAMADA_SIN_RESULTADO → esquema['llave']       (Uniqueid, etc.)
      CARGA_SIN_MARCAR                → esquema['llave_carga'] + fecha del archivo
                                        (un teléfono cargado en una campaña un día)
    """
    hashes = pd.Series(index=df.index, dtype="object")
    notas = []

    for nombre_llave, mascara in (
        ("llave",       tipo != "CARGA_SIN_MARCAR"),
        ("llave_carga", tipo == "CARGA_SIN_MARCAR"),
    ):
        if not mascara.any():
            continue

        cols = esquema.get(nombre_llave) or []
        sub = df.loc[mascara]
        presentes = [c for c in cols
                     if c in sub.columns and sub[c].notna().any()]

        if presentes:
            base = sub[presentes].astype(str).agg("|".join, axis=1)
            if nombre_llave == "llave_carga":
                base = base + "|" + str(fecha_archivo or archivo)
            if len(presentes) < len(cols):
                notas.append(f"{nombre_llave} parcial {presentes}")
        else:
            originales = [c for c in sub.columns if not c.startswith("_")]
            base = (sub[originales].astype(str).agg("|".join, axis=1)
                    + "|" + archivo + "|" + sub.index.astype(str))
            notas.append(f"{nombre_llave} ausente → respaldo por fila")

        base = nombre_llave + "|" + base
        hashes.loc[mascara] = base.map(
            lambda s: hashlib.md5(s.encode("utf-8")).hexdigest())

    return hashes, ("; ".join(notas) if notas else "llave")


# ═══════════════════════════════════════════════════════════════════════════
# INGESTA
# ═══════════════════════════════════════════════════════════════════════════

def listar_archivos(carpeta: Path) -> list[Path]:
    if not carpeta.exists():
        raise FileNotFoundError(f"Carpeta no encontrada: {carpeta}")
    patron = "**/*" if BUSQUEDA_RECURSIVA else "*"
    archivos = [p for p in carpeta.glob(patron)
                if p.is_file()
                and p.suffix.lower() in EXTENSIONES
                and not p.name.startswith("~$")]
    return sorted(archivos)


def procesar_archivo(ruta: Path, canal: str, esquema: dict) -> tuple[pd.DataFrame | None, dict]:
    """Lee y valida un archivo. Devuelve (df, diagnóstico)."""
    diag = {
        "archivo": ruta.name,
        "canal": canal,
        "filas": 0,
        "fecha_nombre": fecha_desde_nombre(ruta.name),
        "fecha_min": None,
        "fecha_max": None,
        "cols_faltantes": [],
        "cols_nuevas": [],
        "modo_hash": None,
        "n_llamada": 0,
        "n_sin_resultado": 0,
        "n_carga_sin_marcar": 0,
        "colisiones": 0,
        "fechas_invalidas": 0,
        "error": None,
    }

    try:
        if ruta.suffix.lower() in (".xlsx", ".xls"):
            df = pd.read_excel(ruta, dtype=str, header=None,
                               keep_default_na=False, na_values=[""])
            # mismo criterio que en CSV: detectar el encabezado, no asumirlo
            lineas = [",".join("" if pd.isna(v) else str(v) for v in fila)
                      for fila in df.itertuples(index=False)]
            idx = detectar_fila_encabezado(lineas, esquema["columnas_esperadas"])
            df.columns = [str(c).strip() for c in df.iloc[idx]]
            df = df.iloc[idx + 1:].reset_index(drop=True)
            df = df.loc[:, ~df.columns.str.match(r"^(nan|None|)$")]
        else:
            df = leer_csv_robusto(ruta, esquema["columnas_esperadas"])
    except Exception as e:
        diag["error"] = f"{type(e).__name__}: {e}"
        return None, diag

    if df.empty:
        diag["error"] = "Archivo sin filas de datos"
        return None, diag

    # --- validación de esquema (avisa, no bloquea) ---
    esperadas = set(esquema["columnas_esperadas"])
    presentes = set(df.columns)
    diag["cols_faltantes"] = sorted(esperadas - presentes)
    diag["cols_nuevas"] = sorted(presentes - esperadas)

    # Si no coincide casi nada, el archivo probablemente no es de este canal.
    if len(esperadas & presentes) < 2:
        diag["error"] = (f"No parece un archivo de {canal}. "
                         f"Columnas leídas: {sorted(presentes)[:8]}")
        return None, diag

    # --- trazabilidad ---
    try:
        ts = construir_fecha_llamada(df, esquema)
    except Exception as e:
        diag["error"] = f"Error al interpretar fechas: {e}"
        return None, diag

    df["_fecha_llamada"] = ts
    df["_tipo_registro"] = clasificar_registros(df, esquema)

    # Fecha para particionar: la de la llamada; si no hubo llamada (carga sin
    # marcar) se usa la fecha del nombre del archivo, que es el día en que esa
    # lista estuvo cargada. Así el registro queda en su mes y sirve de universo.
    fa = pd.to_datetime(diag["fecha_nombre"]) if diag["fecha_nombre"] else pd.NaT
    df["_fecha_referencia"] = ts.fillna(fa)
    df["_fecha_es_estimada"] = ts.isna() & pd.notna(fa)

    df["_canal"] = canal
    df["_archivo_origen"] = ruta.name
    df["_ruta_origen"] = str(ruta.parent)
    df["_fecha_archivo"] = diag["fecha_nombre"]
    df["_fecha_ingesta"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    df["_hash_llamada"], diag["modo_hash"] = hash_fila(
        df, esquema, ruta.name, df["_tipo_registro"], diag["fecha_nombre"])

    conteo = df["_tipo_registro"].value_counts()
    diag["n_llamada"] = int(conteo.get("LLAMADA", 0))
    diag["n_sin_resultado"] = int(conteo.get("LLAMADA_SIN_RESULTADO", 0))
    diag["n_carga_sin_marcar"] = int(conteo.get("CARGA_SIN_MARCAR", 0))
    diag["filas"] = len(df)

    # Chequeo de colisión: dentro de UN archivo cada fila debería tener hash
    # propio. Si no, la llave del canal no distingue registros distintos y se
    # perderían filas al deduplicar. Mejor enterarse acá que perder data.
    diag["colisiones"] = int(df["_hash_llamada"].duplicated().sum())
    diag["fechas_invalidas"] = int(ts.isna().sum())
    if ts.notna().any():
        diag["fecha_min"] = ts.min().strftime("%Y-%m-%d")
        diag["fecha_max"] = ts.max().strftime("%Y-%m-%d")

    return df, diag


def inspeccionar(carpeta: Path, canal: str, esquema: dict) -> None:
    """
    Muestra las primeras líneas crudas y el encabezado detectado de cada archivo.
    Sirve para diagnosticar archivos que el proveedor entregó con otro formato,
    sin procesar ni escribir nada.
    """
    archivos = listar_archivos(carpeta)
    print(f"  {len(archivos)} archivo(s) en {carpeta}\n")
    esperadas = {_normaliza_nombre(c) for c in esquema["columnas_esperadas"]}

    for ruta in archivos:
        print("  " + "·" * 68)
        print(f"  📄 {ruta.name}   ({ruta.stat().st_size / 1024:.0f} KB)")
        try:
            if ruta.suffix.lower() in (".xlsx", ".xls"):
                print("     [Excel] — abrir manualmente para revisar")
                continue
            lineas = []
            for enc in ("utf-8-sig", "utf-8", "latin1"):
                try:
                    with open(ruta, "r", encoding=enc, errors="strict") as f:
                        lineas = [next(f) for _ in range(6)]
                    break
                except StopIteration:
                    break
                except Exception:
                    continue

            for i, ln in enumerate(lineas[:4]):
                print(f"     L{i}: {ln.rstrip()[:110]}")

            with open(ruta, "r", encoding="utf-8-sig", errors="replace") as f:
                todas = f.readlines()
            idx = detectar_fila_encabezado(todas, esquema["columnas_esperadas"])
            cab = todas[idx].rstrip()
            sep_csv = "\t" if "\t" in cab else (";" if cab.count(";") > cab.count(",") else ",")
            cols = [c.strip().strip('"') for c in cab.split(sep_csv)]
            coinciden = esperadas & {_normaliza_nombre(c) for c in cols}
            faltan = [c for c in esquema["columnas_esperadas"]
                      if _normaliza_nombre(c) not in {_normaliza_nombre(x) for x in cols}]

            print(f"     → encabezado en línea {idx} | {len(cols)} columnas | "
                  f"{len(coinciden)}/{len(esperadas)} coinciden")
            if faltan:
                print(f"     ⚠️  faltan: {faltan}")
            for llave in esquema["llave"]:
                estado = "✅" if llave in cols else "❌"
                print(f"     {estado} llave '{llave}'")
        except Exception as e:
            print(f"     ❌ {type(e).__name__}: {e}")


def reporte_cobertura(df: pd.DataFrame, canal: str) -> pd.DataFrame:
    """
    Días con data vs días faltantes, mes por mes.

    IMPORTANTE: un día en el que solo hubo CARGA_SIN_MARCAR no es un día con
    gestión. Se cuenta aparte para no inflar la cobertura: si se mezclaran,
    el reporte diría que hubo gestión un día en que no se marcó ni un número.
    """
    d = df.dropna(subset=["_fecha_referencia"]).copy()
    if d.empty:
        return pd.DataFrame()

    d["_dia"] = d["_fecha_referencia"].dt.date
    d["_mes"] = d["_fecha_referencia"].dt.to_period("M")
    es_llamada = d["_tipo_registro"] != "CARGA_SIN_MARCAR"

    filas = []
    for mes, g in d.groupby("_mes"):
        g_llam = g[es_llamada.loc[g.index]]
        dias_gestion = set(g_llam["_dia"].unique())
        dias_todos = set(g["_dia"].unique())
        dias_solo_carga = dias_todos - dias_gestion

        inicio, fin = mes.start_time.date(), mes.end_time.date()
        fin = min(fin, datetime.now().date())
        habiles = [x.date() for x in pd.date_range(inicio, fin, freq="D")
                   if x.weekday() != 6]
        faltantes = [x for x in habiles if x not in dias_todos]

        n_carga = int((~es_llamada.loc[g.index]).sum())

        filas.append({
            "canal": canal,
            "mes": str(mes),
            "dias_gestion": len(dias_gestion),
            "dias_solo_carga": len(dias_solo_carga),
            "dias_habiles": len(habiles),
            "dias_sin_archivo": len(faltantes),
            "pct_cobertura": round(100 * len(dias_gestion) / max(len(habiles), 1), 1),
            "filas_llamada": len(g_llam),
            "filas_carga": n_carga,
            "llamadas_x_dia": int(len(g_llam) / max(len(dias_gestion), 1)),
            "detalle_sin_archivo": ", ".join(str(x) for x in faltantes[:12]) +
                                   (" ..." if len(faltantes) > 12 else ""),
            "detalle_solo_carga": ", ".join(str(x) for x in sorted(dias_solo_carga)[:12]),
        })
    return pd.DataFrame(filas)


def escribir_particionado(df: pd.DataFrame, canal: str, salida: Path) -> list[str]:
    """
    Escribe parquet particionado por canal/año/mes, deduplicando contra lo ya
    escrito. Idempotente: reprocesar el mismo mes no duplica filas.
    """
    escritos = []
    d = df.dropna(subset=["_fecha_referencia"]).copy()
    sin_fecha = len(df) - len(d)
    if sin_fecha:
        print(f"    ⚠️  {sin_fecha} filas sin fecha de llamada NI fecha en el "
              f"nombre del archivo → carpeta _SIN_FECHA")
        ruta_sf = salida / f"canal={canal}" / "_SIN_FECHA"
        ruta_sf.mkdir(parents=True, exist_ok=True)
        df[df["_fecha_referencia"].isna()].to_parquet(
            ruta_sf / "sin_fecha.parquet", index=False)

    d["_anio"] = d["_fecha_referencia"].dt.year
    d["_mes_num"] = d["_fecha_referencia"].dt.month

    for (anio, mes), g in d.groupby(["_anio", "_mes_num"]):
        carpeta = salida / f"canal={canal}" / f"anio={anio}" / f"mes={mes:02d}"
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / "data.parquet"

        nuevas = g.drop(columns=["_anio", "_mes_num"])

        if destino.exists():
            previas = pd.read_parquet(destino)
            antes = len(previas)
            combinado = pd.concat([previas, nuevas], ignore_index=True)
            combinado = combinado.drop_duplicates(subset=["_hash_llamada"], keep="first")
            agregadas = len(combinado) - antes
            print(f"    {canal} {anio}-{mes:02d}: {antes:,} previas "
                  f"+ {agregadas:,} nuevas = {len(combinado):,}")
        else:
            combinado = nuevas.drop_duplicates(subset=["_hash_llamada"], keep="first")
            print(f"    {canal} {anio}-{mes:02d}: {len(combinado):,} filas (nuevo)")

        combinado.to_parquet(destino, index=False, compression="snappy")
        escritos.append(str(destino))

    return escritos


# ═══════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════

def main() -> int:
    ap = argparse.ArgumentParser(description="Ingesta de capa cruda — Score Cartera_A")
    ap.add_argument("--canal", choices=list(ESQUEMAS.keys()),
                    help="Procesar un solo canal (por defecto: todos)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Valida y reporta sin escribir nada")
    ap.add_argument("--inspeccionar", action="store_true",
                    help="Muestra el encabezado detectado de cada archivo y sale")
    ap.add_argument("--entrada", type=Path,
                    help="Sobrescribe la carpeta de entrada (útil para pruebas)")
    ap.add_argument("--salida", type=Path, help="Sobrescribe la carpeta de salida")
    args = ap.parse_args()

    salida = args.salida or RUTA_SALIDA
    canales = [args.canal] if args.canal else list(ESQUEMAS.keys())

    print("=" * 72)
    print("  INGESTA DE CAPA CRUDA — PROYECTO SCORE CARTERA_A")
    print(f"  {datetime.now():%Y-%m-%d %H:%M:%S}"
          f"{'   [DRY-RUN: no se escribe nada]' if args.dry_run else ''}")
    print("=" * 72)

    diagnosticos, coberturas, hubo_error = [], [], False

    for canal in canales:
        esquema = ESQUEMAS[canal]
        carpeta = args.entrada or RUTAS_ENTRADA[canal]
        sep(f"CANAL: {canal}")
        print(f"  Carpeta: {carpeta}")

        try:
            archivos = listar_archivos(carpeta)
        except FileNotFoundError as e:
            print(f"  ❌ {e}")
            hubo_error = True
            continue

        if args.inspeccionar:
            inspeccionar(carpeta, canal, esquema)
            continue

        if not archivos:
            print("  ⚠️  Sin archivos para procesar")
            continue

        print(f"  Archivos encontrados: {len(archivos)}\n")

        partes = []
        for ruta in archivos:
            df, diag = procesar_archivo(ruta, canal, esquema)
            diagnosticos.append(diag)

            if diag["error"]:
                print(f"  ❌ {ruta.name}: {diag['error']}")
                hubo_error = True
                continue

            marcas = []
            if diag["cols_faltantes"]:
                marcas.append(f"faltan {diag['cols_faltantes']}")
                hubo_error = True
            if diag["cols_nuevas"]:
                marcas.append(f"nuevas {diag['cols_nuevas']}")
            if diag["fechas_invalidas"] and \
                    diag["fechas_invalidas"] > diag["n_carga_sin_marcar"]:
                marcas.append(f"{diag['fechas_invalidas'] - diag['n_carga_sin_marcar']}"
                              f" fechas inválidas")
            if diag["modo_hash"] and diag["modo_hash"] != "llave":
                marcas.append(f"hash por {diag['modo_hash']}")
            if diag["colisiones"]:
                marcas.append(f"⛔ {diag['colisiones']:,} COLISIONES DE LLAVE "
                              f"(filas distintas con el mismo hash)")
                hubo_error = True
            if (diag["fecha_nombre"] and diag["fecha_min"]
                    and diag["fecha_nombre"] != diag["fecha_min"]):
                marcas.append(f"nombre={diag['fecha_nombre']} vs "
                              f"contenido={diag['fecha_min']}")

            comp = []
            if diag["n_llamada"]:
                comp.append(f"{diag['n_llamada']:,} llamadas")
            if diag["n_sin_resultado"]:
                comp.append(f"{diag['n_sin_resultado']:,} sin resultado")
            if diag["n_carga_sin_marcar"]:
                comp.append(f"{diag['n_carga_sin_marcar']:,} CARGA SIN MARCAR")

            solo_carga = (diag["n_llamada"] == 0 and diag["n_sin_resultado"] == 0)
            icono = "📋" if solo_carga else ("⚠️ " if marcas else "✅")
            fecha_ref = diag["fecha_min"] or diag["fecha_nombre"] or "s/f"
            detalle = f"  →  {'; '.join(marcas)}" if marcas else ""
            print(f"  {icono} {ruta.name}: {' | '.join(comp)} "
                  f"[{fecha_ref}]{detalle}")
            if solo_carga:
                print(f"       ↳ campaña cargada pero NO marcada. Se guarda como "
                      f"universo, no cuenta como gestión.")
            partes.append(df)

        if not partes:
            continue

        df_canal = pd.concat(partes, ignore_index=True)

        # duplicados dentro del lote leído (mismo registro en dos archivos)
        dups = int(df_canal.duplicated(subset=["_hash_llamada"]).sum())
        if dups:
            df_canal = df_canal.drop_duplicates(subset=["_hash_llamada"], keep="first")
        print(f"\n  Total leído: {len(df_canal):,} filas únicas"
              f"{f' ({dups:,} duplicados descartados)' if dups else ''}")

        cob = reporte_cobertura(df_canal, canal)
        if not cob.empty:
            coberturas.append(cob)

        if not args.dry_run:
            escribir_particionado(df_canal, canal, salida)

    if args.inspeccionar:
        sep("FIN — INSPECCIÓN")
        print("  No se escribió nada. Revisar arriba los archivos marcados.")
        return 0

    # ── reporte de cobertura ──
    if coberturas:
        sep("COBERTURA POR MES")
        cob_total = pd.concat(coberturas, ignore_index=True)
        cols = ["canal", "mes", "dias_gestion", "dias_solo_carga", "dias_habiles",
                "dias_sin_archivo", "pct_cobertura", "filas_llamada",
                "filas_carga", "llamadas_x_dia"]
        print(cob_total[cols].to_string(index=False))

        incompletos = cob_total[cob_total["dias_sin_archivo"] > 0]
        if not incompletos.empty:
            print("\n  ⚠️  DÍAS SIN NINGÚN ARCHIVO")
            print("     (no se descargó, o no hubo campaña ese día)")
            for _, r in incompletos.iterrows():
                print(f"     {r['canal']:<11} {r['mes']}  "
                      f"{r['dias_sin_archivo']:>2} día(s): {r['detalle_sin_archivo']}")

        solo_carga = cob_total[cob_total["dias_solo_carga"] > 0]
        if not solo_carga.empty:
            print("\n  📋 DÍAS CON CARGA PERO SIN MARCACIÓN")
            print("     (los números estaban en lista y nunca se llamaron:")
            print("      cuentan como exposición, NUNCA como intento)")
            for _, r in solo_carga.iterrows():
                print(f"     {r['canal']:<11} {r['mes']}  "
                      f"{r['dias_solo_carga']:>2} día(s): {r['detalle_solo_carga']}")

        if not args.dry_run:
            salida.mkdir(parents=True, exist_ok=True)
            f_cob = salida / f"_log_cobertura_{datetime.now():%Y%m%d_%H%M%S}.csv"
            cob_total.to_csv(f_cob, index=False, encoding="utf-8-sig")
            print(f"\n  📄 Log de cobertura: {f_cob}")

    if diagnosticos and not args.dry_run:
        f_diag = salida / f"_log_archivos_{datetime.now():%Y%m%d_%H%M%S}.csv"
        pd.DataFrame(diagnosticos).to_csv(f_diag, index=False, encoding="utf-8-sig")
        print(f"  📄 Log de archivos:  {f_diag}")

    sep("FIN")
    if hubo_error:
        print("  ⚠️  Terminó con advertencias. Revisar el detalle arriba.")
    else:
        print("  ✅ Ingesta completada sin errores.")
    if not args.dry_run:
        print(f"  Capa cruda en: {salida}")

    return 1 if hubo_error else 0


if __name__ == "__main__":
    sys.exit(main())
