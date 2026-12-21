import pandas as pd
from db_config import get_engine
from datetime import datetime, timedelta
import time
import sys
import os

start = time.perf_counter()

# ─────────────────────────────────────────────
# RECEPCIÓN DE ARGUMENTOS DESDE EL MAESTRO
# ─────────────────────────────────────────────
try:
    ruta_destino = sys.argv[1]
    carteras_str = sys.argv[2] # Recibe "57,50"
    CARTERAS = tuple(map(int, carteras_str.split(',')))
except IndexError:
    print("❌ Error: Faltan argumentos. Ejecuta este script desde Cartera_A_master_strategy.py.")
    sys.exit(1)

filtro_carteras = f"({', '.join(map(str, CARTERAS))})"

# ─────────────────────────────────────────────
# 1. CALCULADOR DE FECHAS CORREGIDO
# ─────────────────────────────────────────────
def fecha_laboral_anterior():
    hoy = datetime.today()
    print(f"Fecha de ejecución (hoy): {hoy.strftime('%Y-%m-%d')}")
    
    # Lógica de retroceso laboral
    if hoy.weekday() == 0:  
        # Si hoy es LUNES (0), retrocedemos 3 días para llegar al VIERNES
        fecha_busqueda = hoy - timedelta(days=3)
    else:
        # Para cualquier otro día (Martes a Domingo), retrocedemos 1 día (AYER)
        fecha_busqueda = hoy - timedelta(days=1)
        
    print(f"Buscando alarmas desde: {fecha_busqueda.strftime('%Y-%m-%d')}")
    return fecha_busqueda.strftime('%Y-%m-%d')

fechaAnterior = fecha_laboral_anterior()

# ─────────────────────────────────────────────
# 2. EXTRACCIÓN DE DATOS
# ─────────────────────────────────────────────
def CARTERA_E_alarmas():
    engine = get_engine()
    
    # ¡Mejora!: Calculamos el último día del mes actual para que no tengas que escribirlo a mano en el SQL
    hoy = datetime.today()
    # Avanza al primer día del próximo mes y le resta 1 día para obtener el último de este mes
    siguiente_mes = hoy.replace(day=28) + timedelta(days=4)
    ultimo_dia_mes = (siguiente_mes - timedelta(days=siguiente_mes.day)).strftime('%Y-%m-%d')

    query = f'''
    SELECT 
        cartera.nombre,
        alarma.idAlarma,
        alarma.estado_alarma,
        alarma.motivo_alarma,
        deudor.Documento,
        deudor.Razon_Social,
        alarma.Fecha_Alarma,
        alarma.hora_alarma,
        CONCAT(persona.primer_nombre, ' ', persona.apellido_paterno) AS Asesor
    FROM alarma
    INNER JOIN deudor ON deudor.idDeudor = alarma.Deudor_id
    INNER JOIN persona ON persona.idPersona = alarma.Gestor_id
    INNER JOIN campana ON campana.idCampana = alarma.Campana_id
    INNER JOIN cartera ON cartera.idCartera = campana.cartera_id
    WHERE alarma.estado_alarma IN (1)
      AND cartera.idCartera IN {filtro_carteras}
      AND alarma.Fecha_Alarma >= '{fechaAnterior}'
      AND alarma.Fecha_Alarma <= '{ultimo_dia_mes}'  -- <--- Ahora es automático
      AND alarma.eliminado = 0
      AND persona.activo = 1
    ORDER BY alarma.Fecha_Alarma DESC;
    '''
    df = pd.read_sql(query, engine) 
    return df

# Ejecutamos la función
df = CARTERA_E_alarmas()

# ─────────────────────────────────────────────
# 3. GUARDADO DEL ARCHIVO
# ─────────────────────────────────────────────
# ruta_destino ya se validó al inicio del script (líneas 13-19).
nombre_salida = "Alarmas.csv"
ruta_completa = os.path.join(ruta_destino, nombre_salida)

df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")

print(f"✅ Archivo exportado exitosamente como: {nombre_salida} en {ruta_completa}")

end = time.perf_counter()
print(f"⏱️ Tiempo de ejecución: {round(end - start, 2)} segundos")