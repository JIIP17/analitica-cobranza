# test_motor\prueba_historia_scoring_tel.py
# FASE 1 - Item 4: Comparar corrida del motor con telefono_manejo vs telefono_manejo_scoring_tel en historial.

import os
import sys
import importlib.util
import time
import pandas as pd
import numpy as np

RAIZ     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(RAIZ, "motor_priorizacion_v1")
PRUEBA = os.path.join(RAIZ, "pruebas_motor")

sys.dont_write_bytecode = True
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

def correr_motor(modo):
    print(f"\n{'='*70}\n[TEST MOTOR] Iniciando corrida en MODO: {modo}\n{'='*70}")
    t0 = time.time()
    
    out_dir = os.path.join(PRUEBA, f"salida_{modo}")
    cache_dir = os.path.join(PRUEBA, f"cache_{modo}")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(cache_dir, exist_ok=True)
    
    os.environ["MOTOR_OUT_DIR"] = out_dir
    os.environ["MOTOR_CACHE_DIR"] = cache_dir
    os.environ["MOTOR_SIN_TELEFONOS"] = "1"
    os.environ.pop("MOTOR_HASTA", None)
    
    spec = importlib.util.spec_from_file_location(f"motor_{modo}", os.path.join(SCRIPTS, "00_motor_priorizacion.py"))
    motor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(motor)
    
    # Interceptar _hallar según modo
    _orig_hallar = motor._hallar
    def _custom_hallar(folder, prefijos):
        if list(prefijos) == ["telefono_manejo"] or list(prefijos) == ["telefono_manejo_scoring_tel", "telefono_manejo"]:
            if modo == "solo_tel":
                prefs = ["telefono_manejo"]
            else:
                prefs = ["telefono_manejo_scoring_tel", "telefono_manejo"]
            return _orig_hallar(folder, prefs)
        return _orig_hallar(folder, prefijos)
    
    motor._hallar = _custom_hallar
    
    motor.correr_cartera("CARTERA_C")
    dur = time.time() - t0
    print(f"[TEST MOTOR] Corrida {modo} completada en {dur:.1f} segundos.")
    return os.path.join(out_dir, "scoring_motor_CARTERA_C.csv")

def comparar(ruta_a, ruta_b):
    print(f"\n{'='*70}\n[COMPARACIÓN] Comparando resultados:\n  A: {ruta_a}\n  B: {ruta_b}\n{'='*70}")
    df_a = pd.read_csv(ruta_a, dtype={"Doc_Cartera": str}, encoding="utf-8-sig").set_index("Doc_Cartera")
    df_b = pd.read_csv(ruta_b, dtype={"Doc_Cartera": str}, encoding="utf-8-sig").set_index("Doc_Cartera")
    
    print(f"Filas A: {len(df_a):,} | Filas B: {len(df_b):,}")
    assert len(df_a) == len(df_b), f"Difieren en filas: {len(df_a)} vs {len(df_b)}"
    
    diff_docs = set(df_a.index) ^ set(df_b.index)
    assert len(diff_docs) == 0, f"Difieren en Doc_Cartera: {len(diff_docs)}"
    
    j = df_a.join(df_b, lsuffix="_A", rsuffix="_B", how="inner")
    
    cambia_q = j["Cuadrante_Cobranza_A"] != j["Cuadrante_Cobranza_B"]
    print(f"Clientes que cambian de Cuadrante_Cobranza: {int(cambia_q.sum()):,}")
    
    print("\nMatriz de confusión Cuadrante_Cobranza:")
    print(pd.crosstab(j["Cuadrante_Cobranza_A"], j["Cuadrante_Cobranza_B"], margins=True).to_string())
    
    for col in ["p_pago", "p_negociacion", "p_contacto", "valor_esperado"]:
        if f"{col}_A" in j.columns and f"{col}_B" in j.columns:
            dif = (j[f"{col}_A"] - j[f"{col}_B"]).abs()
            print(f"\nDiferencia en {col}:")
            print(f"  Max |dif|: {dif.max():.8f}")
            print(f"  Mean |dif|: {dif.mean():.8f}")
            print(f"  Filas con |dif| > 0: {(dif > 0).sum():,}")
            print(f"  Filas con |dif| > 1e-6: {(dif > 1e-6).sum():,}")

if __name__ == "__main__":
    ruta_a = correr_motor("solo_tel")
    ruta_b = correr_motor("scoring_tel")
    comparar(ruta_a, ruta_b)
