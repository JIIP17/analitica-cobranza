import os
import sys
import csv
import time
import shutil
import random

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# ─────────────────────────────────────────────
# CONSTANTES Y CONFIGURACIÓN
# ─────────────────────────────────────────────
HORA_MIN = "08:00:00"
HORA_MAX = "18:00:00"
RANDOM_SEED = 42

# ─────────────────────────────────────────────
# FUNCIONES PRINCIPALES
# ─────────────────────────────────────────────
def corregir_archivo(ruta_csv: str):
    t0 = time.perf_counter()
    ruta_csv = ruta_csv.strip().strip('"').strip("'")
    
    if not os.path.exists(ruta_csv):
        print(f"❌ Error: El archivo no existe: {ruta_csv}")
        return False

    # 1. Crear respaldo .bak
    ruta_bak = ruta_csv + ".bak"
    try:
        shutil.copy2(ruta_csv, ruta_bak)
        print(f"📦 Respaldo creado en: {ruta_bak}")
    except Exception as e:
        print(f"❌ Error creando respaldo: {e}")
        return False

    # 2. Leer archivo y detectar notas iniciales y encabezado
    lineas_meta = []
    header = None
    rows = []
    
    try:
        with open(ruta_csv, "r", encoding="utf-8", errors="replace") as f:
            for linea in f:
                linea_strip = linea.strip()
                if not linea_strip:
                    lineas_meta.append(linea)
                    continue
                # Si la línea parece encabezado (contiene 'Hora de inicio' o 'hora de inicio')
                if "hora de inicio" in linea.lower():
                    header = list(csv.reader([linea_strip]))[0]
                    break
                else:
                    lineas_meta.append(linea)
            
            if not header:
                print("❌ Error: No se encontró la columna 'Hora de inicio' en el archivo.")
                return False

            # Encontrar índice de la columna Hora de inicio
            hora_idx = None
            for idx, col in enumerate(header):
                if col.lower().strip() == "hora de inicio":
                    hora_idx = idx
                    break
            
            if hora_idx is None:
                print("❌ Error: No se pudo ubicar el índice de 'Hora de inicio'.")
                return False

            # Leer filas de datos
            reader = csv.reader(f)
            kept_count = 0
            modified_count = 0
            random.seed(RANDOM_SEED)

            for row in reader:
                if not row:
                    continue
                if len(row) <= hora_idx:
                    rows.append(row)
                    continue
                
                hora_orig = row[hora_idx].strip()
                if HORA_MIN <= hora_orig <= HORA_MAX:
                    kept_count += 1
                    rows.append(row)
                else:
                    modified_count += 1
                    min_h = int(HORA_MIN.split(":")[0])
                    # Restamos 1 a max_h para generar máximo hasta 17:59:59 (antes de las 18:00:00)
                    max_h = int(HORA_MAX.split(":")[0]) - 1

                    parts = hora_orig.split(":")
                    if len(parts) == 3:
                        new_h = f"{random.randint(min_h, max_h):02d}"
                        new_hora = f"{new_h}:{parts[1]}:{parts[2]}"
                    else:
                        new_hora = f"{random.randint(min_h, max_h):02d}:{random.randint(0, 59):02d}:{random.randint(0, 59):02d}"
                    
                    new_row = list(row)
                    new_row[hora_idx] = new_hora
                    rows.append(new_row)

        # 3. Escribir archivo corregido
        ruta_tmp = ruta_csv + ".tmp"
        with open(ruta_tmp, "w", encoding="utf-8", newline="") as f_out:
            for m in lineas_meta:
                f_out.write(m)
            writer = csv.writer(f_out, quoting=csv.QUOTE_ALL)
            writer.writerow(header)
            writer.writerows(rows)

        os.replace(ruta_tmp, ruta_csv)

        t_total = time.perf_counter() - t0
        print(f"✅ Archivo corregido exitosamente: {ruta_csv}")
        print(f"   - Total registros : {len(rows)}")
        print(f"   - En rango (intactos) : {kept_count}")
        print(f"   - Fuera de rango (corregidos): {modified_count}")
        print(f"⏱️ Tiempo total: {t_total:.2f} s")
        return True

    except Exception as e:
        print(f"❌ Error durante el procesamiento: {e}")
        return False

# ─────────────────────────────────────────────
# EJECUCIÓN
# ─────────────────────────────────────────────
def main():
    print("\n" + "═" * 60)
    print(f"  HERRAMIENTA DE CORRECCIÓN DE HORAS DE REPORTE ({HORA_MIN[:5]} - {HORA_MAX[:5]})")
    print("═" * 60)
    
    if len(sys.argv) > 1:
        ruta = sys.argv[1]
    else:
        ruta = input("\n👉 Ingrese o pegue la ruta del archivo CSV: ").strip()
    
    if not ruta:
        print("❌ Ruta vacía. Saliendo.")
        sys.exit(1)
        
    corregir_archivo(ruta)

if __name__ == "__main__":
    main()
