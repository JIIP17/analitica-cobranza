"""
listar_limpieza_historica.py
============================
FASE 1 - Item 5 (ANALISIS-020 / TAREA-059) [Actualizado con H2]:
Identifica y lista en cada carpeta 'Estrategia DD-MM' histórica los archivos
candidatos a eliminación:
1. En carpetas CON telefono_manejo_scoring_tel.csv válido:
   - Se listan para eliminar telefono_manejo.csv y telefono_manejo_scoring*.csv
2. En carpetas SIN telefono_manejo_scoring_tel.csv (carpetas históricas antiguas):
   - Se CONSERVA SIEMPRE telefono_manejo.csv (para entrenamiento del motor).
   - Se listan para eliminar telefono_manejo_scoring.csv y telefono_manejo_scoring_cortado.csv.

SOLO LISTA: no modifica ni borra ningún archivo.
El borrado requiere autorización explícita de Analista.
"""

import os
import sys
import re
from datetime import datetime

# Importar configuración de carteras
sys.dont_write_bytecode = True
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import cartera_config as cfgmod

PATRON_ESTRATEGIA = re.compile(r"Estrategia (\d{2}-\d{2})", re.IGNORECASE)

def formato_tamano(bytes_val):
    gib = bytes_val / (1024**3)
    gb = bytes_val / 1e9
    if bytes_val >= 1024**3:
        return f"{gib:.2f} GiB ({gb:.2f} GB)"
    elif bytes_val >= 1024**2:
        return f"{bytes_val / (1024**2):.2f} MB"
    elif bytes_val >= 1024:
        return f"{bytes_val / 1024:.2f} KB"
    return f"{bytes_val} B"

def resolver_ruta_auditoria(nombre_cartera):
    # La auditoría previa a la migración debe auditar la ubicación real de los datos
    # históricos en DATA_ROOT (donde están las 107 carpetas de Cartera_C y 137 de CARTERA_B).
    sub = "CARTERA_C" if nombre_cartera == "CARTERA_C" else "CARTERA_B"
    ruta_local = os.path.join(cfgmod.DATA_ROOT, sub)
    if os.path.exists(ruta_local):
        for root, dirs, _ in os.walk(ruta_local):
            if any(PATRON_ESTRATEGIA.search(d) for d in dirs):
                return ruta_local
    return cfgmod.CARTERAS[nombre_cartera]["dir"]

def auditar_cartera(nombre_cartera, ruta_base):
    print(f"\n{'='*80}")
    print(f"CARTERA: {nombre_cartera}")
    print(f"Ruta base auditada: {ruta_base}")
    print(f"{'='*80}")
    
    if not os.path.exists(ruta_base):
        print(f"  [X] No existe la ruta: {ruta_base}")
        return [], 0, 0, 0
    
    carpetas_con_final = []
    carpetas_sin_final = []
    archivos_a_eliminar = []
    bytes_liberables_con_final = 0
    bytes_liberables_sin_final = 0
    
    for root, dirs, files in os.walk(ruta_base):
        base_name = os.path.basename(root)
        if not PATRON_ESTRATEGIA.search(base_name):
            continue
        
        p_final = os.path.join(root, "telefono_manejo_scoring_tel.csv")
        tiene_final_valido = os.path.exists(p_final) and os.path.getsize(p_final) > 1024
        rel_path = os.path.relpath(root, ruta_base)
        
        if tiene_final_valido:
            carpetas_con_final.append(root)
            sz_final = os.path.getsize(p_final)
            borrables_carpeta = []
            sz_carpeta = 0
            
            for f in files:
                f_low = f.lower()
                # En carpetas con final valido, se eliminan telefono_manejo y los scorings intermedios
                if f_low == "telefono_manejo.csv" or (f_low.startswith("telefono_manejo_scoring") and "scoring_tel" not in f_low):
                    p_file = os.path.join(root, f)
                    sz = os.path.getsize(p_file)
                    borrables_carpeta.append((f, sz))
                    archivos_a_eliminar.append((p_file, sz))
                    sz_carpeta += sz
            
            bytes_liberables_con_final += sz_carpeta
            detalles = ", ".join(f"{nom} ({formato_tamano(sz)})" for nom, sz in borrables_carpeta) if borrables_carpeta else "Ningún intermedio"
            print(f"  [CON FINAL] {rel_path:45s} | Final: {formato_tamano(sz_final):15s} | A eliminar: {detalles}")
        else:
            carpetas_sin_final.append(root)
            borrables_carpeta = []
            sz_carpeta = 0
            
            for f in files:
                f_low = f.lower()
                # H2: En carpetas sin final, se conserva siempre telefono_manejo.csv y se listan solo scorings
                if f_low.startswith("telefono_manejo_scoring") and "scoring_tel" not in f_low:
                    p_file = os.path.join(root, f)
                    sz = os.path.getsize(p_file)
                    borrables_carpeta.append((f, sz))
                    archivos_a_eliminar.append((p_file, sz))
                    sz_carpeta += sz
            
            bytes_liberables_sin_final += sz_carpeta
            if borrables_carpeta:
                detalles = ", ".join(f"{nom} ({formato_tamano(sz)})" for nom, sz in borrables_carpeta)
                print(f"  [SIN FINAL] {rel_path:45s} | Conserva telefono_manejo.csv | A eliminar: {detalles}")
            else:
                print(f"  [SIN FINAL] {rel_path:45s} | Conserva telefono_manejo.csv | 0 scorings a eliminar")
            
    total_bytes = bytes_liberables_con_final + bytes_liberables_sin_final
    print(f"\nResumen {nombre_cartera}:")
    print(f"  - Carpetas CON _scoring_tel valido   : {len(carpetas_con_final)}")
    print(f"    -> Liberable en estas carpetas      : {formato_tamano(bytes_liberables_con_final)}")
    print(f"  - Carpetas SIN _scoring_tel (antiguas): {len(carpetas_sin_final)} (conservan telefono_manejo.csv)")
    print(f"    -> Liberable en estas carpetas (H2) : {formato_tamano(bytes_liberables_sin_final)}")
    print(f"  - Total archivos listados para borrado: {len(archivos_a_eliminar)}")
    print(f"  - Total espacio a liberar             : {formato_tamano(total_bytes)}")
    
    return archivos_a_eliminar, total_bytes, len(carpetas_con_final), len(carpetas_sin_final), bytes_liberables_con_final, bytes_liberables_sin_final

def main():
    print("="*80)
    print("INVENTARIO Y LISTADO DE LIMPIEZA HISTÓRICA (FASE 1 - ANALISIS-020)")
    print(f"Fecha de auditoría: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)
    
    carteras_auditar = ["CARTERA_C", "CARTERA_B"]
    gran_total_archivos = 0
    gran_total_bytes = 0
    gran_total_con_final = 0
    gran_total_sin_final = 0
    gran_total_bytes_con = 0
    gran_total_bytes_sin = 0
    
    for c in carteras_auditar:
        ruta = resolver_ruta_auditoria(c)
        archs, b_lib, con, sin, b_con, b_sin = auditar_cartera(c, ruta)
        gran_total_archivos += len(archs)
        gran_total_bytes += b_lib
        gran_total_con_final += con
        gran_total_sin_final += sin
        gran_total_bytes_con += b_con
        gran_total_bytes_sin += b_sin
            
    print(f"\n{'='*80}")
    print("GRAN TOTAL GENERAL (CARTERA_C + CARTERA_B):")
    print(f"  - Carpetas CON _scoring_tel valido           : {gran_total_con_final}")
    print(f"    -> Espacio liberable en carpetas con final : {gran_total_bytes_con / (1024**3):.2f} GiB ({gran_total_bytes_con / 1e9:.2f} GB)")
    print(f"  - Carpetas SIN _scoring_tel (antiguas)       : {gran_total_sin_final} (telefono_manejo.csv 100% conservado)")
    print(f"    -> Espacio liberable en carpetas sin final : {gran_total_bytes_sin / (1024**3):.2f} GiB ({gran_total_bytes_sin / 1e9:.2f} GB)")
    print(f"  - Total archivos intermedios listados        : {gran_total_archivos}")
    print(f"  - Total espacio a liberar (decimal GB)       : {gran_total_bytes / 1e9:.2f} GB")
    print(f"  - Total espacio a liberar (binario GiB)      : {gran_total_bytes / (1024**3):.2f} GiB")
    print(f"  - Total bytes exactos                        : {gran_total_bytes:,} bytes")
    print(f"{'='*80}")
    print("[!] AVISO IMPORTANTE: Este script es de SOLO LECTURA. Ningun archivo fue eliminado.")
    print("    El borrado fisico requiere autorizacion previa y explicita de Analista (Analista).")
    print("="*80)

if __name__ == "__main__":
    main()
