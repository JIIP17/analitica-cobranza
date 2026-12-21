import os
import sys
import time
import pandas as pd
from sqlalchemy import text
from db_config import get_engine
from db_config import get_data_root

# ─────────────────────────────────────────────
# CONEXIÓN
# ─────────────────────────────────────────────
ENGINE = get_engine(pool_pre_ping=True)

if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ─────────────────────────────────────────────
# CONFIGURACIÓN DE RUTAS Y COLUMNAS
# ─────────────────────────────────────────────
CARTERAS_DEFAULT = "19"  # 19 = Cartera_C Masiva

# Carpeta de salida fija requerida
RUTA_SALIDA_DIR = os.path.join(get_data_root(), "cosecha_faltante")

# 34 Columnas exactas de la plantilla 'Estrategia manual_Actualizar Obligaciones.xlsx'
COLUMNAS_SUBIDA_CRM_SISTEMA = [
    "ID", "NROOPERACION", "OPERACION", "PRODUCTO", "MONEDA", "CAPITAL",
    "DEUDA_TOTAL", "DEUDA_VENCIDA", "MONTO_CAMPANA", "DESC_CAMPANA",
    "MONTO_CAMP_MIN", "DESC_CAMP_MIN", "DIAS_MORA", "FECHA_VENCIMIENTO",
    "NROCUOTA", "PLAZO", "ORIGEN", "COSECHA", "SEGMENTO", "SEGMENTO_ID",
    "PRIORIDAD", "ESTRATEGIA1", "ESTRATEGIA2", "ESTRATEGIA3",
    "FECH_ASIGNACION", "ID_OPERADOR", "ACTIVO", "RETIRADO",
    "MONTO_ESTUDIO", "TIENE_PAGO", "FECHA_PAGO", "MONTO_PAGO",
    "MONTO_NEGOCIACION", "TIPO_COMISION_ID"
]


def obtener_dos_ultimas_campanas(cartera_id: int, conn) -> tuple:
    """
    Obtiene la campaña actual (más reciente) y la campaña anterior para una cartera,
    ordenando por fecha de inicio y luego por idCampana.
    Retorna (camp_actual, camp_anterior) como diccionarios, o (None, None) si no hay suficientes.
    """
    query = text("""
        SELECT idCampana, Cartera_id, nombre, activo, fecha_inicio, fecha_fin
        FROM campana
        WHERE Cartera_id = :cid AND eliminado = 0
        ORDER BY fecha_inicio DESC, idCampana DESC
        LIMIT 2;
    """)
    df = pd.read_sql(query, conn, params={"cid": cartera_id})
    if len(df) < 2:
        return None, None
    return df.iloc[0].to_dict(), df.iloc[1].to_dict()


def consultar_cosechas_faltantes(camp_actual: dict, camp_anterior: dict, conn) -> pd.DataFrame:
    """
    Cruza obligaciones de la campaña actual contra la campaña anterior para el mismo nrooperacion,
    identificando aquellas que tienen cosecha vacía en la actual pero sí tenían en la anterior.
    """
    id_act = int(camp_actual["idCampana"])
    id_ant = int(camp_anterior["idCampana"])

    query = text("""
        SELECT
            d.documento          AS DNI,
            o_act.nrooperacion   AS NroOperacion,
            o_act.operacion      AS Operacion,
            o_ant.cosecha        AS Cosecha_Anterior,
            o_act.cosecha        AS Cosecha_Actual
        FROM obligacion o_act
        INNER JOIN deudor d
            ON  d.idDeudor = o_act.Deudor_id
        LEFT JOIN obligacion o_ant
            ON  o_ant.nrooperacion = o_act.nrooperacion
            AND o_ant.campana_id   = :id_ant
        WHERE
            o_act.campana_id  = :id_act
            AND o_act.activo    = 1
            AND o_act.eliminado = 0
            -- Sin cosecha en campaña actual
            AND (o_act.cosecha IS NULL OR TRIM(o_act.cosecha) = '')
            -- Con cosecha en campaña anterior
            AND o_ant.cosecha IS NOT NULL
            AND TRIM(o_ant.cosecha) <> ''
        ORDER BY d.documento, o_act.nrooperacion
    """)

    df = pd.read_sql(
        query,
        conn,
        params={"id_act": id_act, "id_ant": id_ant},
        dtype={"DNI": str, "NroOperacion": str, "Operacion": str}
    )

    return df


def generar_archivo_subida(df: pd.DataFrame) -> pd.DataFrame:
    """
    Genera el DataFrame con las 34 columnas exactas requeridas por Crm_Sistema para la
    actualización masiva de obligaciones, rellenando únicamente:
    - NROOPERACION
    - OPERACION
    - COSECHA (recuperada de la campaña anterior)
    """
    df_subida = pd.DataFrame(index=df.index, columns=COLUMNAS_SUBIDA_CRM_SISTEMA)
    df_subida["NROOPERACION"] = df["NroOperacion"].astype(str)
    df_subida["OPERACION"] = df["Operacion"].astype(str)
    df_subida["COSECHA"] = df["Cosecha_Anterior"].astype(str)
    return df_subida


def guardar_archivos(
    df_verif: pd.DataFrame,
    df_subida: pd.DataFrame,
    nom_cartera_clean: str,
    mes_act_clean: str,
    mes_ant_clean: str,
    ruta_salida_dir: str
):
    """
    Exporta dos archivos:
    1. Archivo de Verificación: Diagnóstico detallado con DNI, NroOperación, Operación y cosechas.
    2. Archivo para Subir: Formato CSV exacto de 34 columnas listo para carga directa a Crm_Sistema.
    """
    os.makedirs(ruta_salida_dir, exist_ok=True)
    total = len(df_verif)

    # 1. Archivo de Verificación
    nom_verif = f"verificacion_cosecha_{nom_cartera_clean}_{mes_act_clean}_vs_{mes_ant_clean}"
    if total > 200_000:
        ruta_verif = os.path.join(ruta_salida_dir, f"{nom_verif}.csv")
        df_verif.to_csv(ruta_verif, index=False, encoding="utf-8-sig")
    else:
        try:
            ruta_verif = os.path.join(ruta_salida_dir, f"{nom_verif}.xlsx")
            df_verif.to_excel(ruta_verif, index=False)
        except Exception:
            ruta_verif = os.path.join(ruta_salida_dir, f"{nom_verif}.csv")
            df_verif.to_csv(ruta_verif, index=False, encoding="utf-8-sig")

    # 2. Archivo para Subir directamente (CSV con formato de 34 columnas de Crm_Sistema)
    nom_subida = f"SUBIR_cosecha_{nom_cartera_clean}_{mes_act_clean}.csv"
    ruta_subida = os.path.join(ruta_salida_dir, nom_subida)
    df_subida.to_csv(ruta_subida, index=False, encoding="utf-8-sig")

    print(f"\n  📁 ARCHIVOS GENERADOS EN: {ruta_salida_dir}")
    print(f"  [1] Verificación : {os.path.basename(ruta_verif)} ({total:,} filas)")
    print(f"  [2] Para Subir   : {os.path.basename(ruta_subida)} (Formato 34 col Crm_Sistema)")


def procesar_cartera(cartera_id: int, conn, ruta_salida_dir: str):
    # Obtener nombre de la cartera
    df_cartera = pd.read_sql(
        text("SELECT nombre FROM cartera WHERE idCartera = :cid"),
        conn,
        params={"cid": cartera_id},
    )
    nom_cartera = df_cartera.iloc[0]["nombre"] if not df_cartera.empty else f"Cartera_{cartera_id}"
    nom_cartera_clean = nom_cartera.replace(" ", "_").replace("/", "_")

    print(f"\n{'='*60}")
    print(f"▶ Procesando Cartera [{cartera_id}] {nom_cartera}")
    print(f"{'='*60}")

    camp_act, camp_ant = obtener_dos_ultimas_campanas(cartera_id, conn)
    if not camp_act or not camp_ant:
        print(f"⚠️ No se encontraron al menos 2 campañas para la cartera {cartera_id}.")
        return

    print(f"  • Campaña Actual   : [{camp_act['idCampana']}] {camp_act['nombre']}")
    print(f"  • Campaña Anterior : [{camp_ant['idCampana']}] {camp_ant['nombre']}")

    t_start = time.perf_counter()
    df_res = consultar_cosechas_faltantes(camp_act, camp_ant, conn)
    t_query = time.perf_counter() - t_start

    total = len(df_res)
    print(f"  [OK] {total:,} registros encontrados en {t_query:.2f} s")

    if not df_res.empty:
        # Renombrar columnas para reporte legible
        nom_act_clean = str(camp_act["nombre"]).strip().replace(" ", "_")
        nom_ant_clean = str(camp_ant["nombre"]).strip().replace(" ", "_")

        df_verif = df_res.copy()
        df_verif.rename(
            columns={
                "Cosecha_Anterior": f"Cosecha_{nom_ant_clean}",
                "Cosecha_Actual": f"Cosecha_{nom_act_clean}",
            },
            inplace=True,
        )

        print(f"\n  Muestra de los primeros registros:")
        print(df_verif.head(5).to_string(index=False))

        print(f"\n  Top 10 cosechas recuperables desde {camp_ant['nombre']}:")
        print(df_res["Cosecha_Anterior"].value_counts().head(10).to_string())

        # Construir dataframe de subida directa
        df_subida = generar_archivo_subida(df_res)

        # Guardar ambos archivos en la carpeta destino
        guardar_archivos(
            df_verif, df_subida, nom_cartera_clean, nom_act_clean, nom_ant_clean, ruta_salida_dir
        )
    else:
        print(f"  [!] No se encontraron registros con cosecha faltante para esta cartera.")


def parsear_carteras(args: list) -> list:
    """Valida y extrae IDs de carteras desde los argumentos."""
    if len(args) <= 1:
        return [int(c.strip()) for c in CARTERAS_DEFAULT.split(",") if c.strip().isdigit()]

    tokens = args[1].split(",")
    carteras = []
    invalidos = []
    for t in tokens:
        t_clean = t.strip()
        if t_clean.isdigit():
            carteras.append(int(t_clean))
        elif t_clean:
            invalidos.append(t_clean)

    if invalidos:
        print(f"⚠️ Advertencia: Se ignoraron los siguientes valores no numéricos de cartera: {invalidos}")

    if not carteras:
        print("❌ Error: No se especificó ningún ID de cartera válido.")
        print("   Uso: python cosecha_faltante.py 19,44,50")
        sys.exit(1)

    return carteras


def main():
    start_time = time.perf_counter()
    carteras = parsear_carteras(sys.argv)

    print("=" * 60)
    print("  VERIFICADOR Y GENERADOR DE COSECHAS FALTANTES")
    print(f"  Carteras a evaluar: {carteras}")
    print(f"  Destino de salida : {RUTA_SALIDA_DIR}")
    print("=" * 60)

    with ENGINE.connect() as conn:
        for cid in carteras:
            procesar_cartera(cid, conn, RUTA_SALIDA_DIR)

    print(f"\n⏱️ Tiempo total de ejecución: {time.perf_counter() - start_time:.2f} s")


if __name__ == "__main__":
    main()
