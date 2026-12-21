# -*- coding: utf-8 -*-
"""
01b_ingesta_sms.py
───────────────────────────────────────────────────────────────────────────────
INGESTA DE SMS CORTO — Proyecto Score Cartera_A

Lee la tabla `gest_sms` de MySQL y la escribe en la CAPA CRUDA como canal=SMS,
en el mismo formato que 01_ingesta_cruda_IVR_predictivo.py, de modo que
02_consolidado.py pueda unir los tres canales.

POR QUÉ ES UN SCRIPT SEPARADO
  La ingesta de predictivo e IVR lee archivos que el analista deposita en una
  carpeta. Agregarle una conexión a base de datos la haría depender de que la
  BD esté arriba y las credenciales vigentes. Separados, una falla de BD no
  detiene la ingesta de telefonía.

CARGA INCREMENTAL
  Trae solo los registros nuevos: IdGest_SMS mayor al último ya ingestado.
  Como esa columna es la clave primaria autoincremental, la consulta usa el
  índice y no recorre la tabla completa. Con --completa se relee todo.

NORMALIZACIÓN DE VOCABULARIO
  La tabla acumula cuatro vocabularios de épocas distintas (ver MAPA_RESULTADO).
  Se agrega una columna normalizada SIN borrar las originales: la capa cruda
  conserva el dato tal como vino y la interpretación queda al lado, para poder
  rehacerla si cambia el criterio.

  ACEPTADO       el operador recibió el mensaje. NO prueba que llegó al celular.
  ENTREGADO      confirmación de entrega al equipo. Única prueba de vida real.
  FALLIDO        no se pudo entregar. Interpretar SIEMPRE contra la tasa base
                 del operador: la ruta de Entel falla ~10x más que la de Claro,
                 lo que mide la ruta y no el número.
  FALLO_MENSAJE  error de longitud, repetición o ruta. Es del mensaje o de la
                 configuración, NO del teléfono. No cuenta como evidencia en
                 contra del número.
  SIN_DATO       sin resultado utilizable.

USO
  python 01b_ingesta_sms.py                    incremental (lo nuevo)
  python 01b_ingesta_sms.py --completa         relee toda la tabla
  python 01b_ingesta_sms.py --desde 2026-05-01 solo desde esa fecha
  python 01b_ingesta_sms.py --dry-run          consulta y reporta, no escribe

CONFIGURACIÓN
  Crear un archivo .env junto al script:

      DB_HOST=localhost
      DB_PUERTO=3306
      DB_NOMBRE=mi_base
      DB_USUARIO=mi_usuario
      DB_CLAVE=mi_clave

  NUNCA escribir credenciales dentro de este archivo: termina en SharePoint o
  en un repositorio y la clave queda expuesta.

REQUISITOS
  pip install pandas pyarrow sqlalchemy pymysql python-dotenv
───────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

# ═══════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN
# ═══════════════════════════════════════════════════════════════════════════

# La capa cruda se ubica relativa a este script, de modo que funcione en
# cualquier equipo sin editar rutas. Cambiar solo si está en otro lado.
RAIZ = Path(__file__).resolve().parent
RUTA_CAPA_CRUDA = RAIZ / "_CAPA_CRUDA"

TABLA = "gest_sms"
CANAL = "SMS"

# ── CONSULTA ───────────────────────────────────────────────────────────────
# Editar libremente: agregar JOINs, quitar columnas, cambiar filtros.
# Requisitos mínimos para que el resto del script funcione:
#   IdGest_SMS, Telefono, Documento, Fecha_Envio, Hora_Envio,
#   Resultado_HT_1, Operador_Telefonia
#
# Los marcadores {where} y {limite} los completa el script con los argumentos
# de línea de comandos (--desde, --hasta, --limite y el corte incremental).
# Se excluye 'Speech' a propósito: es el texto completo del mensaje, pesa
# mucho y no aporta al análisis de calidad de número.

CONSULTA = """
SELECT
    s.IdGest_SMS,
    s.Cartera_id,
    s.Campana_id,
    TRIM(s.Documento)          AS Documento,
    TRIM(s.Telefono)           AS Telefono,
    s.Plataforma,
    s.Tipo_Envio,
    s.Formato_Envio,
    s.Codigo_Corto,
    s.Tipo_Notificacion,
    s.Fecha_Envio,
    s.Hora_Envio,
    s.Resultado_id,
    s.Resultado_HT_1,
    s.Resultado_HT_2,
    s.Operador_Telefonia,
    s.ingresado_por,
    s.fecha_registro,
    s.proceso_id
FROM gest_sms AS s
WHERE 1 = 1
  {where}
ORDER BY s.IdGest_SMS
{limite}
"""

# Fecha mínima por defecto. La tabla acumula años con vocabularios distintos;
# traerlos todos es lento y el 38% de ese histórico no distingue éxito de
# fallo. Pasar --desde para cambiarla, o --todo para ignorarla.
FECHA_MINIMA = "2026-01-01"

# Vocabularios observados en la tabla, por época. Editar si aparecen nuevos.
MAPA_RESULTADO = {
    # Época actual (operador + resultado)
    "envio_exitoso":        "ACEPTADO",
    "envio_fallido":        "FALLIDO",
    "recibido":             "ENTREGADO",
    # Época "ENVIADO" sin operador
    "enviado":              "ACEPTADO",
    # Época PE_XXXX
    "entregado a la red":   "ACEPTADO",
    # Errores de mensaje o configuración: no son del teléfono
    "error de longitud":    "FALLO_MENSAJE",
    "error de repeticion":  "FALLO_MENSAJE",
    "error de repetición":  "FALLO_MENSAJE",
    "ruta no permitida":    "FALLO_MENSAJE",
}

# Valores que indican que la plataforma INTENTÓ resolver la red y no pudo.
# 'default' presenta ~89% de fallo: equivale a un número inexistente.
# OJO: el operador vacío NO va acá. En la época "ENVIADO" simplemente no se
# registraba el operador; eso es ausencia de dato, no señal sobre el número.
OPERADOR_NO_RESUELTO = {"default", "undefined", "0"}

# Normaliza las variantes del nombre de operador entre épocas
MAPA_OPERADOR = {
    "pe_claro": "Claro", "pe_movistar": "Movistar",
    "pe_entel": "Entel", "pe_bitel": "Bitel",
    "claro": "Claro", "movistar": "Movistar",
    "entel": "Entel", "bitel": "Bitel",
}


# ═══════════════════════════════════════════════════════════════════════════
# CONEXIÓN
# ═══════════════════════════════════════════════════════════════════════════

def cargar_env(ruta: Path) -> dict:
    """Lee el .env sin dependencias externas."""
    datos = {}
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            k, v = linea.split("=", 1)
            datos[k.strip()] = v.strip().strip('"').strip("'")
    # Las variables de entorno del sistema tienen prioridad
    for k in ("DB_HOST", "DB_PUERTO", "DB_NOMBRE", "DB_USUARIO", "DB_CLAVE"):
        if os.environ.get(k):
            datos[k] = os.environ[k]
    return datos


def crear_motor(cfg: dict):
    from sqlalchemy import create_engine
    from urllib.parse import quote_plus

    faltan = [k for k in ("DB_HOST", "DB_NOMBRE", "DB_USUARIO", "DB_CLAVE")
              if not cfg.get(k)]
    if faltan:
        raise ValueError(
            f"Faltan datos de conexión: {', '.join(faltan)}.\n"
            f"       Crear un archivo .env junto al script (ver encabezado).")

    url = (f"mysql+pymysql://{cfg['DB_USUARIO']}:{quote_plus(cfg['DB_CLAVE'])}"
           f"@{cfg['DB_HOST']}:{cfg.get('DB_PUERTO', '3306')}/{cfg['DB_NOMBRE']}"
           f"?charset=utf8mb4")
    return create_engine(url, pool_pre_ping=True)


# ═══════════════════════════════════════════════════════════════════════════
# LECTURA
# ═══════════════════════════════════════════════════════════════════════════

def ultimo_id_ingestado(salida: Path) -> int:
    """Mayor IdGest_SMS ya presente en la capa cruda."""
    archivos = sorted((salida / f"canal={CANAL}").rglob("*.parquet"))
    if not archivos:
        return 0
    maximo = 0
    for f in archivos:
        try:
            d = pd.read_parquet(f, columns=["IdGest_SMS"])
            if len(d):
                maximo = max(maximo, int(pd.to_numeric(d["IdGest_SMS"],
                                                       errors="coerce").max()))
        except Exception:
            continue
    return maximo


def consultar(motor, desde_id: int, desde_fecha: str | None,
              hasta_fecha: str | None, limite: int | None) -> pd.DataFrame:
    """Completa los marcadores de CONSULTA con los filtros y la ejecuta."""
    where, params = [], {}

    if desde_id:
        where.append("AND s.IdGest_SMS > %(desde_id)s")
        params["desde_id"] = desde_id
    if desde_fecha:
        where.append("AND s.Fecha_Envio >= %(desde_f)s")
        params["desde_f"] = desde_fecha
    if hasta_fecha:
        where.append("AND s.Fecha_Envio <= %(hasta_f)s")
        params["hasta_f"] = hasta_fecha

    sql = CONSULTA.format(
        where="\n  ".join(where),
        limite=f"LIMIT {int(limite)}" if limite else "",
    )
    return pd.read_sql(sql, motor, params=params)


# ═══════════════════════════════════════════════════════════════════════════
# NORMALIZACIÓN
# ═══════════════════════════════════════════════════════════════════════════

def normalizar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # Texto: se conservan como string, con los espacios de relleno del CHAR
    # recortados (Documento es char(12) y viene con padding).
    for c in ("Documento", "Telefono", "Resultado_HT_1", "Resultado_HT_2",
              "Operador_Telefonia", "Plataforma", "Tipo_Envio",
              "Formato_Envio", "Codigo_Corto", "Tipo_Notificacion"):
        if c in df.columns:
            df[c] = df[c].astype("string").str.strip()

    # Fecha y hora vienen como DATE y TIME nativos: se combinan sin ambigüedad
    f = pd.to_datetime(df["Fecha_Envio"], errors="coerce")
    h = pd.to_timedelta(df["Hora_Envio"].astype("string"), errors="coerce")
    df["_fecha_llamada"] = f + h.fillna(pd.Timedelta(0))
    df["_fecha_referencia"] = df["_fecha_llamada"]
    df["_fecha_es_estimada"] = False

    # ── Resultado normalizado (las columnas originales se conservan) ──
    r = df["Resultado_HT_1"].astype("string").str.strip().str.lower()
    df["_resultado"] = r.map(MAPA_RESULTADO).fillna("SIN_DATO").astype("string")
    df.loc[r.isna() | (r == ""), "_resultado"] = "SIN_DATO"

    # Valores no mapeados: se marcan para revisarlos, no se asumen
    conocidos = set(MAPA_RESULTADO) | {""}
    df["_resultado_desconocido"] = (~r.isin(conocidos)) & r.notna()

    # ── Operador normalizado ──
    op = df["Operador_Telefonia"].astype("string").str.strip()
    df["_operador"] = op.str.lower().map(MAPA_OPERADOR).astype("string")
    df["_operador_no_resuelto"] = op.str.lower().fillna("").isin(OPERADOR_NO_RESUELTO)
    # Operador vacío = época antigua sin registro, no es información
    df["_operador_sin_registro"] = op.isna() | (op == "")
    df.loc[df["_operador"].isna() & ~df["_operador_no_resuelto"],
           "_operador"] = op[df["_operador"].isna() & ~df["_operador_no_resuelto"]]

    # ── Señal de vida ──
    # Solo ENTREGADO prueba que el equipo recibió el mensaje. ACEPTADO
    # únicamente indica que el operador lo tomó, lo que no dice nada del celular.
    df["_senal_vida"] = df["_resultado"].eq("ENTREGADO")

    # ── Trazabilidad (mismo esquema que la ingesta de archivos) ──
    df["_canal"] = CANAL
    df["_tipo_registro"] = "ENVIO"
    df["_archivo_origen"] = f"mysql:{TABLA}"
    df["_ruta_origen"] = "BD"
    df["_fecha_archivo"] = pd.NA
    df["_fecha_ingesta"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # La PK de la tabla ya es única: basta para deduplicar
    df["_hash_llamada"] = df["IdGest_SMS"].astype(str).map(
        lambda s: hashlib.md5(f"SMS|{s}".encode("utf-8")).hexdigest())

    return df


# ═══════════════════════════════════════════════════════════════════════════
# ESCRITURA
# ═══════════════════════════════════════════════════════════════════════════

def escribir(df: pd.DataFrame, salida: Path) -> None:
    d = df.dropna(subset=["_fecha_referencia"]).copy()
    sin_fecha = len(df) - len(d)
    if sin_fecha:
        print(f"    ⚠️  {sin_fecha:,} registros sin Fecha_Envio → carpeta _SIN_FECHA")
        print(f"       (se guardan igual; sin fecha no se pueden ubicar en un mes)")
        ruta = salida / f"canal={CANAL}" / "_SIN_FECHA"
        ruta.mkdir(parents=True, exist_ok=True)
        df[df["_fecha_referencia"].isna()].to_parquet(
            ruta / "sin_fecha.parquet", index=False)

    d["_anio"] = d["_fecha_referencia"].dt.year
    d["_mes"] = d["_fecha_referencia"].dt.month

    for (anio, mes), g in d.groupby(["_anio", "_mes"]):
        carpeta = salida / f"canal={CANAL}" / f"anio={anio}" / f"mes={mes:02d}"
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / "data.parquet"
        nuevas = g.drop(columns=["_anio", "_mes"])

        if destino.exists():
            previas = pd.read_parquet(destino)
            antes = len(previas)
            comb = pd.concat([previas, nuevas], ignore_index=True)
            comb = comb.drop_duplicates(subset=["_hash_llamada"], keep="last")
            print(f"    {anio}-{mes:02d}: {antes:,} previas "
                  f"+ {len(comb)-antes:,} nuevas = {len(comb):,}")
        else:
            comb = nuevas.drop_duplicates(subset=["_hash_llamada"], keep="last")
            print(f"    {anio}-{mes:02d}: {len(comb):,} registros (nuevo)")

        comb.to_parquet(destino, index=False, compression="snappy")


# ═══════════════════════════════════════════════════════════════════════════
# REPORTE
# ═══════════════════════════════════════════════════════════════════════════

def reportar(df: pd.DataFrame) -> None:
    print(f"\n  ── RESULTADO NORMALIZADO ──")
    vc = df["_resultado"].value_counts()
    for k in ("ACEPTADO", "ENTREGADO", "FALLIDO", "FALLO_MENSAJE", "SIN_DATO"):
        n = int(vc.get(k, 0))
        if n:
            print(f"  {k:<16}: {n:>9,}  ({100*n/len(df):>5.1f}%)")

    desc = int(df["_resultado_desconocido"].sum())
    if desc:
        valores = (df.loc[df["_resultado_desconocido"], "Resultado_HT_1"]
                     .value_counts().head(5))
        print(f"\n  ⚠️  {desc:,} registros con resultado NO mapeado:")
        for k, v in valores.items():
            print(f"       '{k}': {v:,}")
        print("      Agregarlos a MAPA_RESULTADO antes de usarlos en el análisis.")

    # Tasa de fallo por operador: la comparación correcta es relativa, porque
    # la ruta de cada operador tiene una calidad distinta.
    print(f"\n  ── TASA DE FALLO POR OPERADOR ──")
    print("     (el umbral de descarte debe ser relativo a esta base)")
    val = df[df["_resultado"].isin(["ACEPTADO", "ENTREGADO", "FALLIDO"])]
    if len(val):
        etiqueta = val["_operador"].astype("string")
        etiqueta = etiqueta.mask(val["_operador_no_resuelto"], "(no resuelto)")
        etiqueta = etiqueta.mask(val["_operador_sin_registro"], "(sin registro)")
        etiqueta = etiqueta.fillna("(otro)")
        t = (val.assign(f=val["_resultado"].eq("FALLIDO"))
                .groupby(etiqueta, dropna=False)
                .agg(envios=("f", "size"), fallidos=("f", "sum")))
        t["pct_fallo"] = (100 * t.fallidos / t.envios).round(2)
        t = t[t.envios >= 20].sort_values("pct_fallo", ascending=False)
        for op, r in t.iterrows():
            print(f"  {str(op):<18} {int(r.envios):>8,} envíos   "
                  f"{int(r.fallidos):>6,} fallidos   {r.pct_fallo:>6.2f}%")

    nr = int(df["_operador_no_resuelto"].sum())
    if nr:
        tel = df.loc[df["_operador_no_resuelto"], "Telefono"].nunique()
        print(f"\n  📵 {nr:,} envíos donde la plataforma NO PUDO resolver la red "
              f"({tel:,} teléfonos)")
        print("      Equivalente al 'Unallocated' del predictivo: candidatos a descarte.")

    sr = int(df["_operador_sin_registro"].sum())
    if sr:
        print(f"\n  ℹ️  {sr:,} envíos sin operador registrado (época antigua de la tabla).")
        print("      NO es señal sobre el número: simplemente no se guardaba el dato.")


# ═══════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════

def main() -> int:
    ap = argparse.ArgumentParser(description="Ingesta de SMS corto — Score Cartera_A")
    ap.add_argument("--salida", type=Path, default=RUTA_CAPA_CRUDA)
    ap.add_argument("--env", type=Path, default=Path(__file__).parent / ".env")
    ap.add_argument("--completa", action="store_true",
                    help="Relee toda la tabla en vez de solo lo nuevo")
    ap.add_argument("--desde", help="Fecha inicial YYYY-MM-DD")
    ap.add_argument("--hasta", help="Fecha final YYYY-MM-DD")
    ap.add_argument("--limite", type=int, help="Máximo de filas (para pruebas)")
    ap.add_argument("--todo", action="store_true",
                    help=f"Ignora FECHA_MINIMA ({FECHA_MINIMA}) y trae todo el histórico")
    ap.add_argument("--dry-run", action="store_true",
                    help="Consulta y reporta sin escribir")
    args = ap.parse_args()

    print("=" * 72)
    print("  INGESTA DE SMS CORTO — PROYECTO SCORE CARTERA_A")
    print(f"  {datetime.now():%Y-%m-%d %H:%M:%S}"
          f"{'   [DRY-RUN]' if args.dry_run else ''}")
    print("=" * 72)

    try:
        cfg = cargar_env(args.env)
        motor = crear_motor(cfg)
    except Exception as e:
        print(f"\n  ❌ {e}")
        return 1

    # Fecha mínima por defecto, salvo que se pida lo contrario
    desde_fecha = args.desde
    if not desde_fecha and not args.todo:
        desde_fecha = FECHA_MINIMA
        print(f"\n  Filtro por defecto: Fecha_Envio >= {FECHA_MINIMA}")
        print(f"  (usar --todo para traer el histórico completo, "
              f"o --desde para otra fecha)")

    desde_id = 0
    if not args.completa and not args.desde:
        desde_id = ultimo_id_ingestado(args.salida)
        if desde_id:
            print(f"\n  Último IdGest_SMS ingestado: {desde_id:,}")
            print(f"  Trayendo solo registros posteriores")
        else:
            print(f"\n  Primera ingesta: se trae toda la tabla")

    print(f"  Conectando a {cfg['DB_HOST']}/{cfg['DB_NOMBRE']}...")
    try:
        df = consultar(motor, desde_id, desde_fecha, args.hasta, args.limite)
    except Exception as e:
        print(f"\n  ❌ Error al consultar: {e}")
        return 1

    if df.empty:
        print("\n  Sin registros nuevos. Nada que hacer.")
        return 0

    print(f"  Registros traídos : {len(df):,}")

    df = normalizar(df)

    print(f"  Teléfonos distintos: {df['Telefono'].nunique():,}")
    print(f"  Deudores distintos : {df['Documento'].nunique():,}")
    f0, f1 = df["_fecha_referencia"].min(), df["_fecha_referencia"].max()
    if pd.notna(f0):
        print(f"  Rango de fechas    : {f0:%Y-%m-%d} a {f1:%Y-%m-%d}")

    reportar(df)

    if args.dry_run:
        print("\n  [DRY-RUN] No se escribió nada.")
        return 0

    print(f"\n  ── ESCRITURA ──")
    escribir(df, args.salida)
    print(f"\n  ✅ Capa cruda actualizada en {args.salida / f'canal={CANAL}'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())