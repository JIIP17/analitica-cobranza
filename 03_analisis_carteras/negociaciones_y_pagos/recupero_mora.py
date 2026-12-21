import pandas as pd
import numpy as np
from db_config import get_engine
from datetime import datetime
import tkinter as tk
from tkinter import messagebox
import os
import sys

# ─────────────────────────────────────────────
# CONFIGURACIÓN
# ─────────────────────────────────────────────
CARTERAS = "1"  # Cartera_H = 1 (puedes poner múltiples: "1,8,13")

# Tramos de mora según imagen de referencia (Cartera_H)
TRAMOS_MORA = [
    (0,    1,    "< 1 año"),
    (1,    2,    "1 a 2"),
    (2,    4,    "2 a 4"),
    (4,    6,    "4 a 6"),
    (6,    8,    "6 a 8"),
    (8,    10,   "8 a 10"),
    (10,   9999, "10 a +"),
]

def anios_mora_a_tramo(anios):
    """Convierte años de mora (float) al tramo correspondiente."""
    for lo, hi, label in TRAMOS_MORA:
        if lo <= anios < hi:
            return label
    return "10 a +"

# ─────────────────────────────────────────────
# SELECTOR DE CAMPAÑA (igual que Generar_Tabla)
# ─────────────────────────────────────────────
def seleccionar_campana(carteras_str):
    """
    Muestra ventana tkinter con las campañas disponibles.
    Retorna dict con {idCampana, nombre, fecha_inicio, fecha_fin} o None si cancela.
    Permite selección MÚLTIPLE para acumular rangos de campaña.
    """
    carteras_ids = [c.strip() for c in carteras_str.split(",")]
    filtro_carteras = f"({', '.join(carteras_ids)})"

    print(">> Consultando campañas disponibles en la BD...")
    try:
        engine = get_engine()
        df_camp = pd.read_sql(
            f"""SELECT idCampana, nombre, activo, fecha_inicio, fecha_fin
                FROM campana
                WHERE Cartera_id IN {filtro_carteras}
                  AND eliminado = 0
                ORDER BY idCampana DESC;""",
            engine
        )
    except Exception as e:
        print(f"❌ Error al consultar campañas: {e}")
        input("Presione Enter para salir...")
        return None

    if df_camp.empty:
        print("⚠️ No se encontraron campañas para esta cartera.")
        input("Presione Enter para salir...")
        return None

    resultado = [None]

    root = tk.Tk()
    root.withdraw()

    top = tk.Toplevel(root)
    top.title("Reporte Recuperos - Seleccionar Campaña")
    top.resizable(False, False)
    top.attributes("-topmost", True)

    sw = top.winfo_screenwidth()
    sh = top.winfo_screenheight()
    ww, wh = 600, 520
    top.geometry(f"{ww}x{wh}+{(sw - ww) // 2}+{(sh - wh) // 2}")

    tk.Label(top, text="📋  Reporte de Recuperos por Años de Mora",
             font=("Segoe UI", 12, "bold"), pady=8, fg="#1E293B").pack()
    tk.Label(top, text="Selecciona la campaña a consultar:",
             font=("Segoe UI", 10), fg="#475569").pack()
    tk.Label(top, text="Verde = Activa  |  Amarillo = Inactiva",
             font=("Segoe UI", 8), fg="#94A3B8").pack()

    frame_filtro = tk.LabelFrame(top, text="Filtrar campañas", padx=8, pady=4,
                                  font=("Segoe UI", 9))
    frame_filtro.pack(fill=tk.X, padx=12, pady=(4, 2))
    filtro_var = tk.StringVar(value="Todas")

    frame_lista = tk.Frame(top)
    frame_lista.pack(padx=12, pady=4, fill=tk.BOTH, expand=True)

    sb = tk.Scrollbar(frame_lista, orient=tk.VERTICAL)
    sb.pack(side=tk.RIGHT, fill=tk.Y)

    listbox = tk.Listbox(
        frame_lista,
        selectmode=tk.SINGLE,
        yscrollcommand=sb.set,
        font=("Courier New", 9),
        activestyle="none",
    )
    listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.config(command=listbox.yview)

    ids_visibles = []

    def refresh_lista():
        listbox.delete(0, tk.END)
        ids_visibles.clear()
        modo = filtro_var.get()
        for _, row in df_camp.iterrows():
            if modo == "Activas"   and row["activo"] != 1:
                continue
            if modo == "Inactivas" and row["activo"] == 1:
                continue
            estado = "Activa" if row["activo"] == 1 else "Inactiva"
            f_ini = str(row["fecha_inicio"])[:10] if pd.notna(row["fecha_inicio"]) else "---"
            f_fin = str(row["fecha_fin"])[:10]    if pd.notna(row["fecha_fin"])    else "---"
            texto = f"{int(row['idCampana']):>5} | {str(row['nombre']):<30} [{estado}]  {f_ini} ~ {f_fin}"
            listbox.insert(tk.END, texto)
            ids_visibles.append(int(row["idCampana"]))
            color = "#d4edda" if row["activo"] == 1 else "#fff3cd"
            listbox.itemconfig(tk.END, bg=color)

    for opcion in ["Todas", "Activas", "Inactivas"]:
        tk.Radiobutton(
            frame_filtro, text=opcion,
            variable=filtro_var, value=opcion,
            command=refresh_lista,
            font=("Segoe UI", 9)
        ).pack(side=tk.LEFT, padx=6)

    refresh_lista()

    def confirmar():
        indices = listbox.curselection()
        if not indices:
            messagebox.showwarning("Sin selección",
                                   "Debes seleccionar una campaña.", parent=top)
            return
        idx = indices[0]
        camp_id = ids_visibles[idx]
        row = df_camp[df_camp["idCampana"] == camp_id].iloc[0]
        resultado[0] = {
            "idCampana"   : int(row["idCampana"]),
            "nombre"      : str(row["nombre"]),
            "fecha_inicio": str(row["fecha_inicio"])[:10] if pd.notna(row["fecha_inicio"]) else None,
            "fecha_fin"   : str(row["fecha_fin"])[:10]    if pd.notna(row["fecha_fin"])    else None,
        }
        top.destroy()

    def cancelar():
        top.destroy()

    frame_btn = tk.Frame(top)
    frame_btn.pack(pady=10)
    tk.Button(frame_btn, text="✔  Confirmar",
              command=confirmar,
              bg="#2563EB", fg="white",
              font=("Segoe UI", 10, "bold"), pady=6, padx=14).pack(side=tk.LEFT, padx=8)
    tk.Button(frame_btn, text="✖  Cancelar",
              command=cancelar,
              bg="#EF4444", fg="white",
              font=("Segoe UI", 10, "bold"), pady=6, padx=14).pack(side=tk.LEFT, padx=8)

    top.protocol("WM_DELETE_WINDOW", cancelar)
    root.wait_window(top)
    root.destroy()
    return resultado[0]


# ─────────────────────────────────────────────
# CONSULTA PRINCIPAL DE RECUPEROS
# ─────────────────────────────────────────────
def obtener_recuperos(camp_id, fecha_inicio, fecha_fin):
    """
    Extrae todos los pagos de la campaña con detalle por operación.
    Años de mora = TIMESTAMPDIFF(YEAR, FechVenc, fecha_pago) desde obligacioncartera.
    Si FechVenc no existe o es inválida, se usa dias_mora directamente (campo
    que en esta BD almacena años de mora, no días).
    """
    engine = get_engine()

    query = f"""
        SELECT
            d.documento                                         AS DNI,
            o.nrooperacion                                      AS Nrooperacion,
            o.operacion                                         AS Operacion,
            p.fecha_pago                                        AS Fecha_Pago,
            ROUND(
                CASE WHEN p.moneda = 'D'
                     THEN p.monto * p.tipo_cambio
                     ELSE p.monto
                END, 2
            )                                                   AS Pago,
            o.dias_mora                                         AS Anios_Mora_Num,
            d.razon_social                                      AS NombreDeudor,
            ca.nombre                                           AS Campana,
            c.nombre                                            AS Cartera
        FROM pago p
        INNER JOIN campana  ca  ON ca.idCampana   = p.Campana_id
        INNER JOIN cartera  c   ON c.idCartera    = ca.Cartera_id
        INNER JOIN obligacion o ON o.idObligacion = p.Obligacion_id
        INNER JOIN deudor   d   ON d.idDeudor     = p.Deudor_id
        WHERE ca.idCampana = {camp_id}
          AND p.fecha_pago >= '{fecha_inicio}'
          AND p.fecha_pago <= '{fecha_fin}'
          AND p.eliminado  = 0
        ORDER BY d.documento, o.nrooperacion, p.fecha_pago
    """
    print("   Ejecutando consulta de recuperos...")
    df = pd.read_sql(query, engine)
    return df


# ─────────────────────────────────────────────
# GENERAR EXCEL
# ─────────────────────────────────────────────
def guardar_excel(df, campana_info):
    """Genera el archivo Excel con formato y lo guarda en el escritorio."""

    camp_nombre = campana_info["nombre"]
    fecha_hoy   = datetime.today().strftime("%Y%m%d")

    # Nombre limpio para el archivo
    nombre_archivo = f"Recupero_{camp_nombre.replace(' ', '_')}_{fecha_hoy}.xlsx"

    # Guardar en Descargas
    carpeta_script = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Downloads")
    ruta_excel = os.path.join(carpeta_script, nombre_archivo)

    # ── Calcular tramo de mora (Anios_Mora_Num viene como int/float desde SQL)
    df["Anios_Mora_Num"] = pd.to_numeric(df["Anios_Mora_Num"], errors="coerce").fillna(0)
    df["Años_Mora"] = df["Anios_Mora_Num"].apply(anios_mora_a_tramo)

    # ── Columnas de salida
    cols_salida = ["DNI", "Nrooperacion", "Operacion", "Fecha_Pago",
                   "Pago", "Anios_Mora_Num", "Años_Mora",
                   "NombreDeudor", "Campana", "Cartera"]
    cols_disponibles = [c for c in cols_salida if c in df.columns]
    df_out = df[cols_disponibles].copy()

    # ── Resumen por tramo de mora
    resumen = (
        df_out.groupby("Años_Mora", sort=False)
        .agg(
            Nro_Operaciones=("Nrooperacion", "nunique"),
            Nro_Pagos=("Pago", "count"),
            Total_Pagado=("Pago", "sum"),
        )
        .reset_index()
    )
    # Ordenar resumen según tramos
    orden_tramos = [t[2] for t in TRAMOS_MORA]
    resumen["_orden"] = resumen["Años_Mora"].map(
        {t: i for i, t in enumerate(orden_tramos)}
    )
    resumen = resumen.sort_values("_orden").drop(columns=["_orden"])
    resumen["Total_Pagado"] = resumen["Total_Pagado"].round(2)

    # ── Totales
    total_row = pd.DataFrame([{
        "Años_Mora": "TOTAL",
        "Nro_Operaciones": resumen["Nro_Operaciones"].sum(),
        "Nro_Pagos": resumen["Nro_Pagos"].sum(),
        "Total_Pagado": round(resumen["Total_Pagado"].sum(), 2),
    }])
    resumen_con_total = pd.concat([resumen, total_row], ignore_index=True)

    print(f"   Guardando Excel en: {ruta_excel}")

    with pd.ExcelWriter(ruta_excel, engine="xlsxwriter") as writer:
        workbook = writer.book

        # ── ESTILOS ──
        fmt_titulo = workbook.add_format({
            "bold": True, "font_size": 14, "font_color": "#FFFFFF",
            "bg_color": "#1E40AF", "align": "center", "valign": "vcenter",
            "border": 0,
        })
        fmt_subtitulo = workbook.add_format({
            "bold": True, "font_size": 11, "font_color": "#1E293B",
            "bg_color": "#EFF6FF", "align": "left", "valign": "vcenter",
        })
        fmt_header = workbook.add_format({
            "bold": True, "font_size": 10, "font_color": "#FFFFFF",
            "bg_color": "#2563EB", "align": "center", "valign": "vcenter",
            "border": 1, "border_color": "#BFDBFE",
        })
        fmt_header_res = workbook.add_format({
            "bold": True, "font_size": 10, "font_color": "#FFFFFF",
            "bg_color": "#1D4ED8", "align": "center", "valign": "vcenter",
            "border": 1, "border_color": "#BFDBFE",
        })
        fmt_row_par = workbook.add_format({
            "font_size": 9, "bg_color": "#F8FAFC", "border": 1,
            "border_color": "#E2E8F0", "valign": "vcenter",
        })
        fmt_row_impar = workbook.add_format({
            "font_size": 9, "bg_color": "#FFFFFF", "border": 1,
            "border_color": "#E2E8F0", "valign": "vcenter",
        })
        fmt_money_par = workbook.add_format({
            "font_size": 9, "bg_color": "#F8FAFC", "border": 1,
            "border_color": "#E2E8F0", "num_format": "#,##0.00",
            "align": "right", "valign": "vcenter",
        })
        fmt_money_impar = workbook.add_format({
            "font_size": 9, "bg_color": "#FFFFFF", "border": 1,
            "border_color": "#E2E8F0", "num_format": "#,##0.00",
            "align": "right", "valign": "vcenter",
        })
        fmt_total_label = workbook.add_format({
            "bold": True, "font_size": 10, "font_color": "#1E3A8A",
            "bg_color": "#DBEAFE", "border": 1, "border_color": "#93C5FD",
            "align": "center", "valign": "vcenter",
        })
        fmt_total_num = workbook.add_format({
            "bold": True, "font_size": 10, "font_color": "#1E3A8A",
            "bg_color": "#DBEAFE", "border": 1, "border_color": "#93C5FD",
            "num_format": "#,##0.00", "align": "right", "valign": "vcenter",
        })
        fmt_total_int = workbook.add_format({
            "bold": True, "font_size": 10, "font_color": "#1E3A8A",
            "bg_color": "#DBEAFE", "border": 1, "border_color": "#93C5FD",
            "align": "center", "valign": "vcenter",
        })
        fmt_tramo = workbook.add_format({
            "bold": True, "font_size": 9, "font_color": "#1D4ED8",
            "bg_color": "#EFF6FF", "border": 1, "border_color": "#BFDBFE",
            "align": "center", "valign": "vcenter",
        })
        fmt_tramo_impar = workbook.add_format({
            "bold": True, "font_size": 9, "font_color": "#1D4ED8",
            "bg_color": "#FFFFFF", "border": 1, "border_color": "#BFDBFE",
            "align": "center", "valign": "vcenter",
        })
        fmt_date = workbook.add_format({
            "font_size": 9, "bg_color": "#F8FAFC", "border": 1,
            "border_color": "#E2E8F0", "num_format": "dd/mm/yyyy",
            "align": "center", "valign": "vcenter",
        })
        fmt_date_impar = workbook.add_format({
            "font_size": 9, "bg_color": "#FFFFFF", "border": 1,
            "border_color": "#E2E8F0", "num_format": "dd/mm/yyyy",
            "align": "center", "valign": "vcenter",
        })

        # ════════════════════════════════════════════════════
        # HOJA 1: RESUMEN POR TRAMO DE MORA
        # ════════════════════════════════════════════════════
        ws_res = workbook.add_worksheet("Resumen por Mora")
        writer.sheets["Resumen por Mora"] = ws_res

        ws_res.set_zoom(110)
        ws_res.hide_gridlines(2)
        ws_res.set_row(0, 36)
        ws_res.set_row(1, 20)
        ws_res.set_row(2, 20)

        ws_res.merge_range("A1:D1", f"REPORTE DE RECUPEROS — {camp_nombre.upper()}", fmt_titulo)
        ws_res.write("A2", f"Cartera: {df_out['Cartera'].iloc[0] if not df_out.empty else ''}", fmt_subtitulo)
        ws_res.write("A3", f"Período: {campana_info['fecha_inicio']} → {campana_info['fecha_fin']}   |   Generado: {datetime.today().strftime('%d/%m/%Y %H:%M')}", fmt_subtitulo)

        headers_res = ["Años de Mora", "Nro Operaciones", "Nro Pagos", "Total Pagado (S/)"]
        ws_res.set_column("A:A", 20)
        ws_res.set_column("B:B", 18)
        ws_res.set_column("C:C", 14)
        ws_res.set_column("D:D", 20)

        fila_res = 4
        for col_i, h in enumerate(headers_res):
            ws_res.write(fila_res, col_i, h, fmt_header_res)

        fila_res += 1
        for i, row_data in resumen_con_total.iterrows():
            es_total = row_data["Años_Mora"] == "TOTAL"
            es_par   = i % 2 == 0

            if es_total:
                ws_res.write(fila_res, 0, row_data["Años_Mora"], fmt_total_label)
                ws_res.write(fila_res, 1, int(row_data["Nro_Operaciones"]), fmt_total_int)
                ws_res.write(fila_res, 2, int(row_data["Nro_Pagos"]), fmt_total_int)
                ws_res.write(fila_res, 3, float(row_data["Total_Pagado"]), fmt_total_num)
            else:
                f_tramo = fmt_tramo if es_par else fmt_tramo_impar
                f_num   = fmt_money_par if es_par else fmt_money_impar
                f_row   = fmt_row_par  if es_par else fmt_row_impar
                ws_res.write(fila_res, 0, row_data["Años_Mora"], f_tramo)
                ws_res.write(fila_res, 1, int(row_data["Nro_Operaciones"]), f_row)
                ws_res.write(fila_res, 2, int(row_data["Nro_Pagos"]), f_row)
                ws_res.write(fila_res, 3, float(row_data["Total_Pagado"]), f_num)
            fila_res += 1

        # ════════════════════════════════════════════════════
        # HOJA 2: DETALLE DE PAGOS
        # ════════════════════════════════════════════════════
        ws_det = workbook.add_worksheet("Detalle Pagos")
        writer.sheets["Detalle Pagos"] = ws_det

        ws_det.set_zoom(95)
        ws_det.hide_gridlines(2)
        ws_det.set_row(0, 36)
        ws_det.set_row(1, 20)
        ws_det.set_row(2, 20)

        ws_det.merge_range(
            "A1:I1",
            f"DETALLE DE RECUPEROS — {camp_nombre.upper()}",
            fmt_titulo
        )
        ws_det.write("A2", f"Cartera: {df_out['Cartera'].iloc[0] if not df_out.empty else ''}", fmt_subtitulo)
        ws_det.write(
            "A3",
            f"Período: {campana_info['fecha_inicio']} → {campana_info['fecha_fin']}   |   Total registros: {len(df_out):,}   |   Generado: {datetime.today().strftime('%d/%m/%Y %H:%M')}",
            fmt_subtitulo
        )

        # Columnas a mostrar en detalle
        cols_det   = ["DNI", "Nrooperacion", "Operacion", "NombreDeudor", "Fecha_Pago", "Pago", "Anios_Mora_Num", "Años_Mora"]
        anchos_det = [14,    22,             18,          28,              14,           14,     14,               14]
        letras_col = ["A",  "B",            "C",         "D",             "E",          "F",    "G",              "H"]

        header_labels = {
            "Pago":           "Pago (S/)",
            "Anios_Mora_Num": "Años Mora (Num)",
            "Años_Mora":      "Años Mora",
        }

        for j, (col, ancho, letra) in enumerate(zip(cols_det, anchos_det, letras_col)):
            ws_det.set_column(f"{letra}:{letra}", ancho)
            label = header_labels.get(col, col.replace("_", " "))
            ws_det.write(3, j, label, fmt_header)

        money_cols   = {"Pago"}
        date_cols    = {"Fecha_Pago"}
        decimal_cols = {"Anios_Mora_Num"}
        mora_cols    = {"Años_Mora"}

        fmt_decimal_par = workbook.add_format({
            "font_size": 9, "bg_color": "#F8FAFC", "border": 1,
            "border_color": "#E2E8F0", "num_format": "0.0",
            "align": "center", "valign": "vcenter",
        })
        fmt_decimal_impar = workbook.add_format({
            "font_size": 9, "bg_color": "#FFFFFF", "border": 1,
            "border_color": "#E2E8F0", "num_format": "0.0",
            "align": "center", "valign": "vcenter",
        })

        cols_det_disponibles = [c for c in cols_det if c in df_out.columns]
        for i, (_, row_data) in enumerate(df_out[cols_det_disponibles].iterrows()):
            fila = i + 4
            es_par = i % 2 == 0
            for j, col in enumerate(cols_det_disponibles):
                val = row_data[col]
                if col in money_cols:
                    fmt = fmt_money_par if es_par else fmt_money_impar
                    ws_det.write(fila, j, float(val) if pd.notna(val) else 0, fmt)
                elif col in date_cols:
                    fmt = fmt_date if es_par else fmt_date_impar
                    if pd.notna(val) and str(val) not in ("", "NaT", "None"):
                        ws_det.write(fila, j, val, fmt)
                    else:
                        ws_det.write(fila, j, "", fmt)
                elif col in decimal_cols:
                    fmt = fmt_decimal_par if es_par else fmt_decimal_impar
                    ws_det.write(fila, j, float(val) if pd.notna(val) else 0, fmt)
                elif col in mora_cols:
                    fmt_m = fmt_tramo if es_par else fmt_tramo_impar
                    ws_det.write(fila, j, str(val), fmt_m)
                else:
                    fmt_r = fmt_row_par if es_par else fmt_row_impar
                    ws_det.write(fila, j, str(val) if pd.notna(val) else "", fmt_r)

        ws_det.freeze_panes(4, 0)
        ws_det.autofilter(3, 0, 3 + len(df_out) - 1, len(cols_det_disponibles) - 1)

    return ruta_excel


# ─────────────────────────────────────────────
# FUNCIÓN PRINCIPAL
# ─────────────────────────────────────────────
def main():
    print("=" * 60)
    print("  REPORTE DE RECUPEROS — AÑOS DE MORA")
    print("=" * 60)

    # 1. Seleccionar campaña
    campana = seleccionar_campana(CARTERAS)
    if campana is None:
        print("❌ No se seleccionó ninguna campaña. Saliendo...")
        input("Presione Enter para salir...")
        return

    print(f"\n✅ Campaña: [{campana['idCampana']}] {campana['nombre']}")
    print(f"   Período: {campana['fecha_inicio']} → {campana['fecha_fin']}")

    fecha_inicio = campana["fecha_inicio"] or datetime.today().replace(day=1).strftime("%Y-%m-%d")
    fecha_fin    = campana["fecha_fin"]    or datetime.today().strftime("%Y-%m-%d")
    camp_id      = campana["idCampana"]

    # 2. Obtener datos de recuperos
    print("\n▶ Extrayendo pagos de la BD...")
    df = obtener_recuperos(camp_id, fecha_inicio, fecha_fin)

    if df.empty:
        print("⚠️  No se encontraron pagos para este período/campaña.")
        input("Presione Enter para salir...")
        return

    print(f"   {len(df):,} registros encontrados | {df['Nrooperacion'].nunique():,} operaciones únicas")

    # Resumen rápido por tramo
    df["Anios_Mora_Num"] = pd.to_numeric(df["Anios_Mora_Num"], errors="coerce").fillna(0)
    df["Años_Mora"] = df["Anios_Mora_Num"].apply(anios_mora_a_tramo)
    print("\n📊 Resumen por Años de Mora:")
    resumen_q = df.groupby("Años_Mora")["Pago"].agg(["count", "sum"]).rename(
        columns={"count": "Pagos", "sum": "Total_S/"}
    )
    # Ordenar
    orden = {t[2]: i for i, t in enumerate(TRAMOS_MORA)}
    resumen_q["_ord"] = resumen_q.index.map(lambda x: orden.get(x, 99))
    resumen_q = resumen_q.sort_values("_ord").drop(columns=["_ord"])
    resumen_q["Total_S/"] = resumen_q["Total_S/"].apply(lambda x: f"S/ {x:,.2f}")
    print(resumen_q.to_string())

    # 3. Generar Excel
    print("\n▶ Generando archivo Excel...")
    ruta = guardar_excel(df, campana)

    print(f"\n{'='*60}")
    print(f"✅ Excel generado correctamente:")
    print(f"   {ruta}")
    print(f"{'='*60}\n")

    # Abrir automáticamente
    try:
        os.startfile(ruta)
    except Exception:
        pass

    input("Presione Enter para salir...")


if __name__ == "__main__":
    main()
