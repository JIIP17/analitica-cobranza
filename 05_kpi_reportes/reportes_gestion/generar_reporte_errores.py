import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import random

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# ─────────────────────────────────────────────
# CONFIGURACIÓN Y CONSTANTES
# ─────────────────────────────────────────────
from db_config import get_data_root
RUTA_SALIDA_DEFECTO = os.path.join(get_data_root(), r"Reportes_Automatizados\Errores")

# Tipos de reporte: se elige en el menú, después de la ruta del CSV
TIPOS_REPORTE = {
    "1": {
        "nombre": "Número No Válido",
        "Resultado_Interaccion": "Número No Válido",
        "Observacion": "Revisar numero",
    },
    "2": {
        "nombre": "IVR contestado",
        "Resultado_Interaccion": "No Contesta",
        "Observacion": "IVR contestado. Cliente no marcó opción 1, sin derivación a asesor.",
    },
}

# ─────────────────────────────────────────────
# FUNCIONES AUXILIARES
# ─────────────────────────────────────────────
def separador(titulo=""):
    print("\n" + "─" * 60)
    if titulo: print(f"  {titulo}")
    print("─" * 60)

def pedir_ruta_archivo(etiqueta: str) -> str:
    while True:
        raw = input(f"  {etiqueta}: ").strip().strip('"').strip("'")
        if os.path.isfile(raw) and raw.lower().endswith('.csv'):
            return raw
        print("  ❌ Archivo inválido o no encontrado. Asegúrate de ingresar la ruta de un archivo CSV.")

def pedir_fecha(etiqueta: str) -> datetime:
    while True:
        raw = input(f"  {etiqueta} (DD/MM/YYYY): ").strip()
        try:
            return datetime.strptime(raw, "%d/%m/%Y")
        except ValueError:
            print("  ❌ Formato inválido. Usa el formato DD/MM/YYYY.")

def pedir_tipo_reporte() -> dict:
    print("\n  TIPO DE REPORTE")
    for clave, t in TIPOS_REPORTE.items():
        print(f"  {clave}. {t['nombre']}")
    while True:
        raw = input(f"  Elige una opción ({'/'.join(TIPOS_REPORTE)}): ").strip()
        if raw in TIPOS_REPORTE:
            print()
            return TIPOS_REPORTE[raw]
        print(f"  ❌ Opción inválida. Elige {' o '.join(TIPOS_REPORTE)}.")

def generar_fechas_y_horas(n_registros: int, fecha_inicio: datetime, fecha_fin: datetime) -> tuple:
    """
    Genera fechas excluyendo domingos y horas acordes al día:
    Lunes a Viernes: 08:00:00 a 17:59:59
    Sábados: 08:00:00 a 10:59:59
    Domingos: No hay gestiones
    """
    # 1. Obtener días válidos (lunes a sábado)
    dias_validos = []
    fecha_actual = fecha_inicio
    while fecha_actual <= fecha_fin:
        if fecha_actual.weekday() != 6:  # 6 es domingo
            dias_validos.append(fecha_actual)
        fecha_actual += timedelta(days=1)
        
    if not dias_validos:
        raise ValueError("El rango de fechas no contiene días laborables (lunes a sábado).")

    rango_dias = len(dias_validos)
    
    # 2. Distribuir registros
    base_por_dia = n_registros // rango_dias
    resto = n_registros % rango_dias
    
    cantidades = [base_por_dia] * rango_dias
    indices_resto = random.sample(range(rango_dias), resto)
    for i in indices_resto:
        cantidades[i] += 1
        
    fechas_asignadas = []
    horas_asignadas = []
    
    for i, fecha in enumerate(dias_validos):
        cant = cantidades[i]
        str_fecha = fecha.strftime("%y/%m/%d")
        fechas_asignadas.extend([str_fecha] * cant)
        
        # Generar horas para ese día
        is_saturday = (fecha.weekday() == 5)
        for _ in range(cant):
            if is_saturday:
                # Sábado: 8 a 11 (hasta 10:59:59)
                h = random.randint(8, 10)
            else:
                # Lunes a Viernes: 8 a 18 (hasta 17:59:59)
                h = random.randint(8, 17)
                
            m = random.randint(0, 59)
            s = random.randint(0, 59)
            horas_asignadas.append(f"{h:02d}:{m:02d}:{s:02d}")
            
    # Mezclar manteniendo la correlación fecha-hora
    combinado = list(zip(fechas_asignadas, horas_asignadas))
    random.shuffle(combinado)
    
    fechas_finales = [c[0] for c in combinado]
    horas_finales = [c[1] for c in combinado]
    
    return fechas_finales, horas_finales

# ─────────────────────────────────────────────
# PROCESAMIENTO PRINCIPAL
# ─────────────────────────────────────────────
def generar_reporte(ruta_csv: str, fecha_ini: datetime, fecha_fin: datetime, tipo: dict):
    import time
    t0 = time.perf_counter()
    
    separador("LEYENDO ARCHIVO ORIGINAL")
    try:
        # Forzar lectura de strings para no perder ceros en DNI u otros campos
        df_base = pd.read_csv(ruta_csv, dtype=str)
        print(f"  ✅ Archivo cargado correctamente con {len(df_base)} registros.")
    except Exception as e:
        print(f"  ❌ Error al leer el archivo CSV: {e}")
        return

    # Validar que existan las columnas necesarias
    columnas_necesarias = ['doc_cartera', 'nrooperacion', 'numero']
    columnas_faltantes = [col for col in columnas_necesarias if col not in df_base.columns]
    
    if columnas_faltantes:
        print(f"  ❌ Faltan las siguientes columnas en el archivo: {', '.join(columnas_faltantes)}")
        return

    separador("GENERANDO NUEVO REPORTE")
    n_registros = len(df_base)
    
    try:
        fechas_asignadas, horas_asignadas = generar_fechas_y_horas(n_registros, fecha_ini, fecha_fin)
    except ValueError as e:
        print(f"  ❌ Error: {e}")
        return

    # Función para determinar el Tipo de Documento
    def _tipo_doc(doc):
        d = str(doc).strip()
        if len(d) == 11: return 'RUC'
        if len(d) == 8:  return 'DNI'
        if len(d) == 9:  return 'CE'
        return 'PA'

    # Construir el dataframe final
    df_salida = pd.DataFrame()
    df_salida['Tipo_Documento'] = df_base['doc_cartera'].apply(_tipo_doc)
    df_salida['Documento_Cliente'] = df_base['doc_cartera']
    df_salida['Codigo_Credito'] = df_base['nrooperacion'].astype(str).str.replace('_', '-')
    df_salida['Fecha_Gestion'] = fechas_asignadas
    
    # Pendiente: Si se desea asignar las horas generadas en el futuro, descomentar:
    # df_salida['Hora_Inicio'] = horas_asignadas
    # df_salida['Hora_Fin'] = horas_asignadas
    df_salida['Hora_Inicio'] = ['00:00:00'] * n_registros
    df_salida['Hora_Fin'] = ['00:00:00'] * n_registros
    
    df_salida['Canal'] = ['Llamada Saliente'] * n_registros
    df_salida['Resultado_Interaccion'] = [tipo['Resultado_Interaccion']] * n_registros
    df_salida['Parentesco'] = ['No contacto'] * n_registros
    df_salida['Numero'] = df_base['numero']
    df_salida['Correo'] = [''] * n_registros
    df_salida['Observacion'] = [tipo['Observacion']] * n_registros

    # --- Resumen por día ---
    separador("RESUMEN DE REGISTROS POR DÍA")
    resumen = df_salida['Fecha_Gestion'].value_counts().sort_index()
    for fecha_str, cantidad in resumen.items():
        print(f"  📅 {fecha_str}: {cantidad:,} registros")
    # -----------------------

    # Preparar el nombre del archivo de salida
    str_ini = fecha_ini.strftime("%d%m%Y")
    str_fin = fecha_fin.strftime("%d%m%Y")
    # Usa el mes de la fecha de inicio para el nombre, traducido al español
    meses = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
    mes_nombre = meses[fecha_ini.month - 1]
    anio = fecha_ini.strftime("%Y")
    
    nombre_base = f"Cartera_C_Gestiones_{str_ini}_al_{str_fin}_{mes_nombre}_{anio}"
    os.makedirs(RUTA_SALIDA_DEFECTO, exist_ok=True)

    try:
        LIMITE_CARTERA_C = 10_000
        if n_registros > LIMITE_CARTERA_C:
            n_partes = (n_registros + LIMITE_CARTERA_C - 1) // LIMITE_CARTERA_C
            separador(f"⚠️ {n_registros:,} gestiones → se dividirán en {n_partes} archivos (límite: {LIMITE_CARTERA_C:,} por carga)")
            
            for i in range(n_partes):
                chunk = df_salida.iloc[i * LIMITE_CARTERA_C : (i + 1) * LIMITE_CARTERA_C]
                nombre_archivo = f"{nombre_base}_parte{i+1}de{n_partes}.xlsx"
                ruta_guardado = os.path.join(RUTA_SALIDA_DEFECTO, nombre_archivo)
                chunk.to_excel(ruta_guardado, index=False)
                print(f"  ✅ Parte {i+1}/{n_partes} → {len(chunk):,} filas → {ruta_guardado}")
            
            t_total = time.perf_counter() - t0
            print(f"\n  🎉 ¡Listo! {n_partes} archivos generados en:\n     {RUTA_SALIDA_DEFECTO}")
            print(f"  ⏱️ Tiempo total: {t_total:.2f} s")
        else:
            nombre_archivo = f"{nombre_base}.xlsx"
            ruta_guardado = os.path.join(RUTA_SALIDA_DEFECTO, nombre_archivo)
            df_salida.to_excel(ruta_guardado, index=False)
            t_total = time.perf_counter() - t0
            print(f"  ✅ Reporte generado y guardado en:\n     {ruta_guardado}")
            print(f"  ⏱️ Tiempo total: {t_total:.2f} s")
    except Exception as e:
        print(f"  ❌ Error al guardar el archivo Excel: {e}")

# ─────────────────────────────────────────────
# EJECUCIÓN
# ─────────────────────────────────────────────
def main():
    print("\n" + "═" * 60)
    print("  GENERADOR DE REPORTES DE NÚMEROS INVÁLIDOS (STANDALONE)")
    print("═" * 60)
    
    ruta_csv = pedir_ruta_archivo("Ingrese la ruta del archivo CSV a analizar")
    tipo = pedir_tipo_reporte()
    fecha_ini = pedir_fecha("Ingrese fecha de inicio")
    fecha_fin = pedir_fecha("Ingrese fecha final")
    
    if fecha_fin < fecha_ini:
        print("  ❌ La fecha final no puede ser menor a la fecha de inicio.")
        sys.exit(1)
        
    generar_reporte(ruta_csv, fecha_ini, fecha_fin, tipo)

if __name__ == "__main__":
    main()
