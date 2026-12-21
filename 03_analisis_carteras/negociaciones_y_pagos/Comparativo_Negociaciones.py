import pandas as pd
import numpy as np
from db_config import get_engine
import sys
import os
import time
from db_config import get_data_root

# ─────────────────────────────────────────────
# CONFIGURACIÓN (MANUAL O POR ARGUMENTOS)
# ─────────────────────────────────────────────
RUTA_DESTINO_MANUAL = os.path.join(get_data_root(), "Negociaciones")
CARTERAS_MANUAL = "50"

if len(sys.argv) > 2:
    ruta_destino = sys.argv[1]
    carteras_str = sys.argv[2]
else:
    ruta_destino = RUTA_DESTINO_MANUAL
    carteras_str = CARTERAS_MANUAL

try:
    CARTERAS_ACTIVAS = tuple(map(int, carteras_str.split(',')))
except Exception as e:
    print(f"❌ Error al leer las carteras: {e}")
    sys.exit(1)

# Se incluyen los códigos de pagos y negociaciones (1112 al 1119)
DICT_MEJOR_CODIGO = {
    1112: "Confirmacion de pago",
    1113: "Cancelación de deuda",
    1114: "Recordatorio de pago",
    1115: "Compromiso de pago",
    1116: "Posible pago",
    1117: "En negociación",
    1118: "Dificultad de pago",
    1119: "Compromiso de asistencia"
}
CODIGOS_OBJETIVO = list(DICT_MEJOR_CODIGO.keys())

# ─────────────────────────────────────────────
# FUNCIONES
# ─────────────────────────────────────────────
def get_campanas_comparativas(cartera_id: int):
    """
    Obtiene la campaña actual (índice 0) y la del mes anterior (índice 1) para una cartera,
    basándose en el idCampana más alto ordenado de forma descendente.
    """
    engine = get_engine()
    query = f"""
    SELECT
        ca.idCampana,
        ca.Cartera_id AS idCartera,
        c.nombre  AS Cartera,
        ca.nombre AS Mes,
        ca.activo
    FROM campana ca
    INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE ca.Cartera_id = {cartera_id}
      AND ca.eliminado = 0
    ORDER BY ca.idCampana DESC
    LIMIT 2
    """
    df = pd.read_sql(query, engine)
    if len(df) < 2:
        return None, None, None
        
    campana_actual = df.iloc[0]
    campana_anterior = df.iloc[1]
    nombre_cartera = campana_actual["Cartera"]
    
    return campana_actual, campana_anterior, nombre_cartera

def get_gestiones_mes_anterior(id_campana: int) -> pd.DataFrame:
    """
    Obtiene las gestiones de la campaña del mes anterior, filtrando
    solo los clientes que consiguieron alguno de los CODIGOS_OBJETIVO.
    """
    engine = get_engine()
    codigos_str = ", ".join(map(str, CODIGOS_OBJETIVO))
    
    query = f"""
    SELECT
        CONCAT('X', deudor.documento) AS Doc_Cartera,
        deudor.razon_social AS NombreDeudor,
        MIN(resultado.codigo) AS MejorCodigo_MesAnterior
    FROM gestion
    INNER JOIN deudor ON deudor.idDeudor = gestion.Deudor_id
    INNER JOIN resultado ON resultado.idResultado = gestion.Resultado_id
    WHERE gestion.Campana_id = {id_campana}
      AND gestion.eliminado = 0
    GROUP BY deudor.documento, deudor.razon_social
    HAVING MIN(resultado.codigo) IN ({codigos_str})
    """
    return pd.read_sql(query, engine)

def get_clientes_mes_actual(id_campana: int) -> pd.DataFrame:
    """
    Obtiene todos los clientes asignados en la campaña actual.
    """
    engine = get_engine()
    query = f"""
    SELECT
        CONCAT('X', deudor.documento) AS Doc_Cartera,
        ROUND(
            IF(obligacion.moneda='S', obligacion.deuda_total, obligacion.deuda_total * 3.5)
        , 2) AS TotalDeuda_Actual,
        persona.primer_nombre AS Asesor_Actual
    FROM obligacion
    INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
    LEFT JOIN campana_gestor cg 
        ON cg.Campana_id = obligacion.campana_id 
       AND cg.Operador_id = obligacion.Operador_id
    LEFT JOIN persona
        ON persona.idPersona = IF(obligacion.Gestor_id > 0, obligacion.Gestor_id, cg.Persona_id)
    WHERE obligacion.campana_id = {id_campana}
      AND obligacion.eliminado = 0
      AND obligacion.activo = 1
    """
    return pd.read_sql(query, engine)

# ─────────────────────────────────────────────
# EJECUCIÓN
# ─────────────────────────────────────────────
def procesar_cartera(cartera_id, ruta_destino):
    start_time = time.time()
    print(f"\n==========================================")
    print(f"Iniciando comparativo de Negociaciones para cartera: {cartera_id}")
    
    camp_actual, camp_anterior, nombre_cartera = get_campanas_comparativas(cartera_id)
    if camp_actual is None:
        print("  [X] No se encontraron suficientes campañas (mínimo 2) para comparar. Saltando.")
        return
        
    print(f"  [INFO] Cartera: {nombre_cartera}")
    print(f"  [INFO] Mes Actual: {camp_actual['Mes']} (ID: {camp_actual['idCampana']})")
    print(f"  [INFO] Mes Anterior: {camp_anterior['Mes']} (ID: {camp_anterior['idCampana']})")
    
    # 1. Traer logros del mes anterior
    df_anterior = get_gestiones_mes_anterior(camp_anterior['idCampana'])
    
    if df_anterior.empty:
        print("  [OK] No hubo clientes con negociaciones (1112-1119) en el mes anterior.")
        elapsed = time.time() - start_time
        print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")
        return
        
    print(f"  [INFO] {len(df_anterior)} clientes con logros en el mes anterior.")
    
    # Quitar la 'X' para recuperar el documento completo como string
    df_anterior["Doc_Cartera"] = df_anterior["Doc_Cartera"].astype(str).str[1:]
    
    # 2. Traer base actual
    df_actual = get_clientes_mes_actual(camp_actual['idCampana'])
    
    if df_actual.empty:
        print("  [!] Advertencia: La campaña actual no tiene clientes asignados.")
        df_actual = pd.DataFrame(columns=["Doc_Cartera", "TotalDeuda_Actual", "Asesor_Actual"])
    else:
        df_actual["Doc_Cartera"] = df_actual["Doc_Cartera"].astype(str).str[1:]
        
        # Agrupar por cliente en caso un DNI tenga múltiples obligaciones
        df_actual = df_actual.groupby("Doc_Cartera").agg({
            "TotalDeuda_Actual": "sum",
            "Asesor_Actual": "first"
        }).reset_index()
        print(f"  [INFO] {len(df_actual)} clientes únicos asignados en el mes actual.")
        
    # 3. CRUCE (Left Join desde la base de negociaciones del mes pasado)
    df_resultado = df_anterior.merge(df_actual, on="Doc_Cartera", how="left")
    
    # 4. Determinar Estado
    df_resultado["Estado_Sincronizacion"] = np.where(
        df_resultado["TotalDeuda_Actual"].isna(), 
        "RETIRADO (Fuga)", 
        "MANTENIDO (Sigue asignado)"
    )
    
    df_resultado["Resultado_MesAnterior"] = df_resultado["MejorCodigo_MesAnterior"].map(DICT_MEJOR_CODIGO)
    df_resultado["Asesor_Actual"] = df_resultado["Asesor_Actual"].fillna("Sin asignación actual")
    df_resultado["TotalDeuda_Actual"] = df_resultado["TotalDeuda_Actual"].fillna(0)
    
    # Ordenar columnas
    cols_orden = [
        "Doc_Cartera", "NombreDeudor", "MejorCodigo_MesAnterior", "Resultado_MesAnterior", 
        "Estado_Sincronizacion", "Asesor_Actual", "TotalDeuda_Actual"
    ]
    df_resultado = df_resultado[cols_orden]
    
    # Ordenar filas para que los RETIRADOS salgan primero
    df_resultado = df_resultado.sort_values(by="Estado_Sincronizacion", ascending=False)
    
    # Limpiar el nombre de posibles caracteres problemáticos para rutas
    nombre_limpio = str(nombre_cartera)
    for ch in ['\\', '/', ':', '*', '?', '"', '<', '>', '|', ' ']:
        nombre_limpio = nombre_limpio.replace(ch, '_')
        
    if not os.path.exists(ruta_destino):
        try:
            os.makedirs(ruta_destino, exist_ok=True)
        except:
            pass
            
    nombre_archivo = f"Comparativo_Negociaciones_{nombre_limpio}.csv"
    ruta_completa = os.path.join(ruta_destino, nombre_archivo)
    
    df_resultado.to_csv(ruta_completa, index=False, encoding="utf-8-sig")
    print(f"  [OK] Guardado: {len(df_resultado):,} registros cruzados en {nombre_archivo}")
    
    elapsed = time.time() - start_time
    print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")

def main():
    total_start = time.time()
    
    print(f"Iniciando proceso de tracking para las carteras: {CARTERAS_ACTIVAS}")
    for c_id in CARTERAS_ACTIVAS:
        procesar_cartera(c_id, ruta_destino)
        
    total_elapsed = time.time() - total_start
    print(f"\n==========================================")
    print(f"[OK] PROCESO TOTAL FINALIZADO EN {total_elapsed:.2f} segundos.")
    print(f"==========================================\n")

if __name__ == "__main__":
    main()
