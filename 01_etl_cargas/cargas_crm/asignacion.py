import pandas as pd
from sqlalchemy import text
from db_config import get_engine
import os
import datetime
from db_config import get_data_root

# Output directory for generated CSVs
OUTPUT_DIR = os.path.join(get_data_root(), "Asignaciones")

# All columns required in the output CSV
HEADERS = [
    "ID", "NROOPERACION", "OPERACION", "PRODUCTO", "MONEDA", "CAPITAL", "DEUDA_TOTAL",
    "DEUDA_VENCIDA", "MONTO_CAMPANA", "DESC_CAMPANA", "MONTO_CAMP_MIN", "DESC_CAMP_MIN",
    "DIAS_MORA", "FECHA_VENCIMIENTO", "NROCUOTA", "PLAZO", "ORIGEN", "COSECHA", "SEGMENTO",
    "SEGMENTO_ID", "PRIORIDAD", "ESTRATEGIA1", "ESTRATEGIA2", "ESTRATEGIA3", "FECH_ASIGNACION",
    "ID_OPERADOR", "ACTIVO", "RETIRADO", "MONTO_ESTUDIO", "TIENE_PAGO", "FECHA_PAGO",
    "MONTO_PAGO", "MONTO_NEGOCIACION", "TIPO_COMISION_ID"
]

def get_operators_by_dni(engine, dni):
    query = """
    SELECT DISTINCT o.idOperador, o.nombre, p.apellido_paterno, p.apellido_materno, p.primer_nombre, p.segundo_nombre
    FROM deudor d
    JOIN obligacion ob ON d.idDeudor = ob.Deudor_id
    JOIN campana c ON ob.Campana_id = c.idCampana
    JOIN campana_gestor cg ON c.idCampana = cg.Campana_id
    JOIN operador o ON cg.Operador_id = o.idOperador
    LEFT JOIN persona p ON cg.Persona_id = p.idPersona
    WHERE d.documento = :dni 
      AND ob.activo = 1 
      AND c.activo = 1 
      AND cg.activo = 1 
      AND o.activo = 1
      AND CURDATE() BETWEEN c.fecha_inicio AND c.fecha_fin
    ORDER BY o.nombre;
    """
    with engine.connect() as conn:
        result = conn.execute(text(query), {"dni": dni})
        operadores = []
        for row in result:
            id_op = row[0]
            nombre_op = row[1]
            ap_pat = row[2] or ""
            ap_mat = row[3] or ""
            nom_1 = row[4] or ""
            nom_2 = row[5] or ""
            
            full_name = " ".join(filter(None, [ap_pat, ap_mat, nom_1, nom_2]))
            
            operadores.append({
                "id": id_op, 
                "nombre": nombre_op,
                "persona": full_name
            })
        return operadores

def get_obligaciones_by_dni(engine, dni):
    query = """
    SELECT o.nrooperacion, o.operacion
    FROM deudor d
    JOIN obligacion o ON d.idDeudor = o.Deudor_id
    JOIN campana c ON o.Campana_id = c.idCampana
    WHERE d.documento = :dni 
      AND o.activo = 1
      AND c.activo = 1
      AND CURDATE() BETWEEN c.fecha_inicio AND c.fecha_fin;
    """
    with engine.connect() as conn:
        result = conn.execute(text(query), {"dni": dni})
        return [{"nrooperacion": row[0], "operacion": row[1]} for row in result]

def generate_csv(data, filename):
    df = pd.DataFrame(columns=HEADERS)
    
    # Fill the required columns for each row
    rows = []
    for item in data:
        row = {col: "" for col in HEADERS}
        row["NROOPERACION"] = item.get("nrooperacion", "")
        row["OPERACION"] = item.get("operacion", "")
        row["ID_OPERADOR"] = item.get("id_operador", "")
        row["ACTIVO"] = item.get("activo", "")
        row["RETIRADO"] = item.get("retirado", "")
        rows.append(row)
    df = pd.DataFrame(rows, columns=HEADERS)
    
    # Ensure output directory exists
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
        
    full_path = os.path.join(OUTPUT_DIR, filename)
    df.to_csv(full_path, index=False, sep=",", encoding="utf-8-sig")
    print(f"\n[+] Archivo generado correctamente en: {full_path}")
    print(f"    Total de registros: {len(rows)}")

def manual_assignment():
    engine = get_engine()
    
    print("\n--- ASIGNACIÓN MANUAL (MÚLTIPLE) ---")
    data_to_export = []
    dnis_procesados = []
    
    while True:
        dni = input("\nIngrese el DNI del deudor (o 'S' para salir/generar archivo): ").strip()
        
        if dni.upper() == 'S':
            break
            
        if not dni:
            continue
            
        obligaciones = get_obligaciones_by_dni(engine, dni)
        if not obligaciones:
            print(f"[-] No se encontraron obligaciones activas para el DNI: {dni}")
            continue
            
        print(f"[+] Se encontraron {len(obligaciones)} operaciones para el DNI: {dni}")
        
        print("\nObteniendo operadores para la campaña del deudor...")
        operadores = get_operators_by_dni(engine, dni)
        
        if not operadores:
            print("[-] No se encontraron operadores para la campaña de este DNI.")
            continue
            
        print("\n--- OPERADORES DISPONIBLES ---")
        for op in operadores:
            persona_str = f" = {op['persona']}" if op['persona'].strip() else ""
            print(f"ID: {op['id']} | Nombre: {op['nombre']}{persona_str}")
            
        id_operador = input("\nIngrese el ID_OPERADOR a asignar: ").strip()
        
        # Validar que ingresó un número
        if not id_operador.isdigit():
            print("[-] ID_OPERADOR inválido. Operación cancelada para este DNI.")
            continue
            
        for ob in obligaciones:
            data_to_export.append({
                "nrooperacion": ob["nrooperacion"],
                "operacion": ob["operacion"],
                "id_operador": id_operador
            })
            
        if dni not in dnis_procesados:
            dnis_procesados.append(dni)
            
        print(f"[+] DNI {dni} procesado y agregado a la cola.")
        
    if data_to_export:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        # Generar nombre de archivo con hasta 3 DNIs
        dnis_str = "_".join(dnis_procesados[:3])
        if len(dnis_procesados) > 3:
            dnis_str += "_y_mas"
            
        filename = f"Asignacion_{dnis_str}_{timestamp}.csv"
        generate_csv(data_to_export, filename)
    else:
        print("\n[-] No se ingresaron asignaciones. Archivo no generado.")

def retirado_manual():
    engine = get_engine()
    
    print("\n--- RETIRADO MANUAL (MÚLTIPLE) ---")
    data_to_export = []
    dnis_procesados = []
    
    while True:
        dni = input("\nIngrese el DNI del deudor (o 'S' para salir/generar archivo): ").strip()
        
        if dni.upper() == 'S':
            break
            
        if not dni:
            continue
            
        obligaciones = get_obligaciones_by_dni(engine, dni)
        if not obligaciones:
            print(f"[-] No se encontraron obligaciones activas para el DNI: {dni}")
            continue
            
        print(f"[+] Se encontraron {len(obligaciones)} operaciones para el DNI: {dni}")
        
        for idx, ob in enumerate(obligaciones, 1):
            print(f"{idx}. Nro Operacion: {ob['nrooperacion']} | Operacion: {ob['operacion']}")
            
        print("\nIngrese los números de las operaciones a retirar separados por coma (ej. 1,3)")
        seleccion = input("O ingrese 'T' para retirar todas: ").strip()
        
        if seleccion.upper() == 'T':
            seleccionadas = obligaciones
        else:
            try:
                indices = [int(i.strip()) for i in seleccion.split(",") if i.strip()]
                seleccionadas = [obligaciones[i-1] for i in indices if 1 <= i <= len(obligaciones)]
            except Exception:
                print("[-] Selección inválida. Operación cancelada para este DNI.")
                continue
                
        if not seleccionadas:
            print("[-] Ninguna operación válida seleccionada. Operación cancelada para este DNI.")
            continue
            
        for ob in seleccionadas:
            data_to_export.append({
                "nrooperacion": ob["nrooperacion"],
                "operacion": ob["operacion"],
                "activo": "0",
                "retirado": "1"
            })
            
        if dni not in dnis_procesados:
            dnis_procesados.append(dni)
            
        print(f"[+] DNI {dni} procesado y agregado a la cola.")
        
    if data_to_export:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dnis_str = "_".join(dnis_procesados[:3])
        if len(dnis_procesados) > 3:
            dnis_str += "_y_mas"
            
        filename = f"Retirado_{dnis_str}_{timestamp}.csv"
        generate_csv(data_to_export, filename)
    else:
        print("\n[-] No se ingresaron retiros. Archivo no generado.")

def batch_assignment():
    engine = get_engine()
    
    print("\n--- ASIGNACIÓN MASIVA ---")
    print("Asegúrese de que el archivo tenga al menos las columnas: DNI, ID_OPERADOR")
    filepath = input("Ingrese la ruta del archivo Excel o CSV: ").strip()
    
    # Remove quotes if dragged and dropped in console
    filepath = filepath.strip('"').strip("'")
    
    if not os.path.exists(filepath):
        print(f"[-] No se encontró el archivo: {filepath}")
        return
        
    try:
        if filepath.lower().endswith('.csv'):
            df_input = pd.read_csv(filepath)
        else:
            df_input = pd.read_excel(filepath)
    except Exception as e:
        print(f"[-] Error al leer el archivo: {e}")
        return
        
    # Validar columnas
    cols = [c.upper() for c in df_input.columns]
    df_input.columns = cols
    
    if "DNI" not in cols or "ID_OPERADOR" not in cols:
        print("[-] El archivo debe contener las columnas 'DNI' y 'ID_OPERADOR'")
        return
        
    data_to_export = []
    
    print("Procesando...")
    for index, row in df_input.iterrows():
        dni = str(row["DNI"]).strip()
        
        if dni.endswith(".0"):
            dni = dni[:-2]
        dni = dni.zfill(8)
            
        id_operador = str(row["ID_OPERADOR"]).strip()
        
        if id_operador.endswith(".0"):
            id_operador = id_operador[:-2]
            
        obligaciones = get_obligaciones_by_dni(engine, dni)
        
        if not obligaciones:
            print(f"  - DNI {dni} no tiene obligaciones activas.")
            continue
            
        for ob in obligaciones:
            data_to_export.append({
                "nrooperacion": ob["nrooperacion"],
                "operacion": ob["operacion"],
                "id_operador": id_operador
            })
            
    if not data_to_export:
        print("[-] No se generó ningún dato para exportar.")
        return
        
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"Asignacion_Masiva_{timestamp}.csv"
    generate_csv(data_to_export, filename)

def retirado_masivo():
    engine = get_engine()
    
    print("\n--- RETIRADO MASIVO ---")
    print("Asegúrese de que el archivo tenga al menos la columna: DNI")
    print("Opcional: Si incluye la columna NROOPERACION, solo se retirarán esas operaciones.")
    filepath = input("Ingrese la ruta del archivo Excel o CSV: ").strip()
    
    # Remove quotes if dragged and dropped in console
    filepath = filepath.strip('"').strip("'")
    
    if not os.path.exists(filepath):
        print(f"[-] No se encontró el archivo: {filepath}")
        return
        
    try:
        if filepath.lower().endswith('.csv'):
            df_input = pd.read_csv(filepath)
        else:
            df_input = pd.read_excel(filepath)
    except Exception as e:
        print(f"[-] Error al leer el archivo: {e}")
        return
        
    # Validar columnas
    cols = [str(c).upper() for c in df_input.columns]
    df_input.columns = cols
    
    if "DNI" not in cols:
        print("[-] El archivo debe contener al menos la columna 'DNI'")
        return
        
    tiene_nrooperacion = "NROOPERACION" in cols
    data_to_export = []
    
    print("Procesando...")
    for index, row in df_input.iterrows():
        dni = str(row["DNI"]).strip()
        if dni.endswith(".0"):
            dni = dni[:-2]
        dni = dni.zfill(8)
            
        nro_op_especifico = None
        if tiene_nrooperacion and pd.notna(row["NROOPERACION"]):
            nro_op = str(row["NROOPERACION"]).strip()
            if nro_op.lower() != "nan" and nro_op:
                nro_op_especifico = nro_op
                
        obligaciones = get_obligaciones_by_dni(engine, dni)
        
        if not obligaciones:
            continue
            
        for ob in obligaciones:
            if nro_op_especifico and ob["nrooperacion"] != nro_op_especifico:
                continue
                
            data_to_export.append({
                "nrooperacion": ob["nrooperacion"],
                "operacion": ob["operacion"],
                "activo": "0",
                "retirado": "1"
            })
            
    if not data_to_export:
        print("[-] No se generó ningún dato para exportar.")
        return
        
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"Retirado_Masivo_{timestamp}.csv"
    generate_csv(data_to_export, filename)

def main():
    while True:
        print("\n==================================")
        print("      GENERADOR DE ASIGNACIÓN     ")
        print("==================================")
        print("1. Asignación Individual (por DNI)")
        print("2. Asignación Masiva (por Archivo)")
        print("3. Retirado Individual (por DNI)")
        print("4. Retirado Masivo (por Archivo)")
        print("5. Salir")
        print("==================================")
        
        opcion = input("Seleccione una opción: ").strip()
        
        if opcion == "1":
            manual_assignment()
        elif opcion == "2":
            batch_assignment()
        elif opcion == "3":
            retirado_manual()
        elif opcion == "4":
            retirado_masivo()
        elif opcion == "5":
            print("Saliendo...")
            break
        else:
            print("[-] Opción inválida.")

if __name__ == "__main__":
    main()
