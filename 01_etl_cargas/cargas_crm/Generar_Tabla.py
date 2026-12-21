import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.ticker import FuncFormatter
import tempfile
import os
import numpy as np
import matplotlib.dates as mdates
from db_config import get_engine
from datetime import datetime
import tkinter as tk
from tkinter import messagebox

# ─────────────────────────────────────────────
# CONFIGURACIÓN  (ajusta solo esto)
# ─────────────────────────────────────────────
CARTERAS = "19"  # IDs de carteras (ej. "1" Cartera_H, "19" Cartera_C, "50" CARTERA_B, "57" COD_AX)

try:
    from scipy.interpolate import PchipInterpolator
    has_scipy = True
except ImportError:
    has_scipy = False

# ─────────────────────────────────────────────
# SELECTOR DE CAMPAÑA
# ─────────────────────────────────────────────
def seleccionar_campana(carteras_str):
    """
    Muestra ventana tkinter con las campañas disponibles para la cartera.
    Retorna dict con {idCampana, nombre, fecha_inicio, fecha_fin} o None si cancela.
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
    root.withdraw()  # Ocultar ventana principal

    top = tk.Toplevel(root)
    top.title("Seleccionar Campaña")
    top.resizable(False, False)
    top.attributes("-topmost", True)

    sw = top.winfo_screenwidth()
    sh = top.winfo_screenheight()
    ww, wh = 560, 480
    top.geometry(f"{ww}x{wh}+{(sw - ww) // 2}+{(sh - wh) // 2}")

    tk.Label(top, text="Selecciona la campaña a consultar:",
             font=("Arial", 11, "bold"), pady=8).pack()
    tk.Label(top, text="Verde = Activa  |  Amarillo = Inactiva",
             font=("Arial", 8), fg="gray").pack()

    # ── Filtro por estado ─────────────────────────────────────────
    frame_filtro = tk.LabelFrame(top, text="Mostrar campañas", padx=8, pady=4)
    frame_filtro.pack(fill=tk.X, padx=12, pady=(4, 2))
    filtro_var = tk.StringVar(value="Todas")

    # ── Listbox ───────────────────────────────────────────────────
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

    ids_visibles = []  # idCampana por posición en listbox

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
            command=refresh_lista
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
    frame_btn.pack(pady=8)
    tk.Button(frame_btn, text="✔  Confirmar",
              command=confirmar,
              bg="#4CAF50", fg="white",
              font=("Arial", 10, "bold"), pady=5, padx=12).pack(side=tk.LEFT, padx=6)
    tk.Button(frame_btn, text="✖  Cancelar",
              command=cancelar,
              bg="#e74c3c", fg="white",
              font=("Arial", 10, "bold"), pady=5, padx=12).pack(side=tk.LEFT, padx=6)

    top.protocol("WM_DELETE_WINDOW", cancelar)
    root.wait_window(top)
    root.destroy()
    return resultado[0]


# ─────────────────────────────────────────────
# FUNCIÓN PRINCIPAL
# ─────────────────────────────────────────────
def generar_tabla():
    print(f"▶ Extrayendo pagos de la BD para la Cartera ID: {CARTERAS} ...")
    
    # Preparar el query
    try:
        carteras_tupla = tuple(map(int, str(CARTERAS).split(',')))
    except ValueError:
        print("❌ Error: Formato de CARTERAS inválido. Usa números separados por coma.")
        input("Presione Enter para salir...")
        return

    # ── Selección de campaña ──────────────────────────────────────
    campana = seleccionar_campana(CARTERAS)
    if campana is None:
        print("❌ No se seleccionó ninguna campaña. Saliendo...")
        input("Presione Enter para salir...")
        return

    print(f"✅ Campaña seleccionada: [{campana['idCampana']}] {campana['nombre']}")
    print(f"   Período: {campana['fecha_inicio']} → {campana['fecha_fin']}")

    # Usar fechas de la campaña como rango de filtro
    fecha_inicio_mes = campana["fecha_inicio"] if campana["fecha_inicio"] else datetime.today().replace(day=1).strftime('%Y-%m-%d')
    fecha_fin_mes    = campana["fecha_fin"]    if campana["fecha_fin"]    else datetime.today().strftime('%Y-%m-%d')
    camp_id          = campana["idCampana"]
    camp_nombre      = campana["nombre"]

    filtro_carteras = f"({', '.join(map(str, carteras_tupla))})"

    engine = get_engine()
    
    # Filtrar por la campaña seleccionada y su rango de fechas
    query = f'''
        SELECT
            DATE(p.fecha_pago) AS fecha_pago,
            c.nombre AS Cartera,
            SUM(CASE 
                WHEN p.moneda = 'D' THEN ROUND(p.monto * p.tipo_cambio)
                ELSE p.monto
            END) AS total_monto
        FROM pago AS p
        INNER JOIN campana AS ca ON ca.idCampana = p.Campana_id
        INNER JOIN cartera AS c ON c.idCartera = ca.Cartera_id
        WHERE ca.idCampana = {camp_id}
          AND p.fecha_pago >= '{fecha_inicio_mes}'
          AND p.fecha_pago <= '{fecha_fin_mes}'
          AND p.eliminado = 0
        GROUP BY DATE(p.fecha_pago), c.nombre
    '''
    
    try:
        df = pd.read_sql(query, engine)
    except Exception as e:
        print(f"❌ Error al conectar o consultar la base de datos: {e}")
        input("Presione Enter para salir...")
        return
        
    if df.empty:
        print("⚠️ No se encontraron pagos para este mes en la cartera indicada.")
        input("Presione Enter para salir...")
        return

    df['fecha_pago'] = pd.to_datetime(df['fecha_pago'])
    summary = df.groupby('fecha_pago')['total_monto'].sum().reset_index()
    total_general = summary['total_monto'].sum()

    # Obtener el nombre del mes (usamos el mes de inicio de la campaña)
    meses = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    mes_num = pd.to_datetime(fecha_inicio_mes).month
    mes_nombre = meses[mes_num]

    # Obtener nombre de la cartera
    nombre_cartera = str(df['Cartera'].iloc[0]) if 'Cartera' in df.columns else ""
    if nombre_cartera == "Cartera_C Masiva":
        nombre_cartera = "Cartera_R"

    # Formatear mostrando fecha completa
    summary['DÍA'] = summary['fecha_pago'].apply(lambda x: x.strftime("%d/%m/%Y"))
    summary['RECAUDO'] = summary['total_monto'].apply(lambda x: f"S/ {x:,.2f}")

    total_row = pd.DataFrame([{'DÍA': 'TOTAL', 'RECAUDO': f"S/ {total_general:,.2f}"}])
    table_data = pd.concat([summary[['DÍA', 'RECAUDO']], total_row], ignore_index=True)

    # 1. FIGURA Y FONDO GLOBAL
    fig = plt.figure(figsize=(13, 7.5)) # Mas ancho para evitar colisiones
    bg_color = '#F4F6F8' 
    fig.patch.set_facecolor(bg_color)
    
    # Titulos principales
    fig.text(0.04, 0.93, f"Resumen de Recaudación - {mes_nombre}", fontsize=24, fontweight='bold', color='#1E293B', fontfamily='Segoe UI')
    fig.text(0.04, 0.88, f"{nombre_cartera}  ·  {camp_nombre}", fontsize=13, color='#64748B', fontfamily='Segoe UI')
    
    # Cuadro de Total Acumulado arriba a la derecha
    fig.text(0.96, 0.90, f"Total Acumulado:   S/ {total_general:,.2f}", 
             fontsize=14, fontweight='bold', color='#1E40AF', fontfamily='Segoe UI',
             ha='right', va='center',
             bbox=dict(facecolor='#FFFFFF', edgecolor='#E2E8F0', boxstyle='round,pad=0.8', linewidth=1.5))
    
    # Layout general - wspace aumentado a 0.20 para dar espacio a los numeros del eje Y
    gs = gridspec.GridSpec(1, 2, width_ratios=[1, 1.5], wspace=0.20)
    gs.update(top=0.80, bottom=0.12, left=0.04, right=0.96)

    # ==========================
    # 2. TABLA (Izquierda)
    # ==========================
    ax_table_bg = plt.subplot(gs[0])
    ax_table_bg.set_facecolor('#FFFFFF')
    ax_table_bg.spines['top'].set_color('#E2E8F0')
    ax_table_bg.spines['bottom'].set_color('#E2E8F0')
    ax_table_bg.spines['left'].set_color('#E2E8F0')
    ax_table_bg.spines['right'].set_color('#E2E8F0')
    ax_table_bg.spines['top'].set_linewidth(1.5)
    ax_table_bg.spines['bottom'].set_linewidth(1.5)
    ax_table_bg.spines['left'].set_linewidth(1.5)
    ax_table_bg.spines['right'].set_linewidth(1.5)
    ax_table_bg.set_xticks([])
    ax_table_bg.set_yticks([])

    # Insertar tabla
    table = ax_table_bg.table(
        cellText=table_data.values,
        colLabels=table_data.columns,
        cellLoc='right',
        loc='center',
        bbox=[0, 0, 1, 1]
    )
    table.auto_set_font_size(False)
    table.set_fontsize(11)

    # Colores modernos (Azules)
    header_bg = '#2563EB'      
    header_text = '#FFFFFF'
    row_bg = '#FFFFFF'
    alt_row_bg = '#F8FAFC'     
    border_color = '#E2E8F0'

    for (row, col), cell in table.get_celld().items():
        cell.set_linewidth(1.0)
        cell.set_edgecolor(border_color)
        
        if row == 0:
            cell.set_facecolor(header_bg)
            cell.set_text_props(weight='bold', color=header_text, fontfamily='Segoe UI')
            cell.set_text_props(ha='left' if col == 0 else 'right')
        else:
            bg_color = alt_row_bg if (row - 1) % 2 else row_bg
            weight = 'bold' if row == len(table_data) else 'normal'
            text_color = '#1E40AF' if row == len(table_data) else '#334155'
            
            cell.set_facecolor(bg_color)
            cell.set_text_props(ha='left' if col == 0 else 'right', fontfamily='Segoe UI', color=text_color, weight=weight)
            
            if row == len(table_data):
                cell.set_facecolor('#EFF6FF') 
                
    # ==========================
    # 3. GRÁFICA (Derecha)
    # ==========================
    ax_chart = plt.subplot(gs[1])
    ax_chart.set_facecolor('#FFFFFF')
    ax_chart.spines['top'].set_color('#E2E8F0')
    ax_chart.spines['bottom'].set_color('#E2E8F0')
    ax_chart.spines['left'].set_color('#E2E8F0')
    ax_chart.spines['right'].set_color('#E2E8F0')
    ax_chart.spines['top'].set_linewidth(1.5)
    ax_chart.spines['bottom'].set_linewidth(1.5)
    ax_chart.spines['left'].set_linewidth(1.5)
    ax_chart.spines['right'].set_linewidth(1.5)
    
    # Margen interno
    ax_chart.margins(x=0.05, y=0.1)

    fechas = summary['fecha_pago']
    montos = summary['total_monto'].values
    
    fechas_num = mdates.date2num(fechas)

    # Curva suave usando PchipInterpolator para evitar que la curva sobrepase los puntos (overshoot)
    if has_scipy and len(fechas_num) >= 4:
        if len(np.unique(fechas_num)) == len(fechas_num):
            idx = np.argsort(fechas_num)
            f_num_sorted = fechas_num[idx]
            m_sorted = montos[idx]
            
            spline = PchipInterpolator(f_num_sorted, m_sorted)
            fechas_smooth_num = np.linspace(f_num_sorted.min(), f_num_sorted.max(), 300)
            montos_smooth = spline(fechas_smooth_num)
            fechas_smooth = mdates.num2date(fechas_smooth_num)
        else:
            fechas_smooth = fechas
            montos_smooth = montos
    else:
        fechas_smooth = fechas
        montos_smooth = montos
        
    montos_smooth = np.maximum(montos_smooth, 0)
    
    # Linea y area
    ax_chart.plot(fechas_smooth, montos_smooth, color='#3B82F6', linewidth=3, zorder=3)
    ax_chart.fill_between(fechas_smooth, montos_smooth, color='#3B82F6', alpha=0.15, zorder=2)
    
    # Puntos originales
    ax_chart.plot(fechas, montos, marker='o', linestyle='None', markersize=8, markerfacecolor='#FFFFFF', markeredgecolor='#3B82F6', markeredgewidth=2, zorder=4)
    
    formatter = FuncFormatter(lambda x, pos: f"S/ {x:,.0f}")
    ax_chart.yaxis.set_major_formatter(formatter)
    
    ax_chart.set_xticks(fechas)
    # Formato de fecha más corto (solo día) para evitar apilamiento
    ax_chart.set_xticklabels([d.strftime('%d') for d in fechas], fontfamily='Segoe UI', color='#64748B')
    
    # Ya no hace falta rotar porque es solo el numero
    plt.setp(ax_chart.get_xticklabels(), rotation=0, ha='center')
    
    ax_chart.spines['top'].set_visible(False)
    ax_chart.spines['right'].set_visible(False)
    ax_chart.spines['left'].set_visible(False)
    ax_chart.spines['bottom'].set_visible(False)
    
    ax_chart.grid(axis='y', linestyle='-', color='#F1F5F9', linewidth=1.5, zorder=1)
    ax_chart.tick_params(axis='y', colors='#94A3B8', length=0, pad=10)
    ax_chart.tick_params(axis='x', colors='#94A3B8', length=0, pad=5)
    
    # Asegurar que la grafica no toque el techo
    ax_chart.set_ylim(bottom=0, top=max(montos) * 1.15)
    
    ax_chart.text(0.03, 0.95, "EVOLUCIÓN DIARIA", transform=ax_chart.transAxes, fontfamily='Segoe UI', weight='bold', color='#1E293B', fontsize=12, va='top')

    # Guardar y abrir
    temp_dir = tempfile.gettempdir()
    temp_img = os.path.join(temp_dir, "reporte_pagos_moderno.png")
    plt.savefig(temp_img, bbox_inches='tight', dpi=200, facecolor=fig.get_facecolor(), pad_inches=0.2)
    plt.close()

    # Copiar automáticamente al portapapeles de Windows usando PowerShell
    try:
        import subprocess
        ps_command = f"Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Clipboard]::SetImage([System.Drawing.Image]::FromFile('{temp_img}'))"
        subprocess.run(["powershell", "-command", ps_command], capture_output=True)
        print("\n" + "="*60)
        print("✅ ¡MAGIA! La imagen se ha COPIADO a tu portapapeles.")
        print("   Ya no necesitas copiarla del visor.")
        print("   Solo ve a tu Excel, correo o chat y presiona Ctrl + V")
        print("="*60 + "\n")
    except Exception as e:
        print(f"\nNo se pudo copiar automáticamente al portapapeles: {e}")

    try:
        os.startfile(temp_img)
    except Exception as e:
        pass

if __name__ == "__main__":
    generar_tabla()
