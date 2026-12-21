#!/usr/bin/env python3
"""
=============================================================================
SCRIPT: consolidar_datos.py
PROYECTO: Sistema Inteligente de Gestión de Cobranza CARTERA_B Perú
=============================================================================

PROPÓSITO:
-----------
Consolidar registros duplicados de cuentas por cobrar que aparecen en 
múltiples monedas (SOLES + DÓLARES) para la misma CUENTA y Fecha_Proceso.

REGLA CRÍTICA:
--------------
Aunque los registros están marcados como "DOLARES", los montos de DeudaVencida
y Saldo Capital Actual MN YA ESTÁN EN SOLES. Por lo tanto, debemos SUMAR 
directamente sin hacer conversión de tipo de cambio.

CONSOLIDACIÓN:
--------------
Por cada combinación CUENTA + Fecha_Proceso:
- DeudaVencida: SUMA de todos los registros
- Saldo Capital Actual MN: SUMA de todos los registros  
- Dias_Mora: VALOR único (debe ser igual en ambos registros)
- Otros campos: Tomar del primer registro

INPUT:  Cuentas_por_cobrar_CARTERA_B.csv (con duplicados)
OUTPUT: cuentas_consolidadas.csv (sin duplicados, 1 registro por CUENTA+Fecha)

AUTOR: Sistema de Analytics CARTERA_B Perú
FECHA: Febrero 2026
=============================================================================
"""

import pandas as pd
import numpy as np
import logging
from datetime import datetime
import sys

# ============================================================================
# CONFIGURACIÓN DE LOGGING
# ============================================================================

import os

LOG_DIR = os.path.join(os.getcwd(), "logs")
os.makedirs(LOG_DIR, exist_ok=True)

LOG_FILE = os.path.join(LOG_DIR, "consolidar_datos.log")

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

def validar_archivo_entrada(df, nombre_archivo):
    """Valida que el archivo de entrada tenga las columnas requeridas."""
    logger.info(f"Validando estructura de {nombre_archivo}...")
    
    columnas_requeridas = [
        'CUENTA', 'Fecha_Proceso', 'Moneda', 'DeudaVencida', 
        'Saldo Capital Actual MN', 'Dias_Mora', 'Grupo_Producto'
    ]
    
    columnas_faltantes = [col for col in columnas_requeridas if col not in df.columns]
    
    if columnas_faltantes:
        logger.error(f"Columnas faltantes: {columnas_faltantes}")
        raise ValueError(f"El archivo no tiene las columnas requeridas: {columnas_faltantes}")
    
    logger.info("✓ Validación de estructura exitosa")
    return True

def limpiar_fecha_erronea(df):
    """Corrige fechas erróneas que aparecen en 2028 (deben ser 2026)."""
    logger.info("Limpiando fechas erróneas...")
    
    df['Fecha_Proceso'] = pd.to_datetime(df['Fecha_Proceso'], format='%d/%m/%Y', errors='coerce')
    
    # Identificar fechas en 2028 (error de captura)
    fechas_2028 = df['Fecha_Proceso'].dt.year == 2028
    num_errores = fechas_2028.sum()
    
    if num_errores > 0:
        logger.warning(f"⚠️  Encontradas {num_errores:,} fechas erróneas en 2028. Corrigiendo a 2026...")
        df.loc[fechas_2028, 'Fecha_Proceso'] = df.loc[fechas_2028, 'Fecha_Proceso'].apply(
            lambda x: x.replace(year=2026) if pd.notna(x) else x
        )
        logger.info("✓ Fechas corregidas")
    
    return df

def analizar_duplicados(df):
    """Analiza y reporta estadísticas de duplicados."""
    logger.info("Analizando duplicados...")
    
    # Contar registros por CUENTA + Fecha_Proceso
    conteo = df.groupby(['CUENTA', 'Fecha_Proceso']).size()
    
    total_combinaciones = len(conteo)
    duplicados = conteo[conteo > 1]
    num_duplicados = len(duplicados)
    
    logger.info(f"Total combinaciones CUENTA+Fecha: {total_combinaciones:,}")
    logger.info(f"Combinaciones duplicadas: {num_duplicados:,} ({num_duplicados/total_combinaciones*100:.2f}%)")
    
    if num_duplicados > 0:
        logger.info(f"Máximo registros por combinación: {conteo.max()}")
        
        # Analizar distribución de monedas en duplicados
        duplicados_idx = duplicados.index
        df_duplicados = df.set_index(['CUENTA', 'Fecha_Proceso']).loc[duplicados_idx].reset_index()
        
        logger.info("\nDistribución de monedas en duplicados:")
        logger.info(df_duplicados['Moneda'].value_counts())
    
    return duplicados

def consolidar_cuentas(df):
    """
    Consolida registros duplicados por CUENTA + Fecha_Proceso.
    
    REGLA: DeudaVencida y Saldo Capital YA están en SOLES.
    Solo sumar directamente, no hacer conversión.
    """
    logger.info("Iniciando consolidación de cuentas...")
    
    registros_inicial = len(df)
    
    # Columnas numéricas a sumar
    columnas_suma = ['DeudaVencida', 'Saldo Capital Actual MN']
    
    # Columnas a mantener (tomar primer valor)
    columnas_mantener = [col for col in df.columns 
                         if col not in columnas_suma + ['Moneda']]
    
    # Función de agregación
    agg_dict = {}
    
    # Para columnas numéricas: sumar
    for col in columnas_suma:
        agg_dict[col] = 'sum'
    
    # Para otras columnas: tomar primer valor
    for col in columnas_mantener:
        if col not in ['CUENTA', 'Fecha_Proceso']:
            agg_dict[col] = 'first'
    
    # Consolidar
    df_consolidado = df.groupby(['CUENTA', 'Fecha_Proceso'], as_index=False).agg(agg_dict)
    
    registros_final = len(df_consolidado)
    registros_eliminados = registros_inicial - registros_final
    
    logger.info(f"✓ Consolidación completada:")
    logger.info(f"  - Registros iniciales: {registros_inicial:,}")
    logger.info(f"  - Registros consolidados: {registros_final:,}")
    logger.info(f"  - Registros eliminados (duplicados): {registros_eliminados:,}")
    
    return df_consolidado

def validar_consolidacion(df_original, df_consolidado):
    """Valida que la consolidación se haya realizado correctamente."""
    logger.info("Validando consolidación...")
    
    # Validación 1: No debe haber duplicados en el consolidado
    duplicados_consolidado = df_consolidado.groupby(['CUENTA', 'Fecha_Proceso']).size()
    max_duplicados = duplicados_consolidado.max()
    
    if max_duplicados > 1:
        logger.error(f"❌ ERROR: Aún existen duplicados (máx: {max_duplicados})")
        return False
    
    logger.info("✓ Validación 1: No hay duplicados")
    
    # Validación 2: Suma total de DeudaVencida debe ser igual
    suma_original = df_original['DeudaVencida'].sum()
    suma_consolidada = df_consolidado['DeudaVencida'].sum()
    diferencia = abs(suma_original - suma_consolidada)
    
    if diferencia > 0.01:  # Tolerancia de 1 centavo
        logger.error(f"❌ ERROR: Las sumas de DeudaVencida no coinciden")
        logger.error(f"  Original: S/ {suma_original:,.2f}")
        logger.error(f"  Consolidado: S/ {suma_consolidada:,.2f}")
        logger.error(f"  Diferencia: S/ {diferencia:,.2f}")
        return False
    
    logger.info("✓ Validación 2: Sumas de DeudaVencida coinciden")
    logger.info(f"  Total: S/ {suma_consolidada:,.2f}")
    
    # Validación 3: Suma total de Saldo Capital debe ser igual
    suma_original_cap = df_original['Saldo Capital Actual MN'].sum()
    suma_consolidada_cap = df_consolidado['Saldo Capital Actual MN'].sum()
    diferencia_cap = abs(suma_original_cap - suma_consolidada_cap)
    
    if diferencia_cap > 0.01:
        logger.error(f"❌ ERROR: Las sumas de Saldo Capital no coinciden")
        logger.error(f"  Original: S/ {suma_original_cap:,.2f}")
        logger.error(f"  Consolidado: S/ {suma_consolidada_cap:,.2f}")
        logger.error(f"  Diferencia: S/ {diferencia_cap:,.2f}")
        return False
    
    logger.info("✓ Validación 3: Sumas de Saldo Capital coinciden")
    logger.info(f"  Total: S/ {suma_consolidada_cap:,.2f}")
    
    # Validación 4: Número de cuentas únicas debe ser <= original
    cuentas_originales = df_original['CUENTA'].nunique()
    cuentas_consolidadas = df_consolidado['CUENTA'].nunique()
    
    if cuentas_consolidadas > cuentas_originales:
        logger.error(f"❌ ERROR: Más cuentas en consolidado que en original")
        return False
    
    logger.info("✓ Validación 4: Número de cuentas es consistente")
    logger.info(f"  Cuentas únicas: {cuentas_consolidadas:,}")
    
    logger.info("\n✅ TODAS LAS VALIDACIONES PASARON EXITOSAMENTE")
    return True

def generar_estadisticas(df):
    """Genera estadísticas descriptivas del dataset consolidado."""
    logger.info("\n" + "="*70)
    logger.info("ESTADÍSTICAS DEL DATASET CONSOLIDADO")
    logger.info("="*70)
    
    # Estadísticas generales
    logger.info(f"\n📊 RESUMEN GENERAL:")
    logger.info(f"  - Total registros: {len(df):,}")
    logger.info(f"  - Cuentas únicas: {df['CUENTA'].nunique():,}")
    logger.info(f"  - Rango de fechas: {df['Fecha_Proceso'].min()} a {df['Fecha_Proceso'].max()}")
    
    # Estadísticas financieras
    logger.info(f"\n💰 ESTADÍSTICAS FINANCIERAS:")
    logger.info(f"  - DeudaVencida Total: S/ {df['DeudaVencida'].sum():,.2f}")
    logger.info(f"  - DeudaVencida Promedio: S/ {df['DeudaVencida'].mean():,.2f}")
    logger.info(f"  - DeudaVencida Mediana: S/ {df['DeudaVencida'].median():,.2f}")
    logger.info(f"  - Saldo Capital Total: S/ {df['Saldo Capital Actual MN'].sum():,.2f}")
    
    # Distribución por producto
    logger.info(f"\n📦 DISTRIBUCIÓN POR PRODUCTO:")
    dist_producto = df.groupby('Grupo_Producto').agg({
        'CUENTA': 'count',
        'DeudaVencida': 'sum',
        'Saldo Capital Actual MN': 'sum'
    }).sort_values('CUENTA', ascending=False)
    
    dist_producto.columns = ['Registros', 'DeudaVencida_Total', 'Capital_Total']
    dist_producto['% Registros'] = (dist_producto['Registros'] / len(df) * 100).round(2)
    
    for producto, row in dist_producto.iterrows():
        logger.info(f"  {producto}:")
        logger.info(f"    - Registros: {row['Registros']:,} ({row['% Registros']:.1f}%)")
        logger.info(f"    - Deuda: S/ {row['DeudaVencida_Total']:,.2f}")
    
    # Distribución por días de mora
    logger.info(f"\n⏰ DISTRIBUCIÓN POR DÍAS DE MORA:")
    dist_mora = df['Dias_Mora'].value_counts().sort_index()
    for dia, count in dist_mora.items():
        pct = count / len(df) * 100
        logger.info(f"  Día {dia:2d}: {count:6,} cuentas ({pct:5.2f}%)")

# ============================================================================
# FUNCIÓN PRINCIPAL
# ============================================================================

def main():
    """Función principal de consolidación."""
    try:
        logger.info("="*70)
        logger.info("INICIO DE CONSOLIDACIÓN DE DATOS")
        logger.info("="*70)
        logger.info(f"Fecha de ejecución: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        
        # 1. Leer archivo de entrada
        logger.info("1. Leyendo archivo de entrada...")
        ruta_entrada = 'Cuentas_por_cobrar_CARTERA_B.csv'
        df = pd.read_csv(ruta_entrada)
        logger.info(f"✓ Archivo leído exitosamente: {len(df):,} registros\n")
        
        # 2. Validar estructura
        validar_archivo_entrada(df, 'Cuentas_por_cobrar_CARTERA_B.csv')
        
        # 3. Limpiar fechas erróneas
        df = limpiar_fecha_erronea(df)
        
        # 4. Analizar duplicados
        logger.info("\n2. Análisis de duplicados:")
        duplicados = analizar_duplicados(df)
        
        # 5. Consolidar
        logger.info("\n3. Consolidación:")
        df_consolidado = consolidar_cuentas(df)
        
        # 6. Validar consolidación
        logger.info("\n4. Validación de consolidación:")
        validacion_ok = validar_consolidacion(df, df_consolidado)
        
        if not validacion_ok:
            logger.error("\n❌ LA CONSOLIDACIÓN FALLÓ LAS VALIDACIONES")
            sys.exit(1)
        
        # 7. Generar estadísticas
        generar_estadisticas(df_consolidado)
        
        # 8. Guardar resultado
        logger.info("\n5. Guardando archivo consolidado...")
        ruta_salida = 'cuentas_consolidadas.csv'
        df_consolidado.to_csv(ruta_salida, index=False)
        logger.info(f"✓ Archivo guardado: {ruta_salida}")
        
        # Resumen final
        logger.info("\n" + "="*70)
        logger.info("✅ CONSOLIDACIÓN COMPLETADA EXITOSAMENTE")
        logger.info("="*70)
        logger.info(f"Registros de entrada: {len(df):,}")
        logger.info(f"Registros consolidados: {len(df_consolidado):,}")
        logger.info(f"Duplicados eliminados: {len(df) - len(df_consolidado):,}")
        logger.info(f"Archivo generado: {ruta_salida}")
        logger.info("="*70)
        
        return df_consolidado
        
    except Exception as e:
        logger.error(f"\n❌ ERROR CRÍTICO: {str(e)}", exc_info=True)
        sys.exit(1)

# ============================================================================
# EJECUCIÓN
# ============================================================================

if __name__ == "__main__":
    main()
