"""
test_motor/prueba_doble_corrida.py
==================================
Prueba técnica de H1 (ANALISIS-020):
Simula dos corridas consecutivas de master_strategy en el mismo día:
1. Corrida 1: telefono_manejo (V1) -> motor -> 03 -> queda solo telefono_manejo_scoring_tel.csv
2. Corrida 2: llega telefono_manejo (V2) nuevo -> motor -> 03 ->
   Verifica que:
   a) El motor usa el archivo nuevo (telefono_manejo.csv) y no el viejo _scoring_tel.
   b) No se generan columnas duplicadas con sufijos _x o _y.
   c) La salida final tiene exactamente las mismas filas que el archivo nuevo.
   d) Los archivos intermedios se eliminan y solo queda el final _scoring_tel nuevo.
"""

import os
import sys
import shutil
import pandas as pd
import importlib

# Configurar rutas
TEST_MOTOR_DIR = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(TEST_MOTOR_DIR)
SCRIPTS_DIR = os.path.join(RAIZ, "motor_priorizacion_v1")

sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS_DIR)
sys.path.insert(0, TEST_MOTOR_DIR)

import cartera_config as cfgmod
spec_motor = importlib.util.spec_from_file_location("motor", os.path.join(SCRIPTS_DIR, "00_motor_priorizacion.py"))
motor = importlib.util.module_from_spec(spec_motor)
spec_motor.loader.exec_module(motor)

spec_03 = importlib.util.spec_from_file_location("score03", os.path.join(SCRIPTS_DIR, "03_scoring_telefonos.py"))
score03 = importlib.util.module_from_spec(spec_03)
spec_03.loader.exec_module(score03)

# Directorio de prueba aislado
SANDBOX = os.path.join(TEST_MOTOR_DIR, "sandbox_doble_corrida")
HOY_FOLDER = os.path.join(SANDBOX, "Estrategia 28-10 (50-CARTERA_B-Castigo)")

# Base real de CARTERA_B para la prueba (N filas)
FUENTE_CARTERA_B = os.path.join(RAIZ, "CARTERA_B", "SETIEMBRE", "Estrategia 30-09 (50-CARTERA_B-Castigo)", "telefono_manejo.csv")

def preparar_sandbox():
    if os.path.exists(SANDBOX):
        shutil.rmtree(SANDBOX)
    os.makedirs(HOY_FOLDER, exist_ok=True)

def verificar_columnas_xy(df, etapa):
    cols_xy = [c for c in df.columns if c.endswith("_x") or c.endswith("_y")]
    print(f"    [{etapa}] Verificando columnas _x/_y: {len(cols_xy)} encontradas {cols_xy}")
    assert len(cols_xy) == 0, f"ERROR: Se encontraron columnas con sufijo _x/_y en {etapa}: {cols_xy}"

def correr_test():
    print("=" * 80)
    print("INICIO DE PRUEBA: DOBLE CORRIDA EN EL MISMO DÍA (H1)")
    print("=" * 80)
    preparar_sandbox()

    # Cargar datos base
    df_base = pd.read_csv(FUENTE_CARTERA_B, dtype=str)
    n_base = len(df_base)
    print(f"Base de prueba original: {n_base:,} filas ({FUENTE_CARTERA_B})")

    # Crear V1 (primer lote del día, ej. primeras 5,000 filas)
    df_v1 = df_base.iloc[:5000].copy()
    n_v1 = len(df_v1)
    p_tel = os.path.join(HOY_FOLDER, "telefono_manejo.csv")
    df_v1.to_csv(p_tel, index=False, encoding="utf-8-sig")
    print(f"\n--- PASO 1: PRIMERA CORRIDA (V1) ---")
    print(f"Creado telefono_manejo.csv (V1) con {n_v1:,} filas")

    # 1.1 Ejecutar motor sobre HOY_FOLDER
    print("  -> Ejecutando 00_motor_priorizacion...")
    # Mockear hoy_folder en el motor para que apunte a nuestro sandbox
    cfg_cartera_b = cfgmod.CARTERAS["CARTERA_B"].copy()
    cfg_cartera_b["dir"] = os.path.join(RAIZ, "CARTERA_B")  # para cohortes historicas
    
    # scored de hoy
    hoy_foto, _ = motor.leer_foto("2026-09-30", HOY_FOLDER, cfg_cartera_b)
    assert len(hoy_foto) > 0, "leer_foto no retorno registros"
    
    # Simular scored
    score_cols = ["p_pago", "p_negociacion", "p_contacto", "valor_esperado", "valor_negociacion",
                  "En_Seguimiento", "Cuadrante_Cobranza", "Cuadrante_Motivo"]
    scored = hoy_foto[["Doc_Cartera"]].copy()
    for col in score_cols:
        scored[col] = 0.5 if "p_" in col else 1
    
    # Motor escribe telefono_manejo_scoring.csv a partir de p_tel
    p_tel_in = motor._hallar(HOY_FOLDER, ["telefono_manejo"])
    assert p_tel_in is not None, "Motor no encontro telefono_manejo"
    p_sc = os.path.join(HOY_FOLDER, "telefono_manejo_scoring.csv")
    motor._escribir_telefonos(p_tel_in, scored, p_sc)
    print(f"  -> Motor escribio: telefono_manejo_scoring.csv ({os.path.getsize(p_sc):,} bytes)")

    # 1.2 Ejecutar 03 sobre HOY_FOLDER
    print("  -> Ejecutando 03_scoring_telefonos...")
    class Args:
        v1 = True
        sin_ht = True
        sin_historico = True
        cartera = None
    score03.procesar_cartera(HOY_FOLDER, Args())
    
    p_final = os.path.join(HOY_FOLDER, "telefono_manejo_scoring_tel.csv")
    assert os.path.exists(p_final), "03 no creo telefono_manejo_scoring_tel.csv"
    assert not os.path.exists(p_tel), "telefono_manejo.csv debio ser eliminado"
    assert not os.path.exists(p_sc), "telefono_manejo_scoring.csv debio ser eliminado"
    
    df_res1 = pd.read_csv(p_final, dtype=str)
    print(f"  [OK Corrida 1] Archivo final unico: {len(df_res1):,} filas")
    verificar_columnas_xy(df_res1, "Final Corrida 1")
    assert len(df_res1) == n_v1, f"Filas {len(df_res1)} != {n_v1}"

    # -------------------------------------------------------------------------
    # PASO 2: SEGUNDA CORRIDA EN EL MISMO DÍA (Llega V2 con N filas)
    # -------------------------------------------------------------------------
    print(f"\n--- PASO 2: SEGUNDA CORRIDA EN EL MISMO DÍA (V2) ---")
    print(f"Estado antes de corrida 2 en carpeta: {[f for f in os.listdir(HOY_FOLDER)]}")
    assert "telefono_manejo_scoring_tel.csv" in os.listdir(HOY_FOLDER), "_scoring_tel de corrida 1 debe estar presente"
    
    # telefonos1 regenera telefono_manejo.csv (V2: N filas completas)
    df_base.to_csv(p_tel, index=False, encoding="utf-8-sig")
    print(f"telefonos1 escribio nuevo telefono_manejo.csv (V2) con {n_base:,} filas")
    print(f"Archivos presentes ahora: {[f for f in os.listdir(HOY_FOLDER)]}")

    # 2.1 Motor corre de nuevo
    print("  -> Motor ejecuta corrida 2...")
    # Verificar orden de busqueda en _hallar
    hallado = motor._hallar(HOY_FOLDER, ["telefono_manejo", "telefono_manejo_scoring_tel"])
    print(f"  -> motor._hallar eligio: {os.path.basename(hallado)}")
    assert os.path.basename(hallado) == "telefono_manejo.csv", f"Motor debio elegir telefono_manejo.csv pero eligio {hallado}"

    # Motor exige telefono_manejo en l.790
    p_tel_in2 = motor._hallar(HOY_FOLDER, ["telefono_manejo"])
    assert p_tel_in2 is not None, "Motor debe encontrar telefono_manejo.csv"
    
    # Motor escribe telefono_manejo_scoring.csv
    motor._escribir_telefonos(p_tel_in2, scored, p_sc)
    print(f"  -> Motor escribio nuevo telefono_manejo_scoring.csv ({os.path.getsize(p_sc):,} bytes)")
    
    df_sc2 = pd.read_csv(p_sc, dtype=str)
    print(f"  -> telefono_manejo_scoring.csv tiene {len(df_sc2):,} filas")
    assert len(df_sc2) == n_base, f"Filas {len(df_sc2)} != {n_base} (debio usar V2)"
    verificar_columnas_xy(df_sc2, "telefono_manejo_scoring Corrida 2")

    # 2.2 03 corre de nuevo
    print("  -> 03_scoring_telefonos ejecuta corrida 2...")
    f_in_03 = score03._hallar(HOY_FOLDER, ["telefono_manejo_scoring", "telefono_manejo"])
    print(f"  -> score03._hallar eligio: {os.path.basename(f_in_03)}")
    assert os.path.basename(f_in_03) == "telefono_manejo_scoring.csv", f"03 debio elegir telefono_manejo_scoring.csv pero eligio {f_in_03}"
    
    score03.procesar_cartera(HOY_FOLDER, Args())

    # 2.3 Verificaciones finales
    print("\n--- VERIFICACIONES FINALES TRAS CORRIDA 2 ---")
    archivos_finales = [f for f in os.listdir(HOY_FOLDER) if f.startswith("telefono_manejo")]
    print(f"Archivos 'telefono_manejo*' en carpeta: {archivos_finales}")
    assert archivos_finales == ["telefono_manejo_scoring_tel.csv"], f"Solo debio quedar _scoring_tel pero quedo {archivos_finales}"
    
    df_final2 = pd.read_csv(p_final, dtype=str)
    print(f"Filas de telefono_manejo_scoring_tel.csv: {len(df_final2):,} (esperado: {n_base:,})")
    assert len(df_final2) == n_base, f"ERROR: Se esperaban {n_base} filas de V2, pero hay {len(df_final2)}"
    verificar_columnas_xy(df_final2, "Final Corrida 2")

    print("\n" + "=" * 80)
    print("RESULTADO DE LA PRUEBA: EXITOSA (100% CONFORME)")
    print("  [OK] El motor uso el archivo nuevo (telefono_manejo.csv) ignorando el _scoring_tel viejo.")
    print(f"  [OK] Cero columnas con sufijos _x o _y en todas las etapas.")
    print(f"  [OK] Filas finales ({len(df_final2):,}) coinciden exactamente con la nueva entrada ({n_base:,}).")
    print(f"  [OK] Limpieza automatica dejo unicamente el archivo final telefono_manejo_scoring_tel.csv.")
    print("=" * 80)

    # Limpiar sandbox de prueba
    shutil.rmtree(SANDBOX)

if __name__ == "__main__":
    correr_test()
