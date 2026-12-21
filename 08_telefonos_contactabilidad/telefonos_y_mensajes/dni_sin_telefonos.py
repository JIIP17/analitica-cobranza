import sys
import os
from db_config import get_engine
import pandas as pd

# =============================================================================
# CONFIGURACIÓN
# =============================================================================
RUTA_CSV_DESTINO = os.path.join(os.path.join(os.path.expanduser("~"), "Downloads"), "DNI_sin_telefonos.csv")
# =============================================================================

def get_active_campaigns(engine):
    query = """
    SELECT 
        ca.idCampana, 
        ca.nombre AS campana_nombre, 
        c.idCartera AS cartera_id, 
        c.nombre AS cartera_nombre
    FROM campana ca
    INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE ca.activo = 1 AND ca.eliminado = 0
    ORDER BY c.nombre, ca.nombre
    """
    return pd.read_sql(query, engine)

def main():
    engine = get_engine()
    
    print("Obteniendo campañas activas...")
    df_campanas = get_active_campaigns(engine)
    
    if df_campanas.empty:
        print("No hay campañas activas en este momento.")
        return
        
    print("\n--- CAMPAÑAS ACTIVAS ---")
    print("0. TODAS LAS CAMPAÑAS ACTIVAS")
    for idx, row in df_campanas.iterrows():
        print(f"{idx + 1}. {row['cartera_nombre']} - {row['campana_nombre']}")
        
    seleccion = input("\nIngresa el(los) número(s) separados por coma (ej. 3,4 o 0 para todas): ")
    seleccion = seleccion.strip()
    
    if not seleccion:
        print("No ingresaste nada.")
        return
        
    partes = [p.strip() for p in seleccion.split(',') if p.strip()]
    
    try:
        indices = [int(p) for p in partes]
    except ValueError:
        print("Selección inválida. Asegúrate de usar sólo números y comas.")
        return
        
    if 0 in indices:
        print("\nSeleccionaste TODAS las campañas activas.")
        campanas_ids = df_campanas['idCampana'].tolist()
    else:
        campanas_ids = []
        nombres_seleccionados = []
        for idx in indices:
            if 1 <= idx <= len(df_campanas):
                campana_sel = df_campanas.iloc[idx - 1]
                campanas_ids.append(campana_sel['idCampana'])
                nombres_seleccionados.append(f"{campana_sel['cartera_nombre']} - {campana_sel['campana_nombre']}")
            else:
                print(f"Advertencia: El número {idx} está fuera de rango y será ignorado.")
                
        if not campanas_ids:
            print("No se seleccionó ninguna campaña válida.")
            return
            
        print("\nSeleccionaste:")
        for n in nombres_seleccionados:
            print(f"- {n}")
            
    filtro_sql = f"IN ({', '.join(map(str, campanas_ids))})"
    
    query = f"""
    SELECT 
        c.nombre AS Cartera,
        ca.nombre AS Campana,
        d.documento AS DNI,
        (SELECT cc.direccion_correo 
         FROM correo cc 
         WHERE cc.Deudor_id = d.idDeudor 
           AND cc.activo = 1 
           AND cc.eliminado = 0 
         ORDER BY cc.idCorreo DESC LIMIT 1) AS Correo,
        (SELECT CASE WHEN COUNT(t2.idTelefono) > 0 THEN 1 ELSE 0 END 
         FROM telefono t2 
         WHERE t2.Deudor_id = d.idDeudor 
           AND t2.eliminado = 0) AS NumerosDesactivados
    FROM deudor d
    INNER JOIN obligacion o ON o.Deudor_id = d.idDeudor
    INNER JOIN campana ca ON ca.idCampana = o.campana_id
    INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
    LEFT JOIN telefono t ON t.Deudor_id = d.idDeudor AND t.eliminado = 0 AND t.activo = 1
    WHERE ca.idCampana {filtro_sql}
      AND o.activo = 1
      AND o.eliminado = 0
    GROUP BY c.nombre, ca.nombre, d.documento, d.idDeudor
    HAVING COUNT(t.idTelefono) = 0
    """
    
    print("\nEjecutando consulta, esto puede tardar un momento...")
    df = pd.read_sql(query, engine)
    
    if df.empty:
        print("No se encontraron DNI sin teléfonos para la(s) campaña(s) seleccionada(s).")
        return
        
    # Aseguramos formato de texto para el DNI para no perder ceros a la izquierda
    # tal como establecen las reglas de EMPRESA para el manejo de documentos
    df['DNI'] = df['DNI'].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    df['Correo'] = df['Correo'].fillna('')
    
    print(f"Se encontraron {len(df)} DNIs sin teléfonos asignados.")
    
    # Exportar el CSV
    # Importante: utf-8-sig para compatibilidad con Excel
    df.to_csv(RUTA_CSV_DESTINO, index=False, encoding="utf-8-sig")
    
    print(f"Archivo generado exitosamente en:\n{RUTA_CSV_DESTINO}")

if __name__ == "__main__":
    main()
