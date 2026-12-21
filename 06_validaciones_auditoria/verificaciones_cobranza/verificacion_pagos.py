# -*- coding: utf-8 -*-
"""
VERIFICACIÓN DIARIA DE PAGOS — CRUCE DE REPORTES VS BASE DE DATOS
=================================================================
Compara los reportes de pagos enviados por los bancos / carteras (.xlsx, .xls)
contra los pagos registrados en la base de datos (bd_crm), agrupando
por documento de identidad (DNI / RUC) y sumando los montos totales.

Características:
  - Preservación estricta de formato en documentos (texto con ceros a la izquierda).
  - Detección automática y soporte multi-pestaña para carteras como CARTERA_B ('Pagos Castigo').
  - Normalización universal de fechas de pago (DD/MM/YY, DD/MM/YYYY, YYYYMMDD, ISO).
  - Generación de reporte Excel con resumen de coincidencias e incidencias detalladas.

Carteras soportadas:
  1: Cartera_H | 19: Cartera_C | 44: CARTERA_B Activa | 50: CARTERA_B Castigo | 57: COD_AX
"""

import sys
import os
import warnings
from datetime import datetime

import pandas as pd
from db_config import get_engine
import tkinter as tk
from tkinter import filedialog, messagebox

warnings.filterwarnings('ignore', category=UserWarning, module='openpyxl')

# ─────────────────────────────────────────────
# CONFIGURACION  (ajusta solo esto)
# ─────────────────────────────────────────────
CARTERAS   ="50"    # IDs de carteras separados por coma
                    # "1" Cartera_H | "19" Cartera_C | "50" CARTERA_B | "57" COD_AX
TOLERANCIA = 5.0    # S/ de diferencia aceptada (conversion de divisa)

# Columnas esperadas en el Excel segun cartera
FORMATOS_BANCOS = {
    "1":  {"dni": "N\u00b0 Documento",           "pago": "Pago TT",    "fecha": "Ult_F_Pago"},
    "19": {"dni": "Identificacion_Cliente", "pago": "ValorTC",    "fecha": "FechaPagoCliente"},
    "44": {"dni": "NRO_DOCUMENTO",          "pago": "S/ Pago", "fecha": "FECHA_PAGO", "hojas": ["Pagos Castigo", "Pagos Activa", "Pagos"]},
    "50": {"dni": "NRO_DOCUMENTO",          "pago": "S/ Pago", "fecha": "FECHA_PAGO", "hojas": ["Pagos Castigo", "Pagos", "Castigo"]},
    "57": {"dni": "N\u00b0 Documento",           "pago": "Pago TT",    "fecha": "Ult_F_Pago"},
}
FORMATO_DEFECTO = {"dni": "N\u00b0 Documento", "pago": "Pago TT", "fecha": "Ult_F_Pago"}


# ─────────────────────────────────────────────
def limpia_doc(serie):
    """Documento tal cual viene: sin .0 ni espacios, conservando
    su formato original (incluyendo ceros a la izquierda)."""
    return (serie.astype(str)
                 .str.replace(r"\.0$", "", regex=True)
                 .str.strip())


def normaliza_doc_match(serie):
    """Clave de cruce/match: sin .0, sin espacios y sin ceros a la
    izquierda para que coincidan aunque un archivo haya perdido el cero."""
    return limpia_doc(serie).str.lstrip("0")


def _doc_mas_completo(serie):
    """De los valores originales asociados a la clave, devuelve el
    mas completo (el que conserva el formato y ceros a la izquierda)."""
    vals = [str(v).strip() for v in serie if pd.notna(v) and str(v).strip() and str(v).strip().lower() != "nan"]
    return max(vals, key=len) if vals else ""


def normaliza_fecha_str(val):
    """Normaliza cualquier formato de fecha a YYYY-MM-DD (DD/MM/YY, DD/MM/YYYY, YYYYMMDD, ISO)."""
    if pd.isna(val) or val is None:
        return ""
    val_str = str(val).strip().replace(".0", "")
    if not val_str or val_str.lower() in ("nan", "none", "nat"):
        return ""
    # Formato numérico YYYYMMDD (ej. 20260731)
    if len(val_str) == 8 and val_str.isdigit():
        return f"{val_str[:4]}-{val_str[4:6]}-{val_str[6:]}"
    # Formato con barra (ej. 31/07/26 o 31/07/2026)
    if "/" in val_str:
        partes = val_str.split("/")
        if len(partes) == 3:
            d, m, y = partes[0].strip(), partes[1].strip(), partes[2].strip()
            if len(y) == 2:
                y = "20" + y
            if len(d) == 1:
                d = "0" + d
            if len(m) == 1:
                m = "0" + m
            return f"{y}-{m}-{d}"
    # Formato ISO o timestamp (ej. 2026-07-31 o 2026-07-31 00:00:00)
    if "-" in val_str:
        return val_str.split()[0].split("T")[0]
    return val_str


# ─────────────────────────────────────────────
# SELECTOR DE CAMPANAS
# ─────────────────────────────────────────────
def seleccionar_campanas(root_tk, carteras_str):
    """
    Muestra ventana con filtro Todas / Solo Activas / Solo Inactivas.
    Retorna lista de strings con los idCampana seleccionados.
    """
    carteras_ids = [c.strip() for c in carteras_str.split(",")]
    filtro_carteras = f"({', '.join(carteras_ids)})"

    print(">> Consultando campanas disponibles en la BD...")
    try:
        engine = get_engine()
        df_full = pd.read_sql(
            f"""SELECT idCampana, nombre, activo, fecha_inicio, fecha_fin
                FROM campana
                WHERE Cartera_id IN {filtro_carteras}
                  AND eliminado = 0
                ORDER BY idCampana DESC;""",
            engine
        )
    except Exception as e:
        messagebox.showerror("Error BD", f"No se pudo consultar campanas:\n{e}")
        return []

    if df_full.empty:
        messagebox.showwarning("Sin datos", "No se encontraron campanas para esta cartera.")
        return []

    # ── Ventana principal del selector ───────────────────────────
    top = tk.Toplevel(root_tk)
    top.title("Seleccionar Campana(s)")
    top.resizable(False, False)
    top.attributes("-topmost", True)

    sw = top.winfo_screenwidth()
    sh = top.winfo_screenheight()
    ww, wh = 500, 520
    top.geometry(f"{ww}x{wh}+{(sw-ww)//2}+{(sh-wh)//2}")

    # ── Cabecera
    tk.Label(top, text="Selecciona la(s) campana(s) a consultar:",
             font=("Arial", 10, "bold"), pady=6).pack()
    tk.Label(top, text="(Ctrl + clic para seleccionar varias)",
             font=("Arial", 8), fg="gray").pack()

    # ── Filtro por estado
    frame_filtro = tk.LabelFrame(top, text="Mostrar campanas", padx=8, pady=4)
    frame_filtro.pack(fill=tk.X, padx=12, pady=(6, 2))

    filtro_var = tk.StringVar(value="Todas")

    # ── Listbox + scrollbar
    frame_lista = tk.Frame(top)
    frame_lista.pack(padx=12, pady=4, fill=tk.BOTH, expand=True)

    sb = tk.Scrollbar(frame_lista, orient=tk.VERTICAL)
    sb.pack(side=tk.RIGHT, fill=tk.Y)

    listbox = tk.Listbox(
        frame_lista,
        selectmode=tk.MULTIPLE,
        yscrollcommand=sb.set,
        font=("Courier New", 9),
        activestyle="none",
    )
    listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.config(command=listbox.yview)

    # Mapa: posición en listbox → idCampana (str)
    ids_visibles = []

    def refresh_lista():
        listbox.delete(0, tk.END)
        ids_visibles.clear()
        modo = filtro_var.get()
        for _, row in df_full.iterrows():
            if modo == "Activas"   and row["activo"] != 1:
                continue
            if modo == "Inactivas" and row["activo"] == 1:
                continue
            estado = "Activa" if row["activo"] == 1 else "Inactiva"
            f_ini  = str(row["fecha_inicio"])[:10] if pd.notna(row["fecha_inicio"]) else "---"
            f_fin  = str(row["fecha_fin"])[:10]    if pd.notna(row["fecha_fin"])    else "---"
            texto  = f"{row['idCampana']:>5} | {row['nombre']:<30} [{estado}]  {f_ini} ~ {f_fin}"
            listbox.insert(tk.END, texto)
            ids_visibles.append(str(int(row["idCampana"])))
            # Color de fondo: verde claro = activa, amarillo = inactiva
            color = "#d4edda" if row["activo"] == 1 else "#fff3cd"
            listbox.itemconfig(tk.END, bg=color)

    # Radio buttons DESPUES de definir refresh_lista y listbox
    for opcion in ["Todas", "Activas", "Inactivas"]:
        tk.Radiobutton(
            frame_filtro, text=opcion,
            variable=filtro_var, value=opcion,
            command=refresh_lista
        ).pack(side=tk.LEFT, padx=6)

    # Carga inicial
    refresh_lista()

    # ── Contador
    lbl_count = tk.Label(top, text="0 campana(s) seleccionada(s)",
                         font=("Arial", 8), fg="gray")
    lbl_count.pack()

    def on_select(event):
        n = len(listbox.curselection())
        lbl_count.config(text=f"{n} campana(s) seleccionada(s)")

    listbox.bind("<<ListboxSelect>>", on_select)

    seleccionados = []

    def confirmar():
        indices = listbox.curselection()
        if not indices:
            messagebox.showwarning("Sin seleccion",
                                   "Debes seleccionar al menos una campana.",
                                   parent=top)
            return
        for i in indices:
            seleccionados.append(ids_visibles[i])
        top.destroy()

    tk.Button(
        top, text="Confirmar Seleccion",
        command=confirmar,
        bg="#4CAF50", fg="white",
        font=("Arial", 10, "bold"),
        pady=6
    ).pack(pady=8)

    root_tk.wait_window(top)
    return seleccionados


# ─────────────────────────────────────────────
# 1) REPORTE  → tabla dinamica (documento, suma de Pago TT)
# ─────────────────────────────────────────────
def cargar_reporte(ruta, cartera):
    print(">> Cargando reporte de Excel ...")
    ruta_str = str(ruta).lower()

    formato = FORMATOS_BANCOS.get(cartera.strip(), FORMATO_DEFECTO)
    col_dni = formato["dni"]
    col_pago = formato["pago"]
    col_fecha = formato["fecha"]
    hojas_sugeridas = formato.get("hojas", [])

    df = None
    hoja_cargada = None

    if (ruta_str.endswith(".xls") or ruta_str.endswith(".xlsx") or
        ruta_str.endswith(".xlsm") or ruta_str.endswith(".xlsb")):
        try:
            xl = pd.ExcelFile(ruta)
            nombres_hojas = xl.sheet_names

            # 1. Si hay una sola hoja
            if len(nombres_hojas) == 1:
                hoja_cargada = nombres_hojas[0]
                df = xl.parse(hoja_cargada, dtype=str)
            else:
                # 2. Si hay múltiples hojas, buscar primero en las sugeridas
                for h in hojas_sugeridas:
                    if h in nombres_hojas:
                        try:
                            df_temp = xl.parse(h, nrows=5, dtype=str)
                            cols_temp = [str(c).strip() for c in df_temp.columns]
                            if col_dni in cols_temp and col_pago in cols_temp:
                                hoja_cargada = h
                                df = xl.parse(h, dtype=str)
                                print(f">> Hoja de pagos detectada por configuracion: '{hoja_cargada}'")
                                break
                        except Exception:
                            continue

                # 3. Si no se halló en las sugeridas, buscar en todas las hojas cuál tiene las columnas requeridas
                if df is None:
                    for h in nombres_hojas:
                        try:
                            df_temp = xl.parse(h, nrows=5, dtype=str)
                            cols_temp = [str(c).strip() for c in df_temp.columns]
                            if col_dni in cols_temp and col_pago in cols_temp:
                                hoja_cargada = h
                                df = xl.parse(h, dtype=str)
                                print(f">> Hoja de pagos detectada automaticamente: '{hoja_cargada}'")
                                break
                        except Exception:
                            continue

                # 4. Si ninguna hoja coincide con ambas columnas, cargar la primera para reportar error con contexto
                if df is None:
                    hoja_cargada = nombres_hojas[0]
                    df = xl.parse(hoja_cargada, dtype=str)
                    print(f">> ADVERTENCIA: No se detecto automaticamente la hoja de pagos entre: {nombres_hojas}")
        except Exception as e:
            # Fallback en caso de HTML disfrazado de xls
            try:
                df = pd.read_html(ruta, decimal=",", thousands=".")[0]
                df = df.astype(str)
            except Exception as e_html:
                print(f"ERROR critico leyendo el archivo Excel: {e} | Fallback HTML: {e_html}")
                sys.exit(1)
    else:
        try:
            df = pd.read_excel(ruta, dtype=str)
        except Exception:
            df = pd.read_html(ruta, decimal=",", thousands=".")[0]
            df = df.astype(str)

    df.columns = df.columns.astype(str).str.strip()

    if col_dni not in df.columns or col_pago not in df.columns:
        print(f"ERROR: El reporte requiere las columnas '{col_dni}' y '{col_pago}'.")
        if hoja_cargada:
            print(f"Hoja leida: '{hoja_cargada}'")
        print(f"Columnas detectadas: {df.columns.tolist()}")
        if 'xl' in locals() and hasattr(xl, 'sheet_names'):
            print(f"Hojas disponibles en el archivo: {xl.sheet_names}")
        sys.exit(1)

    if col_fecha not in df.columns:
        df[col_fecha] = ""

    df["doc_match"] = normaliza_doc_match(df[col_dni])
    df["doc_rep"]   = limpia_doc(df[col_dni])
    df["_pago"] = pd.to_numeric(df[col_pago], errors="coerce").fillna(0)

    piv = df.groupby("doc_match", as_index=False).agg(
        {"_pago": "sum", col_fecha: "max", "doc_rep": _doc_mas_completo}
    ).rename(columns={"_pago": "monto_reporte", col_fecha: "fecha_reporte"})

    piv["fecha_reporte"] = piv["fecha_reporte"].apply(normaliza_fecha_str)

    return piv


# ─────────────────────────────────────────────
# 2) BASE DE DATOS  → pagos filtrados por campana Y por fecha de la campana
# ─────────────────────────────────────────────
def cargar_bd(carteras_str, campanas_ids):
    """
    campanas_ids : lista de str con los idCampana seleccionados.

    El query filtra pagos que:
      - Pertenezcan a las campanas seleccionadas (p.Campana_id IN ...)
      - La fecha_pago este dentro del rango (fecha_inicio ~ fecha_fin) de
        cada campana — esto evita que aparezcan pagos de meses anteriores
        que aun esten registrados bajo la misma campana en la BD.
    """
    ids = [c.strip() for c in campanas_ids]
    print(f">> Extrayendo pagos de la BD para campanas: {', '.join(ids)} ...")

    carteras_ids = [c.strip() for c in carteras_str.split(",")]
    filtro_carteras  = f"({', '.join(carteras_ids)})"
    filtro_campanas  = f"({', '.join(ids)})"

    query = f"""
        SELECT
            d.documento  AS documento,
            p.fecha_pago AS fecha_pago,
            CASE
                WHEN p.moneda = 'D' THEN ROUND(p.monto * p.tipo_cambio)
                ELSE p.monto
            END AS total_monto
        FROM pago AS p
        INNER JOIN campana AS ca ON ca.idCampana = p.Campana_id
        INNER JOIN cartera AS c  ON c.idCartera  = ca.Cartera_id
        INNER JOIN deudor  AS d  ON d.idDeudor   = p.Deudor_id
        WHERE c.idCartera  IN {filtro_carteras}
          AND p.Campana_id IN {filtro_campanas}
          AND p.fecha_pago >= ca.fecha_inicio
          AND p.fecha_pago <= ca.fecha_fin
          AND p.eliminado  = 0;
    """

    try:
        engine = get_engine()
        df = pd.read_sql(query, engine)
    except Exception as e:
        print(f"ERROR al consultar la base de datos: {e}")
        sys.exit(1)

    df["doc_match"] = normaliza_doc_match(df["documento"])
    df["doc_bd"]    = limpia_doc(df["documento"])
    df["total_monto"] = pd.to_numeric(df["total_monto"], errors="coerce").fillna(0)

    piv = df.groupby("doc_match", as_index=False).agg(
        {"total_monto": "sum", "fecha_pago": "max", "doc_bd": _doc_mas_completo}
    ).rename(columns={"total_monto": "monto_bd", "fecha_pago": "fecha_bd"})

    return piv


# ─────────────────────────────────────────────
# 3) COMPARACION (BUSCARV en ambos sentidos)
# ─────────────────────────────────────────────
def comparar(rep, bd, tol):
    m = rep.merge(bd, on="doc_match", how="outer", indicator=True)
    m["monto_reporte"] = m["monto_reporte"].fillna(0)
    m["monto_bd"]      = m["monto_bd"].fillna(0)
    m["fecha_reporte"] = m["fecha_reporte"].fillna("")
    m["fecha_bd"]      = m["fecha_bd"].fillna("")
    m["diferencia"]    = (m["monto_reporte"] - m["monto_bd"]).round(2)
    m["abs_dif"]       = m["diferencia"].abs()

    # Documento original a mostrar:
    # Se elige el original mas completo (si uno conserva ceros a la izquierda o formato inicial)
    def elige_doc(row):
        bd_doc = str(row.get("doc_bd", "")).strip() if pd.notna(row.get("doc_bd")) else ""
        rep_doc = str(row.get("doc_rep", "")).strip() if pd.notna(row.get("doc_rep")) else ""
        if bd_doc == "nan": bd_doc = ""
        if rep_doc == "nan": rep_doc = ""
        if bd_doc and rep_doc:
            return bd_doc if len(bd_doc) >= len(rep_doc) else rep_doc
        return bd_doc or rep_doc or str(row.get("doc_match", ""))

    m["doc"] = m.apply(elige_doc, axis=1)

    def clasifica(r):
        if r["_merge"] == "left_only":
            return "SOLO EN REPORTE (no esta en BD)"
        if r["_merge"] == "right_only":
            return "SOLO EN BD (no esta en reporte)"
        if r["abs_dif"] <= tol:
            return "OK"
        return "MONTO DESIGUAL"

    m["estado"] = m.apply(clasifica, axis=1)
    return m


# ─────────────────────────────────────────────
def main():
    print("Iniciando validacion...")

    root = tk.Tk()
    root.withdraw()

    # 1. Seleccionar campanas
    campanas = seleccionar_campanas(root, CARTERAS)
    if not campanas:
        print("Operacion cancelada: no se selecciono ninguna campana.")
        return

    print(f"Campanas seleccionadas: {', '.join(campanas)}")

    # 2. Seleccionar archivo del reporte
    root.attributes("-topmost", True)
    print("Selecciona el archivo del reporte en la ventana emergente...")
    ruta_reporte = filedialog.askopenfilename(
        title="Selecciona el reporte del banco (.xls / .xlsx)",
        filetypes=[("Excel / CSV", "*.xls *.xlsx *.csv"), ("Todos", "*.*")]
    )
    if not ruta_reporte:
        print("Operacion cancelada: no se selecciono archivo.")
        return

    # 3. Cargar datos
    rep = cargar_reporte(ruta_reporte, CARTERAS)
    bd  = cargar_bd(CARTERAS, campanas)

    # 4. Comparar
    print(">> Comparando montos ...")
    res = comparar(rep, bd, TOLERANCIA)

    res = res.sort_values("doc").reset_index(drop=True)

    incidencias = res[res["estado"] != "OK"].copy()
    incidencias = incidencias.sort_values(["estado", "abs_dif"], ascending=[True, False])

    cols     = ["doc", "fecha_reporte", "fecha_bd", "monto_reporte", "monto_bd", "diferencia", "estado"]
    nombres  = {
        "doc": "Documento", "fecha_reporte": "Fecha Reporte", "fecha_bd": "Fecha BD",
        "monto_reporte": "Monto Reporte", "monto_bd": "Monto BD",
        "diferencia": "Diferencia", "estado": "Estado"
    }

    salida  = res[cols].rename(columns=nombres)
    inc_out = incidencias[cols].rename(columns=nombres)

    # 5. Guardar Excel en Escritorio
    escritorio = os.path.join(os.path.expanduser("~"), "Desktop")
    archivo    = os.path.join(escritorio, f"Validacion_Pagos_{datetime.today().strftime('%Y%m%d_%H%M%S')}.xlsx")

    with pd.ExcelWriter(archivo, engine="openpyxl") as w:
        salida.to_excel(w,  sheet_name="Comparacion_completa", index=False)
        inc_out.to_excel(w, sheet_name="Incidencias",          index=False)

        # Forzar columna Documento como TEXTO en ambas hojas (preserva ceros a la izquierda)
        for sheet_name in ["Comparacion_completa", "Incidencias"]:
            ws = w.sheets[sheet_name]
            # La columna Documento siempre es la primera columna (A)
            for cell in ws["A"][1:]:  # Saltar encabezado
                cell.number_format = "@"
                cell.value = str(cell.value) if cell.value is not None else ""

    # 6. Resumen en consola
    print("\n-------- RESUMEN --------")
    print(f"Documentos comparados : {len(res)}")
    print(f"OK                    : {(res['estado'] == 'OK').sum()}")
    print(f"Monto desigual        : {(res['estado'] == 'MONTO DESIGUAL').sum()}")
    print(f"Solo en reporte       : {(res['estado'].str.startswith('SOLO EN REPORTE')).sum()}")
    print(f"Solo en BD            : {(res['estado'].str.startswith('SOLO EN BD')).sum()}")
    print(f"\nArchivo generado: {archivo}")

    if not inc_out.empty:
        print("\nIncidencias a reportar:")
        print(inc_out.to_string(index=False))
    else:
        print("\nSin incidencias: todo cuadra dentro de la tolerancia.")


if __name__ == "__main__":
    main()
