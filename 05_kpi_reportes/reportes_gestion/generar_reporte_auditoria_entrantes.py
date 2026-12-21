import sys
sys.stdout.reconfigure(encoding='utf-8')
import os
import re
import datetime
import pandas as pd
import numpy as np
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from db_config import get_engine  # credenciales desde Scripts\.env (TAREA-001)

DESKTOP_DIR    = os.path.join(os.environ.get('USERPROFILE', os.path.expanduser('~')), 'Desktop')
EXCEL_ORIGINAL = os.path.join(DESKTOP_DIR, "LLAMADAS ENTRANTES EMPRESA FEB - JUL.xlsx")
EXCEL_SALIDA   = os.path.join(DESKTOP_DIR, "LLAMADAS ENTRANTES EMPRESA FEB - JUL_AUDITORIA.xlsx")

def clean_doc(v):
    if v is None:
        return ""
    s = re.sub(r'\D', '', str(v))
    if not s:
        return ""
    if len(s) <= 8:
        return s.zfill(8)
    return s

def format_datetime(f_val, h_val):
    if pd.isna(f_val):
        return "Sin gestiones registradas"
    
    # Formato fecha YYYY-MM-DD
    if isinstance(f_val, (datetime.date, datetime.datetime)):
        f_str = f_val.strftime('%Y-%m-%d')
    else:
        f_str = str(f_val)[:10]

    # Formato hora HH:MM:SS
    h_str = ""
    if pd.notna(h_val):
        h_raw = str(h_val)
        if 'days' in h_raw:
            h_str = h_raw.split('days')[-1].strip()
        elif 'day' in h_raw:
            h_str = h_raw.split('day')[-1].strip()
        else:
            h_str = h_raw
        
        # Limpiar posibles microsegundos si hay punto
        if '.' in h_str:
            h_str = h_str.split('.')[0]

    return f"{f_str} {h_str}".strip()

def main():
    print(f">> Ruta Entrada: {EXCEL_ORIGINAL}")
    print(f">> Ruta Salida: {EXCEL_SALIDA}")
    print(">> Conectando a la base de datos...")
    engine = get_engine()

    print(">> Leyendo archivo Excel original...")
    wb_orig = openpyxl.load_workbook(EXCEL_ORIGINAL, data_only=True)
    ws2 = wb_orig['Hoja2']
    ws1 = wb_orig['Hoja1']

    # 1. Leer conteo y llamadas detalladas de Hoja 1
    hoja1_rows = []
    for r in range(2, ws1.max_row + 1):
        d_val = ws1.cell(row=r, column=9).value # DNI
        fecha = ws1.cell(row=r, column=5).value # DATE
        hora = ws1.cell(row=r, column=8).value  # TIME
        asig = ws1.cell(row=r, column=12).value # ASIGNADO A:
        coment = ws1.cell(row=r, column=11).value # COMENTARIO
        if d_val is not None:
            c_doc = clean_doc(d_val)
            if c_doc:
                hoja1_rows.append({
                    'clean_dni': c_doc,
                    'fecha_llamada': fecha,
                    'hora_llamada': hora,
                    'asignado_a': asig,
                    'comentario': coment
                })
    df_h1 = pd.DataFrame(hoja1_rows)
    conteo_llamadas = df_h1.groupby('clean_dni').size().to_dict()

    # 2. Leer los N registros de Hoja 2 (Columna D = DNI, Columna E = LLAMADA ENTRANTE)
    hoja2_records = []
    for r in range(4, ws2.max_row + 1):
        raw_val = ws2.cell(row=r, column=4).value # Col D
        ll_val = ws2.cell(row=r, column=5).value  # Col E
        if raw_val is not None and str(raw_val).strip() != '' and str(raw_val).lower() != 'total general':
            c_doc = clean_doc(raw_val)
            hoja2_records.append({
                'row_orig': r,
                'raw_dni': str(raw_val),
                'clean_dni': c_doc,
                'llamadas_excel': ll_val
            })
    
    df_dni_req = pd.DataFrame(hoja2_records)
    print(f"Total registros DNI en Hoja 2: {len(df_dni_req)}")

    # Lista de DNIs a consultar (incluyendo alias corregido para 400000001 -> 4000001)
    all_clean_dnis = df_dni_req['clean_dni'].unique().tolist()
    dnis_para_sql = set(all_clean_dnis)
    if '400000001' in dnis_para_sql:
        dnis_para_sql.add('4000001')
    
    docs_in = ', '.join([repr(d) for d in dnis_para_sql])

    # 3. Consultar Deudor
    print(">> Consultando deudores en bd_crm...")
    q_deudor = f"""
    SELECT idDeudor, documento, LPAD(documento, 8, '0') as doc_pad, razon_social
    FROM deudor
    WHERE documento IN ({docs_in}) OR LPAD(documento, 8, '0') IN ({docs_in})
    """
    df_deudores = pd.read_sql(q_deudor, engine)
    df_deudores['clean_dni'] = df_deudores['documento'].apply(clean_doc)
    print(f"Deudores encontrados: {len(df_deudores)}")

    # Mapeo doc -> list(idDeudor)
    doc_to_deudores = {}
    doc_to_nombre = {}
    for _, row in df_deudores.iterrows():
        cd = row['clean_dni']
        doc_to_deudores.setdefault(cd, []).append(row['idDeudor'])
        doc_to_nombre[cd] = row['razon_social']
    
    # Manejar caso de alias 400000001 -> 4000001
    if '4000001' in doc_to_deudores:
        doc_to_deudores['400000001'] = doc_to_deudores['4000001']
        doc_to_nombre['400000001'] = doc_to_nombre['4000001']

    all_ids_deudor = [i for ids in doc_to_deudores.values() for i in ids]
    if not all_ids_deudor:
        print("Error: No se encontraron deudores.")
        return

    ids_sql = f"({', '.join(map(str, set(all_ids_deudor)))})"

    # 4. Consultar Pagos
    print(">> Consultando pagos...")
    q_pagos = f"""
    SELECT p.idPago, p.Deudor_id, p.fecha_pago, p.monto, p.moneda, p.nrooperacion, ca.nombre as Campana
    FROM pago p
    LEFT JOIN campana ca ON p.Campana_id = ca.idCampana
    WHERE p.Deudor_id IN {ids_sql} AND p.eliminado = 0
    ORDER BY p.fecha_pago DESC
    """
    df_pagos = pd.read_sql(q_pagos, engine)
    print(f"Total registros de pago: {len(df_pagos)}")

    # 5. Consultar Obligaciones / Carteras / Campañas
    print(">> Consultando obligaciones y estado de cartera...")
    q_obligaciones = f"""
    SELECT o.Deudor_id, o.idObligacion, o.Capital, o.deuda_total, o.moneda,
           o.desc_campania, o.monto_campania,
           ca.idCampana, ca.nombre as Campana, ca.activo as CampanaActiva,
           c.idCartera, c.nombre as Cartera
    FROM obligacion o
    JOIN campana ca ON o.campana_id = ca.idCampana
    JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE o.Deudor_id IN {ids_sql}
    ORDER BY ca.idCampana DESC
    """
    df_obs = pd.read_sql(q_obligaciones, engine)

    # 6. Consultar Gestiones (incluyendo última gestión)
    print(">> Consultando histórico de gestiones...")
    q_gestiones = f"""
    SELECT g.idGestion, g.Deudor_id, g.fecha_gestion, g.hora_inicio, g.Resultado_id,
           r.codigo as cod_resultado, r.descripcion as desc_resultado,
           g.observaciones, g.Gestor_id, per.PrimNomyApePat as GestorNombre, u.login as GestorLogin,
           ca.nombre as CampanaGestion, tg.descripcion as TipoGestion
    FROM gestion g
    LEFT JOIN resultado r ON g.Resultado_id = r.idResultado
    LEFT JOIN usuario u ON g.Gestor_id = u.idUsuario
    LEFT JOIN persona per ON u.Persona_id = per.idPersona
    LEFT JOIN campana ca ON g.Campana_id = ca.idCampana
    LEFT JOIN tipogestion tg ON g.tipogestion_id = tg.idTipoGestion
    WHERE g.Deudor_id IN {ids_sql} AND g.eliminado = 0
    ORDER BY g.fecha_gestion DESC, g.hora_inicio DESC
    """
    df_gest = pd.read_sql(q_gestiones, engine)
    print(f"Total gestiones encontradas: {len(df_gest)}")

    # 7. Consultar Negociaciones
    print(">> Consultando negociaciones...")
    q_neg = f"""
    SELECT n.idNegociacion, n.Deudor_id, n.MontoNegociacion, n.MotivoNoPago, n.MotivoPago,
           n.observaciones, n.fecha_registro
    FROM negociacion n
    WHERE n.Deudor_id IN {ids_sql} AND n.eliminado = 0
    ORDER BY n.fecha_registro DESC
    """
    df_neg = pd.read_sql(q_neg, engine)

    # 8. Consultar Compromisos
    print(">> Consultando compromisos...")
    q_comp = f"""
    SELECT comp.idCompromiso, comp.Deudor_id, comp.fecha_compromiso, comp.monto as MontoCompromiso,
           comp.TotalPagos, comp.estado_compromiso, comp.observaciones as ObsCompromiso
    FROM compromiso comp
    WHERE comp.Deudor_id IN {ids_sql} AND comp.eliminado = 0
    ORDER BY comp.fecha_compromiso DESC
    """
    df_comp = pd.read_sql(q_comp, engine)

    # ─────────────────────────────────────────────
    # LÓGICA DE CLASIFICACIÓN POR CADA CLIENTE
    # ─────────────────────────────────────────────
    def clasificar_estado_negociacion(cod, desc):
        if not cod or pd.isna(cod):
            return "No ubicado"
        cod_str = str(cod).strip()
        desc_lower = str(desc).lower() if desc else ""

        # Pagos
        if cod_str in ['1111', '1112', '1113'] or 'pago realizado' in desc_lower or 'cancelo' in desc_lower:
            return "Pagó"
        # En negociación
        if cod_str in ['1115', '1116', '1117', '1119', '1124', '1148'] or 'en negociación' in desc_lower or 'compromiso de pago' in desc_lower or 'posible pago' in desc_lower:
            return "En negociación"
        # Pendiente de respuesta
        if cod_str in ['1114', '1147', '1143', '1125', '1126', '1127', '1155', '1154', '1152'] or 'recordatorio' in desc_lower or 'whatsapp' in desc_lower or 'mensaje' in desc_lower:
            return "Pendiente de respuesta"
        # Sin interés
        if cod_str in ['1118', '1120', '1123'] or 'sin compromiso' in desc_lower or 'dificultad' in desc_lower or 'renuente' in desc_lower:
            return "Sin interés"
        # Otro
        if cod_str in ['1122', '1128', '1110'] or 'fallecido' in desc_lower or 'reclamo' in desc_lower:
            if 'fallecido' in desc_lower:
                return "Otro: Fallecido"
            if 'reclamo' in desc_lower:
                return "Otro: Reclamo / Descargo"
            return f"Otro: {desc}"
        # No ubicado
        if cod_str in ['1133', '1138', '1134', '1139', '1131', '2123', '0000', '3000'] or 'apagado' in desc_lower or 'no contesta' in desc_lower or 'fuera de servicio' in desc_lower or 'sin contacto' in desc_lower or 'incompleta' in desc_lower:
            return "No ubicado"
        
        return f"Otro: {desc}"

    # Construir reporte fila por fila
    resultado_filas = []

    for _, req in df_dni_req.iterrows():
        raw_dni = req['raw_dni']
        c_dni = req['clean_dni']
        ll_excel = req['llamadas_excel']

        cant_llamadas = conteo_llamadas.get(c_dni, ll_excel if pd.notna(ll_excel) else 1)
        deudor_ids = doc_to_deudores.get(c_dni, [])
        nombre_titular = doc_to_nombre.get(c_dni, "NO REGISTRADO EN BD")

        if not deudor_ids:
            resultado_filas.append({
                'DNI_ORIGINAL': raw_dni,
                'DNI_CORREGIDO': c_dni,
                'NOMBRE_CLIENTE': nombre_titular,
                'ESTADO_ACTUAL': "Vigente (No ubicado en BD)",
                'FECHA_ULTIMA_GESTION': "Sin gestiones registradas",
                'CANTIDAD_LLAMADAS_ENTRANTES': int(cant_llamadas) if pd.notna(cant_llamadas) else 1,
                'ULTIMA_PROPUESTA_ECONOMICA': "Sin propuesta registrada",
                'ESTADO_NEGOCIACION': "No ubicado",
                'OBSERVACIONES_GESTION': "DNI no encontrado en la base de datos de deudores.",
                'GESTOR_RESPONSABLE': "Sin asignar",
                'CARTERA_CAMPANA': "Sin asignar"
            })
            continue

        # Pagos del deudor
        deudor_pagos = df_pagos[df_pagos['Deudor_id'].isin(deudor_ids)]
        # Gestiones del deudor
        deudor_gest = df_gest[df_gest['Deudor_id'].isin(deudor_ids)]
        # Obligaciones del deudor
        deudor_obs = df_obs[df_obs['Deudor_id'].isin(deudor_ids)]
        # Negociaciones
        deudor_neg = df_neg[df_neg['Deudor_id'].isin(deudor_ids)]
        # Compromisos
        deudor_comp = df_comp[df_comp['Deudor_id'].isin(deudor_ids)]

        # Determinar si Pagó o Vigente
        tiene_pagos = len(deudor_pagos) > 0
        ultimo_pago_info = ""
        if tiene_pagos:
            p_row = deudor_pagos.iloc[0]
            f_pago = p_row['fecha_pago']
            m_pago = p_row['monto']
            mon = p_row['moneda'] or 'S/'
            ultimo_pago_info = f"Pagó {mon} {m_pago:,.2f} el {f_pago}"

        # Ultima gestion
        f_ult_gest = "Sin gestiones registradas"
        cod_res = ""
        desc_res = ""
        obs_gest = ""
        gestor_nom = "Sin asignar"
        camp_gest = ""

        if not deudor_gest.empty:
            g_row = deudor_gest.iloc[0]
            f_val = g_row['fecha_gestion']
            h_val = g_row['hora_inicio']
            f_ult_gest = format_datetime(f_val, h_val)
            cod_res = g_row['cod_resultado']
            desc_res = g_row['desc_resultado']
            obs_gest = str(g_row['observaciones']).strip() if pd.notna(g_row['observaciones']) else ""
            if pd.notna(g_row['GestorNombre']) and str(g_row['GestorNombre']).strip() != "":
                gestor_nom = str(g_row['GestorNombre']).strip()
            elif pd.notna(g_row['GestorLogin']):
                gestor_nom = str(g_row['GestorLogin']).strip()
            else:
                gestor_nom = "Sistema"
            camp_gest = str(g_row['CampanaGestion']).strip() if pd.notna(g_row['CampanaGestion']) else ""

        # Determinar Cartera / Campaña
        cartera_campana = camp_gest
        if not cartera_campana and not deudor_obs.empty:
            cartera_campana = f"{deudor_obs.iloc[0]['Cartera']} - {deudor_obs.iloc[0]['Campana']}"

        # Clasificación Estado Negociación
        estado_neg = clasificar_estado_negociacion(cod_res, desc_res)

        # Determinar Estado Actual: Pagó vs Vigente
        if tiene_pagos or estado_neg == "Pagó":
            estado_actual = "Pagó"
            if estado_neg == "No ubicado" or estado_neg == "Otro: None":
                estado_neg = "Pagó"
        else:
            estado_actual = "Vigente"

        # Propuesta Económica
        propuesta = ""
        # 1. De compromisos
        if not deudor_comp.empty:
            c_row = deudor_comp.iloc[0]
            m_comp = c_row['MontoCompromiso']
            if pd.notna(m_comp) and float(m_comp) > 0:
                propuesta = f"Compromiso de pago: S/ {float(m_comp):,.2f} ({c_row['fecha_compromiso']})"
        
        # 2. De negociaciones
        if not propuesta and not deudor_neg.empty:
            n_row = deudor_neg.iloc[0]
            m_neg = n_row['MontoNegociacion']
            if pd.notna(m_neg) and float(m_neg) > 0:
                propuesta = f"Propuesta negociada: S/ {float(m_neg):,.2f}"

        # 3. De campañas de descuento en obligacion
        if not propuesta and not deudor_obs.empty:
            for _, ob in deudor_obs.iterrows():
                mc = ob['monto_campania']
                dc = ob['desc_campania']
                if pd.notna(mc):
                    try:
                        mc_f = float(mc)
                        if mc_f > 0:
                            dc_str = f" ({str(dc).strip()}%)" if pd.notna(dc) and str(dc).strip() != "" and str(dc).strip() != "0" else ""
                            propuesta = f"Monto campaña: S/ {mc_f:,.2f}{dc_str}"
                            break
                    except:
                        pass
        
        # 4. Si no hay monto explícito pero hay deuda
        if not propuesta:
            if not deudor_obs.empty and pd.notna(deudor_obs.iloc[0]['deuda_total']):
                try:
                    dt = float(deudor_obs.iloc[0]['deuda_total'])
                    if dt > 0:
                        propuesta = f"Deuda total evaluada: S/ {dt:,.2f}"
                except:
                    pass
            if not propuesta:
                propuesta = "Propuesta informativa / En evaluación"

        # Formato DNI para visualización en Excel
        dni_orig_str = str(raw_dni).strip()
        if dni_orig_str.isdigit() and len(dni_orig_str) < 8:
            dni_orig_str = dni_orig_str.zfill(8)

        resultado_filas.append({
            'DNI_ORIGINAL': str(raw_dni).strip(),
            'DNI_CORREGIDO': c_dni,
            'NOMBRE_CLIENTE': nombre_titular,
            'ESTADO_ACTUAL': estado_actual,
            'FECHA_ULTIMA_GESTION': f_ult_gest,
            'CANTIDAD_LLAMADAS_ENTRANTES': int(cant_llamadas) if pd.notna(cant_llamadas) else 1,
            'ULTIMA_PROPUESTA_ECONOMICA': propuesta,
            'ESTADO_NEGOCIACION': estado_neg,
            'OBSERVACIONES_GESTION': obs_gest if obs_gest else (ultimo_pago_info if ultimo_pago_info else "Sin observaciones"),
            'GESTOR_RESPONSABLE': gestor_nom,
            'CARTERA_CAMPANA': cartera_campana
        })

    df_final = pd.DataFrame(resultado_filas)
    print(f"\nResumen del reporte final ({len(df_final)} registros):")
    print(df_final['ESTADO_ACTUAL'].value_counts())
    print("\nEstados de negociación:")
    print(df_final['ESTADO_NEGOCIACION'].value_counts())

    # ─────────────────────────────────────────────
    # GENERAR EXCEL CON FORMATO CORPORATIVO
    # ─────────────────────────────────────────────
    print(f">> Escribiendo archivo Excel en {EXCEL_SALIDA}...")
    with pd.ExcelWriter(EXCEL_SALIDA, engine='openpyxl') as writer:
        df_final.to_excel(writer, sheet_name="AUDITORIA_ENTRANTES", index=False)
        # Mantener hojas originales como respaldo
        pd.read_excel(EXCEL_ORIGINAL, sheet_name='Hoja2').to_excel(writer, sheet_name="Hoja2_Original", index=False)
        pd.read_excel(EXCEL_ORIGINAL, sheet_name='Hoja1').to_excel(writer, sheet_name="Hoja1_Original", index=False)

    wb_out = openpyxl.load_workbook(EXCEL_SALIDA)
    ws_aud = wb_out["AUDITORIA_ENTRANTES"]

    # Estilos
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    data_font = Font(name="Calibri", size=10)
    border_thin = Border(
        left=Side(style='thin', color='D9D9D9'),
        right=Side(style='thin', color='D9D9D9'),
        top=Side(style='thin', color='D9D9D9'),
        bottom=Side(style='thin', color='D9D9D9')
    )

    # Aplicar formato de encabezado
    for col_idx in range(1, len(df_final.columns) + 1):
        cell = ws_aud.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Formatear filas de datos
    for row_idx in range(2, len(df_final) + 2):
        for col_idx in range(1, len(df_final.columns) + 1):
            cell = ws_aud.cell(row=row_idx, column=col_idx)
            cell.font = data_font
            cell.border = border_thin
            
            # Formatos de número / texto
            if col_idx in [1, 2]: # DNI
                cell.number_format = "@"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx in [4, 6, 8]: # Estado, Cantidad, Estado Negociación
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_idx == 5: # Fecha
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

            # Colores condicionales en Estado
            if col_idx == 4:
                if cell.value == "Pagó":
                    cell.fill = PatternFill(start_color="D9EAD3", end_color="D9EAD3", fill_type="solid") # Verde claro
                    cell.font = Font(name="Calibri", size=10, bold=True, color="274E13")
                else:
                    cell.fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid") # Amarillo claro
                    cell.font = Font(name="Calibri", size=10, bold=True, color="7F6000")

    ws_aud.freeze_panes = "A2"
    ws_aud.row_dimensions[1].height = 28

    # Ancho de columnas automático con margen
    col_widths = {
        1: 15, # DNI_ORIGINAL
        2: 15, # DNI_CORREGIDO
        3: 35, # NOMBRE_CLIENTE
        4: 16, # ESTADO_ACTUAL
        5: 22, # FECHA_ULTIMA_GESTION
        6: 18, # CANTIDAD_LLAMADAS_ENTRANTES
        7: 35, # ULTIMA_PROPUESTA_ECONOMICA
        8: 26, # ESTADO_NEGOCIACION
        9: 55, # OBSERVACIONES_GESTION
        10: 25, # GESTOR_RESPONSABLE
        11: 30  # CARTERA_CAMPANA
    }
    for col_idx, width in col_widths.items():
        ws_aud.column_dimensions[get_column_letter(col_idx)].width = width

    wb_out.save(EXCEL_SALIDA)
    print(">> Reporte generado exitosamente con formato profesional.")

if __name__ == '__main__':
    main()
