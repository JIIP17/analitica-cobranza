import pandas as pd
import numpy as np
from db_config import get_engine, get_data_root
import sys
import os
import time

# ─────────────────────────────────────────────
# CONFIGURACIÓN (MANUAL O POR ARGUMENTOS)
# ─────────────────────────────────────────────
DATA_ROOT = get_data_root()
RUTA_DESTINO_MANUAL = os.path.join(DATA_ROOT, "Negociaciones")
CARTERAS_MANUAL = "50"

# Fechas de búsqueda de gestiones solicitadas
FECHA_INICIO = "2026-07-22"
FECHA_FIN = "2026-09-06"
CODIGOS_OBJETIVO = (1111, 1112, 1113, 1114, 1115, 1116)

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

# Diccionario completo de códigos (Resumen Tipificación)
DICT_MEJOR_CODIGO = {
    1111: "Cancelo deuda",
    1112: "Pago realizado",
    1113: "Cuenta refinanciada",
    1114: "Recordatorio de pago",
    1115: "Compromiso de pago",
    1116: "Posible pago",
    1117: "En negociación",
    1118: "Dificultad de pago",
    1119: "Compromiso de asistencia",
    1120: "Renuente",
    1121: "Insolvente",
    1122: "Reclamo/Descargo",
    1123: "Contacto sin compromiso",
    1124: "Define horario",
    1125: "Mensaje a cónyuge",
    1126: "Mensaje a familiar",
    1127: "Mensaje a terceros",
    1128: "Fallecido",
    1129: "Bajo puerta - Confirmado",
    1130: "Bajo puerta - Sin confirmar",
    1131: "Cortan la llamada",
    1132: "No contestan",
    1133: "Teléfono Apagado",
    1134: "Sin contacto",
    1135: "Mudado",
    1136: "Dirección equivocada",
    1137: "Zona peligrosa",
    1138: "Fds/Ne",
    1139: "Nro. No pertenece",
    1140: "Fuera de zona",
    1141: "Dirección no existe",
    1142: "Recepcionar correo",
    1143: "Enviar correo",
    1144: "Correo masivo",
    1145: "Correo no pertenece",
    1146: "Correo incorrecto",
    1147: "Recepcionar WhatsApp",
    1148: "Enviar WhatsApp",
    1149: "WhatsApp masivo",
    1150: "Enviar SMS",
    1151: "SMS masivo",
    1152: "IVR Contestado",
    1153: "IVR No Contestado",
    1154: "IVR Sin Contacto",
    1155: "Se encontraron resultados",
    1156: "No se encontraron resultados.",
    1157: "Sin gestión"
}

def get_campanas(carteras: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, carteras))})"
    engine = get_engine()
    query = f"""
    SELECT
        ca.idCampana,
        ca.Cartera_id AS idCartera,
        c.nombre  AS Cartera,
        ca.nombre AS Mes
    FROM campana ca
    INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE ca.Cartera_id IN {filtro_sql}
      AND ca.activo    = 1
      AND ca.eliminado = 0
    """
    return pd.read_sql(query, engine)

def get_dnis_historicos(cartera_id: int) -> tuple:
    codigos_sql = f"({', '.join(map(str, CODIGOS_OBJETIVO))})"
    engine = get_engine()
    query = f"""
    SELECT DISTINCT deudor.documento
    FROM gestion
    INNER JOIN campana ON campana.idCampana = gestion.Campana_id
    INNER JOIN deudor ON deudor.idDeudor = gestion.Deudor_id
    INNER JOIN resultado ON resultado.idResultado = gestion.Resultado_id
    WHERE gestion.eliminado = 0
      AND campana.Cartera_id = {cartera_id}
      AND gestion.fecha_gestion >= '{FECHA_INICIO} 00:00:00'
      AND gestion.fecha_gestion <= '{FECHA_FIN} 23:59:59'
      AND resultado.codigo IN {codigos_sql}
    """
    df = pd.read_sql(query, engine)
    return tuple(df['documento'].astype(str).tolist())

def get_clientes(campanas: tuple, documentos: tuple) -> pd.DataFrame:
    if not documentos:
        return pd.DataFrame()
        
    filtro_sql = f"({', '.join(map(str, campanas))})"
    docs_sql = f"({', '.join(repr(str(d)) for d in documentos)})"
    
    engine = get_engine()
    query = f"""
    SELECT
        obligacion.idObligacion,
        obligacion.deudor_id,
        CONCAT('X', deudor.documento) AS Doc_Cartera,
        obligacion.Operador_id,
        obligacion.producto,
        obligacion.moneda,
        obligacion.nrooperacion,
        obligacion.operacion,
        deudor.razon_social        AS NombreDeudor,
        deudor.sueldo              AS Sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        ROUND(
            IF(obligacion.moneda='S', obligacion.Capital, obligacion.Capital * 3.5)
        , 2)                       AS TotalCapital,
        ROUND(
            IF(obligacion.moneda='S', obligacion.deuda_total, obligacion.deuda_total * 3.5)
        , 2)                       AS TotalDeuda,
        obligacion.IdSegmento,
        obligacion.fecha_vencimiento,
        CASE
            WHEN obligacion.Tipo_InicioGestion = 0 THEN 'Ilocalizado'
            WHEN obligacion.Tipo_InicioGestion = 1 THEN 'Seguimiento'
            WHEN obligacion.Tipo_InicioGestion = 2 THEN 'Prob. Pago'
            WHEN obligacion.Tipo_InicioGestion = 3 THEN 'Convenio'
            ELSE '-'
        END AS Tipo_InicioGestion,
        MAX(oc.FechComp)           AS FechaCompra,
        persona.primer_nombre      AS Asesor
    FROM obligacion
    INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
    LEFT JOIN obligacioncartera oc
        ON oc.NroOperacion = obligacion.nrooperacion
    LEFT JOIN campana_gestor cg 
        ON cg.Campana_id = obligacion.campana_id 
       AND cg.Operador_id = obligacion.Operador_id
    LEFT JOIN persona
        ON persona.idPersona = cg.Persona_id
    WHERE obligacion.eliminado = 0
      AND obligacion.activo    = 1
      AND obligacion.campana_id IN {filtro_sql}
      AND deudor.documento IN {docs_sql}
    GROUP BY
        obligacion.idObligacion,
        obligacion.deudor_id,
        deudor.documento,
        obligacion.Operador_id,
        persona.primer_nombre,
        obligacion.producto,
        obligacion.moneda,
        obligacion.nrooperacion,
        obligacion.operacion,
        deudor.razon_social,
        deudor.sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        TotalCapital,
        TotalDeuda,
        obligacion.IdSegmento,
        obligacion.fecha_vencimiento,
        obligacion.Tipo_InicioGestion
    """
    return pd.read_sql(query, engine)

def get_gestiones_actuales(campanas: tuple, documentos: tuple) -> pd.DataFrame:
    if not documentos:
        return pd.DataFrame()
        
    filtro_sql = f"({', '.join(map(str, campanas))})"
    docs_sql = f"({', '.join(repr(str(d)) for d in documentos)})"
    engine = get_engine()
    
    # Aquí seguimos la misma logica de Negociaciones.py, filtrando por los códigos 1,3,10,13,14,15 y fecha actual (o 3 meses), 
    # pero obligando a que sean gestiones de las compañas actuales.
    query = f"""
    SELECT
        CONCAT('X', deudor.documento) AS Doc_Cartera,
        MIN(resultado.codigo)      AS MejorCodigo,
        SUBSTRING_INDEX(
            GROUP_CONCAT(resultado.codigo
                         ORDER BY gestion.fecha_gestion DESC),
            ',', 1
        )                          AS UltimoCodigo,
        MAX(gestion.fecha_gestion) AS FechaUltimaGestion,
        COUNT(gestion.idGestion)   AS NroGestiones
    FROM gestion
    INNER JOIN campana
        ON campana.idCampana = gestion.Campana_id
       AND campana.idCampana IN {filtro_sql}
    INNER JOIN deudor
        ON deudor.idDeudor = gestion.Deudor_id
    INNER JOIN resultado
        ON resultado.idResultado = gestion.Resultado_id
    WHERE gestion.eliminado      = 0
      AND gestion.tipogestion_id IN (1, 3, 10, 13, 14, 15)
      AND gestion.fecha_gestion  >= DATE_FORMAT(CURRENT_DATE - INTERVAL 3 MONTH, '%%Y-%%m-01')
      AND deudor.documento IN {docs_sql}
    GROUP BY
        deudor.documento
    """
    return pd.read_sql(query, engine)

def procesar_cartera(cartera_id, ruta_destino):
    start_time = time.time()
    print(f"\n==========================================")
    print(f"Iniciando extracción especial de compromisos para cartera: {cartera_id}")
    
    df_cam = get_campanas((cartera_id,))
    if df_cam.empty:
        print("  [X] No se encontraron campañas activas para esta cartera. Saltando.")
        return
        
    campanas_activas = tuple(df_cam["idCampana"].tolist())
    nombre_cartera = df_cam["Cartera"].iloc[0]
    print(f"  [INFO] Campañas activas ({len(campanas_activas)}): {campanas_activas}")
    
    print(f"  > Buscando DNIs históricos desde {FECHA_INICIO} hasta {FECHA_FIN}...")
    dnis_historicos = get_dnis_historicos(cartera_id)
    if not dnis_historicos:
        print("  [OK] No se encontraron DNIs con los códigos objetivo en el rango de fechas.")
        elapsed = time.time() - start_time
        print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")
        return
    print(f"  [INFO] {len(dnis_historicos)} DNIs históricos con códigos {CODIGOS_OBJETIVO} hallados")
    
    print("  > Cargando información actual de obligaciones para estos clientes...")
    df_cli = get_clientes(campanas_activas, dnis_historicos)
    if df_cli.empty:
        print("  [OK] No se encontraron obligaciones activas para estos clientes.")
        elapsed = time.time() - start_time
        print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")
        return
        
    df_cli["Doc_Cartera"] = df_cli["Doc_Cartera"].astype(str).str[1:]
    
    # Filtrar solo a los que tienen obligación activa para buscar gestiones
    documentos_objetivo = tuple(df_cli["Doc_Cartera"].unique())
    print(f"  [INFO] {len(documentos_objetivo)} de esos clientes continúan asignados. Obteniendo sus gestiones del mes actual...")
    
    df_ges = get_gestiones_actuales(campanas_activas, documentos_objetivo)
    
    if not df_ges.empty:
        df_ges["Doc_Cartera"] = df_ges["Doc_Cartera"].astype(str).str[1:]
        df_ges["MejorCodigo"] = pd.to_numeric(df_ges["MejorCodigo"], errors="coerce")
        # Usamos LEFT JOIN para no perder a los clientes que no tienen gestiones este mes
        df = df_cli.merge(df_ges, on="Doc_Cartera", how="left")
    else:
        # Si nadie tiene gestiones este mes, igual mostramos a los 18
        df = df_cli.copy()
        df["MejorCodigo"] = np.nan
        df["UltimoCodigo"] = np.nan
        df["FechaUltimaGestion"] = pd.NaT
        df["NroGestiones"] = 0
        
    if df.empty:
        print("  [OK] Ninguno de estos clientes activos tiene gestiones válidas en la campaña actual.")
        elapsed = time.time() - start_time
        print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")
        return
    
    # Merge campanas
    df = df.merge(
        df_cam[["idCampana", "idCartera", "Cartera", "Mes"]],
        left_on="campana_id",
        right_on="idCampana",
        how="left"
    )
    
    # Columnas adicionales calculadas
    df["ResultadoNegociación"] = df["MejorCodigo"].map(DICT_MEJOR_CODIGO)
    df["MejorCodigoGestion"] = df["MejorCodigo"]
    df["MejorResultadoGestion"] = df["ResultadoNegociación"]
    df["campana"] = df["desc_campania"]
    
    # El Asesor ya viene en la consulta de BD
    df["Asesor"] = df["Asesor"].fillna("Sin Asesor")
    
    df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce")
    df["anio_castigo"] = df["fecha_vencimiento"].dt.year
    
    condiciones = [
        (df["TotalCapital"] <= 500),
        (df["TotalCapital"] <= 1000),
        (df["TotalCapital"] <= 3000),
        (df["TotalCapital"] <= 5000),
        (df["TotalCapital"] <= 15000),
    ]
    categorias = [
        "1.- [0 - 500]",
        "2.- [501 - 1000]",
        "3.- [1001 - 3000]",
        "4.- [3001 - 5000]",
        "5.- [5001 - 15000]",
    ]
    df["RangoCapital"] = np.select(condiciones, categorias, default="6.- [+15000]")
    df = df.sort_values(by=["RangoCapital", "TotalCapital"], ascending=[False, False])
    
    cols_orden = [
        "Doc_Cartera", "Asesor", "producto", "moneda", "NombreDeudor",
        "Cartera", "Mes", "desc_campania", "monto_campania",
        "TotalCapital", "TotalDeuda", "RangoCapital", "MejorResultadoGestion",
        "anio_castigo", "FechaUltimaGestion", "NroGestiones", "Tipo_InicioGestion"
    ]
    
    cols_finales = [c for c in cols_orden if c in df.columns]
    df = df[cols_finales]
    
    # Limpiar el nombre de posibles caracteres problemáticos para rutas
    nombre_limpio = str(nombre_cartera)
    for ch in ['\\', '/', ':', '*', '?', '"', '<', '>', '|', ' ']:
        nombre_limpio = nombre_limpio.replace(ch, '_')
        
    os.makedirs(ruta_destino, exist_ok=True)
    nombre_archivo = f"Extraer_Compromisos_{nombre_limpio}_{FECHA_INICIO}_al_{FECHA_FIN}.csv"
    ruta_completa = os.path.join(ruta_destino, nombre_archivo)
    
    df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")
    print(f"  [OK] Guardado: {len(df):,} registros en {nombre_archivo}")
    
    elapsed = time.time() - start_time
    print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")

def main():
    total_start = time.time()
    
    print(f"Iniciando extracción para las carteras: {CARTERAS_ACTIVAS}")
    for c_id in CARTERAS_ACTIVAS:
        procesar_cartera(c_id, ruta_destino)
        
    total_elapsed = time.time() - total_start
    print(f"\n==========================================")
    print(f"[OK] PROCESO TOTAL FINALIZADO EN {total_elapsed:.2f} segundos.")
    print(f"==========================================\n")

if __name__ == "__main__":
    main()
