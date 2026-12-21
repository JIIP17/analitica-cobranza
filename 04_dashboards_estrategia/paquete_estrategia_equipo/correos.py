"""
correos.py - arma correos.csv (pestaña "Correos" del dashboard) en la carpeta del dia.

Uso:
    python correos.py <carpeta_estrategia> <id_cartera>   Crm_Sistema (lo llama master_strategy.py)
    python correos.py <carpeta_estrategia> CARTERA_G         BD Cartera_G (lo llama run_pipeline.py)
    python correos.py CARTERA_G                              Cartera_G en su carpeta del dia

Como se arma:
  1. Clientes: el archivo de telefonos que el paso anterior ya dejo en la MISMA carpeta
     (telefono_manejo.csv en Crm_Sistema, cartera_g_AAAAMMDD.csv en Cartera_G). Asi
     correos.csv trae exactamente los mismos clientes, cartera, montos, cosecha,
     gestiones, etc., y los filtros del dashboard funcionan igual que en telefonos.
     Se quitan las columnas que son del telefono (Numero, plan_regulador...).
  2. Correos: tabla `correo` (activo = 1, eliminado = 0) de los deudores con
     obligaciones activas en las campañas de ese archivo:
         correo.Deudor_id -> deudor.idDeudor -> obligacion.Deudor_id
  3. Una fila por obligacion y correo (Cartera_G: por cliente y correo, porque su base
     viene agrupada por deudor). Orden_Correo 1 = el correo registrado mas reciente
     del cliente, 2 = el anterior... (es el filtro "Nº de correo del cliente").

Los clientes sin correo no salen. Si nadie tiene correo no se escribe el archivo
(y se borra un correos.csv viejo del mismo dia, para no cargar datos de otra corrida).
El cuadrante NO se calcula aqui: el dashboard lo toma de la base de telefonos que
cargues junto con correos.csv (asi coincide con lo que ves en las otras pestañas).
"""
import glob
import os
import re
import sys

import pandas as pd

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db_config import get_engine, get_engine_cartera_g          # noqa: E402
from cartera_config import (carpeta_cartera_g, carpeta_estrategia_del_dia,   # noqa: E402
                            cartera_g_campana_id)

NOMBRE_SALIDA = "correos.csv"

# Columnas que describen el TELEFONO, no al cliente: no tienen sentido en correos.csv
# (y la pestaña Correos no las filtra). Se comparan en minuscula.
COLS_TELEFONO = {
    "numero", "contacto", "tipoctobusqueda", "idtelefono", "plan_regulador", "nrogest_calltel",
    "observacion", "inbound", "anio_enriquecimiento", "mejorestadocontacto",
    # columnas de rank/score de telefono: chocarian con Orden_Correo en el dashboard
    "rank", "clasificacion_numero", "rank_telefono", "score_numero",
    # Cartera_G ya traia un correo (LIMIT 1); se reemplaza por la lista completa
    "correo",
}

# usuario1@ejemplo.com, sin espacios. Lo que no cumple no se manda (rebotaria).
RE_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _salir(msg, codigo=1):
    print(msg)
    sys.exit(codigo)


def _argumentos():
    a = [x.strip() for x in sys.argv[1:] if x.strip()]
    if len(a) == 1 and a[0].upper() == "CARTERA_G":
        try:
            return carpeta_estrategia_del_dia(carpeta_cartera_g(), "Cartera_G"), "CARTERA_G"
        except FileNotFoundError as e:
            _salir(f"❌ {e}")
    if len(a) < 2:
        _salir("❌ Uso: python correos.py <carpeta_estrategia> <id_cartera | CARTERA_G>")
    carpeta, clave = a[0], a[1].upper()
    if not os.path.isdir(carpeta):
        _salir(f"❌ No existe la carpeta: {carpeta}")
    if clave != "CARTERA_G" and not clave.isdigit():
        _salir(f"❌ Cartera no valida: '{a[1]}' (usa el id de Crm_Sistema o CARTERA_G)")
    return carpeta, clave


def _base_clientes(carpeta, cartera_g):
    """(DataFrame de clientes sin columnas de telefono, columna del documento, archivo)."""
    if cartera_g:
        archivos = sorted(glob.glob(os.path.join(carpeta, "cartera_g_*.csv")),
                          key=os.path.getmtime, reverse=True)
        if not archivos:
            _salir(f"❌ No hay cartera_g_*.csv en {carpeta}. Corre primero Cartera_G_telefonos_2.py.")
        ruta = archivos[0]
    else:
        ruta = os.path.join(carpeta, "telefono_manejo.csv")
        if not os.path.exists(ruta):
            _salir(f"❌ No hay telefono_manejo.csv en {carpeta}. Corre primero telefonos1.py.")

    df = pd.read_csv(ruta, dtype=str, keep_default_na=False, low_memory=False)
    doc_col = next((c for c in ("Doc_Cartera", "Documento") if c in df.columns), None)
    if doc_col is None:
        _salir(f"❌ {os.path.basename(ruta)} no tiene columna Doc_Cartera ni Documento.")
    df[doc_col] = df[doc_col].str.strip()
    df = df[df[doc_col] != ""]

    # Crm_Sistema: una fila por obligacion. Cartera_G: la base ya viene por deudor.
    clave = [doc_col] + (["idObligacion"] if "idObligacion" in df.columns else [])
    df = df.drop_duplicates(subset=clave, keep="first")
    df = df.drop(columns=[c for c in df.columns if c.lower() in COLS_TELEFONO])
    return df, doc_col, ruta


def _campanas(base, clave):
    """Campañas a consultar: las del archivo de telefonos (o la de Cartera_G)."""
    if clave == "CARTERA_G":
        return [int(cartera_g_campana_id())]
    ids = set()
    if "campana_id" in base.columns:
        for v in base["campana_id"].unique():
            try:
                ids.add(int(float(v)))
            except (TypeError, ValueError):
                pass
    if not ids:
        # Respaldo: las campañas activas de la cartera (mismo criterio que telefonos1.py)
        q = f"""SELECT idCampana FROM campana
                WHERE Cartera_id = {int(clave)} AND activo = 1 AND eliminado = 0"""
        ids = {int(x) for x in pd.read_sql(q, get_engine())["idCampana"]}
    if not ids:
        _salir(f"❌ No se encontraron campañas activas para la cartera {clave}.")
    return sorted(ids)


def _correos_bd(clave, campanas):
    """Correos activos de los deudores de esas campañas, ya ordenados."""
    engine = get_engine_cartera_g() if clave == "CARTERA_G" else get_engine()
    lista = ",".join(str(int(c)) for c in campanas)
    query = f"""
    SELECT
        d.documento                 AS Doc,
        co.idCorreo,
        co.direccion_correo         AS Correo,
        co.tipo                     AS Tipo_Correo,
        co.origen                   AS Origen_Correo,
        co.fecha_registro           AS Fecha_Registro_Correo,
        (co.idCorreo = d.Correo_id) AS Es_Principal
    FROM (SELECT DISTINCT Deudor_id
            FROM obligacion
           WHERE Campana_id IN ({lista})
             AND activo = 1
             AND eliminado = 0) ob
    INNER JOIN correo co ON co.Deudor_id = ob.Deudor_id
    INNER JOIN deudor d  ON d.idDeudor   = ob.Deudor_id
    WHERE co.activo = 1
      AND co.eliminado = 0
      AND co.direccion_correo <> ''
    """
    return pd.read_sql(query, engine)


def _limpiar_y_ordenar(co):
    """Valida, quita repetidos y numera: Orden_Correo 1 = el mas reciente del cliente."""
    co = co.copy()
    co["Doc"] = co["Doc"].astype(str).str.strip()
    co["Correo"] = co["Correo"].astype(str).str.strip().str.lower()
    validos = co["Correo"].str.match(RE_CORREO)
    invalidos = int((~validos).sum())
    co = co[validos]
    co["Fecha_Registro_Correo"] = pd.to_datetime(co["Fecha_Registro_Correo"], errors="coerce")
    co = co.sort_values(["Doc", "Fecha_Registro_Correo", "idCorreo"],
                        ascending=[True, False, False], na_position="last")
    # El mismo correo escrito con otra mayuscula cuenta una vez (el mas reciente)
    co = co.drop_duplicates(subset=["Doc", "Correo"], keep="first")
    co["Orden_Correo"] = co.groupby("Doc").cumcount() + 1
    co["Correo_Principal"] = pd.to_numeric(co["Es_Principal"], errors="coerce").fillna(0) \
        .astype(int).map({1: "Si", 0: "No"})
    co["Fecha_Registro_Correo"] = co["Fecha_Registro_Correo"].dt.strftime("%Y-%m-%d")
    cols = ["Doc", "Correo", "Orden_Correo", "Correo_Principal", "Tipo_Correo",
            "Origen_Correo", "Fecha_Registro_Correo"]
    return co[cols], invalidos


def main():
    carpeta, clave = _argumentos()
    cartera_g = clave == "CARTERA_G"
    etiqueta = "Cartera_G" if cartera_g else f"cartera {clave}"
    salida = os.path.join(carpeta, NOMBRE_SALIDA)

    base, doc_col, archivo = _base_clientes(carpeta, cartera_g)
    campanas = _campanas(base, clave)
    print(f"📧 Correos {etiqueta} | campañas {campanas} | base: {os.path.basename(archivo)}")

    co, invalidos = _limpiar_y_ordenar(_correos_bd(clave, campanas))
    co = co.rename(columns={"Doc": doc_col})
    df = base.merge(co, on=doc_col, how="inner")

    n_cli = base[doc_col].nunique()
    n_con = df[doc_col].nunique()
    if df.empty:
        if os.path.exists(salida):
            os.remove(salida)
        print(f"⚠️ Ningún cliente de {etiqueta} tiene correo activo: no se genera {NOMBRE_SALIDA}.")
        return

    # Correos primero (orden de lectura en Excel); el resto, como viene la base.
    primeras = [doc_col, "Correo", "Orden_Correo", "Correo_Principal"]
    df = df[primeras + [c for c in df.columns if c not in primeras]]
    df = df.sort_values([doc_col, "Orden_Correo"], kind="mergesort")
    df.to_csv(salida, index=False, encoding="utf-8-sig")

    pct = 100.0 * n_con / n_cli if n_cli else 0
    print(f"   Clientes con correo: {n_con:,} de {n_cli:,} ({pct:.1f}%)")
    print(f"   Correos únicos: {df['Correo'].nunique():,} | filas: {len(df):,}"
          + (f" | descartados por formato inválido: {invalidos:,}" if invalidos else ""))
    print(f"✅ Guardado: {salida}")


if __name__ == "__main__":
    main()
