import subprocess
import sys
import time
import os

def run_script(script_path):
    nombre_script = os.path.basename(script_path)
    print(f"\n{'='*60}")
    print(f"🚀 INICIANDO: {nombre_script}")
    print(f"Ruta: {script_path}")
    print(f"{'='*60}\n")
    
    start_time = time.time()
    
    # Se usa sys.executable para garantizar que usamos el mismo entorno Python (C:\Program Files\Python312\python.exe)
    result = subprocess.run([sys.executable, script_path])
    
    elapsed = time.time() - start_time
    
    if result.returncode != 0:
        print(f"\n❌ ERROR: El script '{nombre_script}' falló (código de salida: {result.returncode}).")
        print("Deteniendo la ejecución de la secuencia para evitar problemas en cascada.")
        sys.exit(result.returncode)
    else:
        print(f"\n✅ ÉXITO: '{nombre_script}' finalizado en {elapsed:.2f} segundos.")

def main():
    # TAREA-067: si la corrida nocturna de prioridades está en curso, no se corre a la vez (escriben la misma base)
    try:
        from correr_prioridades_noche import candado_ocupado
        ocupado, detalle = candado_ocupado()
    except Exception:
        ocupado, detalle = False, ""
    if ocupado:
        print(f"⏸️ La corrida nocturna de prioridades está en curso ({detalle}). Espera a que termine y vuelve a correr.")
        sys.exit(2)

    scripts_a_ejecutar = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "master_strategy.py"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "00_motor_priorizacion.py"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "03_scoring_telefonos.py")
    ]
    
    # Validar que los archivos existan antes de empezar
    for script in scripts_a_ejecutar:
        if not os.path.exists(script):
            print(f"❌ ERROR PREVIO: No se encuentra el archivo: {script}")
            sys.exit(1)
            
    print("Iniciando Pipeline de Ejecución Secuencial...")
    total_start = time.time()
    
    for script in scripts_a_ejecutar:
        run_script(script)
        
    total_elapsed = time.time() - total_start
    print(f"\n🎉 PIPELINE COMPLETADO EXITOSAMENTE.")
    print(f"Tiempo total de ejecución: {total_elapsed:.2f} segundos.")

if __name__ == "__main__":
    main()
