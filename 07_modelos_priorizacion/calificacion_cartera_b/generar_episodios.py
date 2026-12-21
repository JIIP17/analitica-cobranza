#!/usr/bin/env python3
"""
=============================================================================
SCRIPT: generar_episodios.py
PROYECTO: Sistema Inteligente de Gestión de Cobranza CARTERA_B Perú
=============================================================================

PROPÓSITO:
-----------
Generar episodios de cobranza a partir de datos consolidados, aplicando:
- Regla de 10 días para identificar episodios
- Asignación de pagos con ventana de 10 días post-cierre
- Clasificación: CONTENIDO / NO CONTENIDO / PENDIENTE
- Cálculo de métricas financieras completas
- Análisis de pagos parciales

DEFINICIÓN DE EPISODIO:
-----------------------
Un episodio es el período desde que una cuenta aparece en gestión (primer 
Fecha_Proceso) hasta que desaparece (último Fecha_Proceso).

REGLA DE 7 DÍAS (CORREGIDA):
-----------------------------
- Si cuenta reaparece DENTRO de 7 días → MISMO EPISODIO
- Si cuenta reaparece DESPUÉS de 7 días → NUEVO EPISODIO

VENTANA DE PAGOS (CORREGIDA):
------------------------------
Desde Fecha_Inicio_Episodio hasta (Fecha_Fin_Episodio + 3 días)

CLASIFICACIÓN (CORREGIDA):
--------------------------
- CONTENIDO: 
  * Pagó >= DeudaVencida inicial, O
  * Pagos > 0 Y Dia_Mora_Final <= 12 (retiro temprano con pago), O
  * Tarjeta de Crédito con Dia_Mora_Final <= 12
- NO CONTENIDO: 
  * Llegó día 15 sin contención, O
  * Fue retirado sin cumplir criterios de contención
- PENDIENTE: 
  * Episodio terminó EXACTAMENTE en última fecha dataset (30/01/2026)
  * Y NO cumple criterios de CONTENIDO

INPUT:  
- cuentas_consolidadas.csv
- Pagos_CARTERA_B.csv

OUTPUT: 
- episodios_completos.csv

AUTOR: Sistema de Analytics CARTERA_B Perú
FECHA: Febrero 2026
=============================================================================
"""

import pandas as pd
import numpy as np
import logging
from datetime import datetime, timedelta
import sys

# ============================================================================
# CONFIGURACIÓN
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

MARGEN_EPISODIOS = 8   # días para considerar mismo episodio (corregido)
MARGEN_PAGOS = 7       # días post-cierre para considerar pagos (corregido)
DIA_MORA_LIMITE = 15   # día límite para contención
UMBRAL_RETIRO_TEMPRANO = 12  # retiro con mora ≤12 + pago parcial => Contenida (NUEVO)

# ============================================================================
# FUNCIONES: IDENTIFICACIÓN DE EPISODIOS
# ============================================================================

def identificar_episodios(df):
    """
    Identifica episodios por cuenta aplicando regla de 10 días.
    
    Un episodio termina cuando:
    - La cuenta desaparece por más de 10 días
    - O es la última aparición en el dataset
    """
    logger.info("Identificando episodios...")
    
    # Ordenar por cuenta y fecha
    df = df.sort_values(['CUENTA', 'Fecha_Proceso']).reset_index(drop=True)
    
    episodios = []
    
    for cuenta, grupo in df.groupby('CUENTA'):
        grupo = grupo.sort_values('Fecha_Proceso').reset_index(drop=True)
        
        episodio_actual = {
            'cuenta': cuenta,
            'inicio_idx': 0,
            'fin_idx': 0
        }
        
        for i in range(1, len(grupo)):
            fecha_anterior = grupo.loc[i-1, 'Fecha_Proceso']
            fecha_actual = grupo.loc[i, 'Fecha_Proceso']
            
            diferencia_dias = (fecha_actual - fecha_anterior).days
            
            if diferencia_dias > MARGEN_EPISODIOS:
                # Terminar episodio actual
                episodio_actual['fin_idx'] = i - 1
                episodios.append(episodio_actual.copy())
                
                # Iniciar nuevo episodio
                episodio_actual = {
                    'cuenta': cuenta,
                    'inicio_idx': i,
                    'fin_idx': i
                }
            else:
                # Continuar episodio actual
                episodio_actual['fin_idx'] = i
        
        # Agregar último episodio
        episodios.append(episodio_actual)
    
    logger.info(f"✓ Identificados {len(episodios):,} episodios")
    
    return episodios, df

def construir_dataframe_episodios(episodios, df):
    """Construye DataFrame de episodios con todas las métricas."""
    logger.info("Construyendo DataFrame de episodios...")
    
    registros_episodios = []
    
    for idx, ep in enumerate(episodios, 1):
        cuenta = ep['cuenta']
        grupo = df[df['CUENTA'] == cuenta].sort_values('Fecha_Proceso').reset_index(drop=True)
        
        inicio = grupo.loc[ep['inicio_idx']]
        fin = grupo.loc[ep['fin_idx']]
        
        episodio = {
            'Episodio_ID': f"EP{idx:06d}",
            'CUENTA': int(cuenta),
            'Grupo_Producto': inicio['Grupo_Producto'],
            
            # Fechas y días de mora
            'Fecha_Inicio': inicio['Fecha_Proceso'],
            'Fecha_Fin': fin['Fecha_Proceso'],
            'Dia_Mora_Inicial': int(inicio['Dias_Mora']),
            'Dia_Mora_Final': int(fin['Dias_Mora']),
            'Dias_en_Gestion': (fin['Fecha_Proceso'] - inicio['Fecha_Proceso']).days,
            
            # Saldos iniciales
            'Saldo_Vencido_Asignado': inicio['DeudaVencida'],
            'Saldo_Capital_Asignado': inicio['Saldo Capital Actual MN'],
            
            # Placeholders para métricas (se calculan después)
            'Total_Pagos': 0.0,
            'Saldo_Cobrado': 0.0,
            'Saldo_Recuperado': 0.0,
            'Saldo_Capital_Liberado': 0.0,
            'Porcentaje_Cobertura': 0.0,
            'Monto_Faltante': 0.0,
            'Rango_Pago_Parcial': 'Sin Pago',
            'Resultado': 'PENDIENTE',
            'Num_Pagos': 0
        }
        
        registros_episodios.append(episodio)
    
    df_episodios = pd.DataFrame(registros_episodios)
    
    logger.info(f"✓ DataFrame construido: {len(df_episodios):,} episodios")
    
    return df_episodios

# ============================================================================
# FUNCIONES: ASIGNACIÓN DE PAGOS
# ============================================================================

def asignar_pagos_a_episodios(df_episodios, df_pagos):
    """
    Asigna pagos a episodios usando ventana de 10 días post-cierre.
    """
    logger.info("Asignando pagos a episodios...")
    
    # Preparar pagos
    df_pagos = df_pagos.copy()
    df_pagos['Fecha_Pago'] = pd.to_datetime(df_pagos['Fecha_Pago'], format='%d/%m/%Y')
    
    # Consolidar pagos por cuenta (puede haber múltiples pagos)
    pagos_por_cuenta = df_pagos.groupby('CUENTA').agg({
        'Pago_SOLARIZADO': list,
        'Fecha_Pago': list,
        'Tipo Pagos': list
    }).reset_index()
    
    pagos_dict = {
        row['CUENTA']: {
            'montos': row['Pago_SOLARIZADO'],
            'fechas': row['Fecha_Pago'],
            'tipos': row['Tipo Pagos']
        }
        for _, row in pagos_por_cuenta.iterrows()
    }
    
    # Asignar pagos a cada episodio
    total_asignados = 0
    
    for idx, ep in df_episodios.iterrows():
        cuenta = ep['CUENTA']
        
        if cuenta not in pagos_dict:
            continue
        
        pagos_cuenta = pagos_dict[cuenta]
        fecha_inicio = ep['Fecha_Inicio']
        fecha_fin = ep['Fecha_Fin']
        fecha_limite = fecha_fin + timedelta(days=MARGEN_PAGOS)
        
        pagos_episodio = []
        
        for monto, fecha, tipo in zip(pagos_cuenta['montos'], 
                                      pagos_cuenta['fechas'], 
                                      pagos_cuenta['tipos']):
            if fecha_inicio <= fecha <= fecha_limite:
                pagos_episodio.append(monto)
        
        if pagos_episodio:
            total_pagos = sum(pagos_episodio)
            df_episodios.at[idx, 'Total_Pagos'] = total_pagos
            df_episodios.at[idx, 'Num_Pagos'] = len(pagos_episodio)
            total_asignados += 1
    
    logger.info(f"✓ Pagos asignados a {total_asignados:,} episodios")
    
    return df_episodios

# ============================================================================
# FUNCIONES: CLASIFICACIÓN Y MÉTRICAS
# ============================================================================

def calcular_metricas_financieras(df_episodios):
    """Calcula métricas financieras para cada episodio."""
    logger.info("Calculando métricas financieras...")
    
    for idx, ep in df_episodios.iterrows():
        saldo_vencido = ep['Saldo_Vencido_Asignado']
        saldo_capital = ep['Saldo_Capital_Asignado']
        total_pagos = ep['Total_Pagos']
        
        # Saldo Cobrado (mínimo entre pago y deuda vencida)
        saldo_cobrado = min(total_pagos, saldo_vencido)
        
        # Saldo Recuperado (total pagado)
        saldo_recuperado = total_pagos
        
        # Porcentaje de cobertura
        if saldo_vencido > 0:
            porcentaje_cobertura = (total_pagos / saldo_vencido) * 100
        else:
            porcentaje_cobertura = 0
        
        # Monto faltante
        monto_faltante = max(0, saldo_vencido - total_pagos)
        
        # Rango de pago parcial
        if porcentaje_cobertura == 0:
            rango = 'Sin Pago'
        elif porcentaje_cobertura < 25:
            rango = '0-25% (Marginal)'
        elif porcentaje_cobertura < 50:
            rango = '25-50% (Bajo)'
        elif porcentaje_cobertura < 75:
            rango = '50-75% (Medio)'
        elif porcentaje_cobertura < 100:
            rango = '75-100% (Alto)'
        else:
            rango = '100%+ (Excedente)'
        
        # Actualizar DataFrame
        df_episodios.at[idx, 'Saldo_Cobrado'] = saldo_cobrado
        df_episodios.at[idx, 'Saldo_Recuperado'] = saldo_recuperado
        df_episodios.at[idx, 'Porcentaje_Cobertura'] = porcentaje_cobertura
        df_episodios.at[idx, 'Monto_Faltante'] = monto_faltante
        df_episodios.at[idx, 'Rango_Pago_Parcial'] = rango
    
    logger.info("✓ Métricas financieras calculadas")
    
    return df_episodios

def clasificar_episodios(df_episodios, ultima_fecha_dataset):
    """
    Clasifica episodios como CONTENIDO / NO CONTENIDO / PENDIENTE.
    
    REGLAS CORRECTAS (según archivo de referencia):
    
    CONTENIDO:
    1. Pagó >= DeudaVencida inicial (pago completo), O
    2. Pagos > 0 Y Dia_Mora_Final <= 12 (retiro temprano con pago), O
    3. Tarjeta de Crédito con Dia_Mora_Final <= 12 (con o sin pago)
    
    PENDIENTE:
    - Episodio terminó EXACTAMENTE en la última fecha del dataset (30/01/2026)
    - Y NO cumple criterios de CONTENIDO
    
    NO CONTENIDO:
    - Todo lo demás (llegó a día 15, o fue retirado sin cumplir criterios de contención)
    """
    logger.info("Clasificando episodios con lógica CORRECTA...")
    
    contenidos = 0
    no_contenidos = 0
    pendientes = 0
    
    for idx, ep in df_episodios.iterrows():
        producto = ep['Grupo_Producto']
        dia_mora_final = ep['Dia_Mora_Final']
        total_pagos = ep['Total_Pagos']
        saldo_vencido = ep['Saldo_Vencido_Asignado']
        saldo_capital = ep['Saldo_Capital_Asignado']
        fecha_fin = ep['Fecha_Fin']
        
        es_tarjeta = 'TARJETA' in producto.upper()
        
        # Regla de CONTENIDO
        contenido = False
        
        # Criterio 1: Pago completo
        if total_pagos >= saldo_vencido:
            contenido = True
        
        # Criterio 2: Retiro temprano con pago (mora ≤ 12 y pagos > 0)
        elif total_pagos > 0 and dia_mora_final <= UMBRAL_RETIRO_TEMPRANO:
            contenido = True
        
        # Criterio 3: Tarjeta de crédito retirada antes o en día 12
        elif es_tarjeta and dia_mora_final <= UMBRAL_RETIRO_TEMPRANO:
            contenido = True
        
        # Clasificación final
        if contenido:
            resultado = 'CONTENIDO'
            saldo_capital_liberado = saldo_capital
            contenidos += 1
        elif fecha_fin == ultima_fecha_dataset:
            # Episodio abierto (terminó en última fecha del dataset)
            resultado = 'PENDIENTE'
            saldo_capital_liberado = 0
            pendientes += 1
        else:
            # No contenido (migró a día 15 o fue retirado sin contención)
            resultado = 'NO CONTENIDO'
            saldo_capital_liberado = 0
            no_contenidos += 1
        
        df_episodios.at[idx, 'Resultado'] = resultado
        df_episodios.at[idx, 'Saldo_Capital_Liberado'] = saldo_capital_liberado
    
    logger.info(f"✓ Clasificación completada:")
    logger.info(f"  - CONTENIDOS: {contenidos:,}")
    logger.info(f"  - NO CONTENIDOS: {no_contenidos:,}")
    logger.info(f"  - PENDIENTES: {pendientes:,}")
    
    return df_episodios

# ============================================================================
# FUNCIONES: ESTADÍSTICAS Y VALIDACIÓN
# ============================================================================

def generar_estadisticas_episodios(df_episodios):
    """Genera estadísticas descriptivas de episodios."""
    logger.info("\n" + "="*70)
    logger.info("ESTADÍSTICAS DE EPISODIOS")
    logger.info("="*70)
    
    logger.info(f"\n📊 RESUMEN GENERAL:")
    logger.info(f"  Total episodios: {len(df_episodios):,}")
    logger.info(f"  Cuentas únicas: {df_episodios['CUENTA'].nunique():,}")
    
    # Por producto
    logger.info(f"\n📦 DISTRIBUCIÓN POR PRODUCTO:")
    for producto in df_episodios['Grupo_Producto'].unique():
        df_prod = df_episodios[df_episodios['Grupo_Producto'] == producto]
        logger.info(f"\n  {producto}:")
        logger.info(f"    - Episodios: {len(df_prod):,}")
        
        # Por resultado
        for resultado in ['CONTENIDO', 'NO CONTENIDO', 'PENDIENTE']:
            count = len(df_prod[df_prod['Resultado'] == resultado])
            pct = count / len(df_prod) * 100 if len(df_prod) > 0 else 0
            logger.info(f"      {resultado}: {count:,} ({pct:.1f}%)")
    
    # Métricas financieras
    logger.info(f"\n💰 MÉTRICAS FINANCIERAS TOTALES:")
    logger.info(f"  - Saldo Vencido Asignado: S/ {df_episodios['Saldo_Vencido_Asignado'].sum():,.2f}")
    logger.info(f"  - Saldo Capital Asignado: S/ {df_episodios['Saldo_Capital_Asignado'].sum():,.2f}")
    logger.info(f"  - Total Pagos: S/ {df_episodios['Total_Pagos'].sum():,.2f}")
    logger.info(f"  - Saldo Cobrado: S/ {df_episodios['Saldo_Cobrado'].sum():,.2f}")
    logger.info(f"  - Capital Liberado: S/ {df_episodios['Saldo_Capital_Liberado'].sum():,.2f}")
    
    # Análisis de pagos parciales
    logger.info(f"\n📊 ANÁLISIS DE PAGOS PARCIALES:")
    df_no_contenidos = df_episodios[df_episodios['Resultado'] == 'NO CONTENIDO']
    df_con_pago = df_no_contenidos[df_no_contenidos['Total_Pagos'] > 0]
    
    logger.info(f"  Total NO CONTENIDOS: {len(df_no_contenidos):,}")
    
    if len(df_no_contenidos) > 0:
        logger.info(f"  NO CONTENIDOS con pago: {len(df_con_pago):,} ({len(df_con_pago)/len(df_no_contenidos)*100:.1f}%)")
        
        if len(df_con_pago) > 0:
            logger.info(f"\n  Distribución por rango:")
            for rango in ['0-25% (Marginal)', '25-50% (Bajo)', '50-75% (Medio)', '75-100% (Alto)']:
                count = len(df_con_pago[df_con_pago['Rango_Pago_Parcial'] == rango])
                pct = count / len(df_con_pago) * 100 if len(df_con_pago) > 0 else 0
                logger.info(f"    {rango}: {count:,} ({pct:.1f}%)")
    else:
        logger.info(f"  ℹ️  No hay episodios NO CONTENIDOS aún (todos pendientes o contenidos)")
    
    # Días promedio en gestión
    logger.info(f"\n⏰ DÍAS EN GESTIÓN (CONTENIDOS):")
    df_contenidos = df_episodios[df_episodios['Resultado'] == 'CONTENIDO']
    if len(df_contenidos) > 0:
        for producto in df_episodios['Grupo_Producto'].unique():
            df_prod = df_contenidos[df_contenidos['Grupo_Producto'] == producto]
            if len(df_prod) > 0:
                promedio = df_prod['Dias_en_Gestion'].mean()
                mediana = df_prod['Dias_en_Gestion'].median()
                logger.info(f"  {producto}: Promedio {promedio:.1f} días, Mediana {mediana:.0f} días")

def validar_episodios(df_episodios):
    """Valida consistencia de episodios generados."""
    logger.info("\nValidando episodios...")
    
    errores = []
    advertencias = []
    
    # Validación 1: Dia_Mora_Final >= Dia_Mora_Inicial
    invalidos = df_episodios[df_episodios['Dia_Mora_Final'] < df_episodios['Dia_Mora_Inicial']]
    if len(invalidos) > 0:
        advertencias.append(f"⚠️  {len(invalidos)} episodios con Dia_Mora_Final < Dia_Mora_Inicial (pagos parciales que reducen mora)")
        logger.warning(f"⚠️  Advertencia: {len(invalidos)} episodios con días de mora inconsistentes (probablemente pagos parciales)")
    else:
        logger.info("✓ Validación 1: Días de mora son consistentes")
    
    # Validación 2: Fecha_Fin >= Fecha_Inicio
    invalidos = df_episodios[df_episodios['Fecha_Fin'] < df_episodios['Fecha_Inicio']]
    if len(invalidos) > 0:
        errores.append(f"❌ {len(invalidos)} episodios con Fecha_Fin < Fecha_Inicio")
    else:
        logger.info("✓ Validación 2: Fechas son consistentes")
    
    # Validación 3: Saldo_Cobrado <= Saldo_Vencido_Asignado
    invalidos = df_episodios[df_episodios['Saldo_Cobrado'] > df_episodios['Saldo_Vencido_Asignado'] + 0.01]
    if len(invalidos) > 0:
        errores.append(f"❌ {len(invalidos)} episodios con Saldo_Cobrado > Saldo_Vencido")
    else:
        logger.info("✓ Validación 3: Saldos cobrados son consistentes")
    
    # Validación 4: Capital liberado solo en contenidos
    invalidos = df_episodios[
        (df_episodios['Resultado'] != 'CONTENIDO') & 
        (df_episodios['Saldo_Capital_Liberado'] > 0)
    ]
    if len(invalidos) > 0:
        errores.append(f"❌ {len(invalidos)} episodios NO CONTENIDOS con capital liberado")
    else:
        logger.info("✓ Validación 4: Capital liberado solo en contenidos")
    
    if advertencias:
        logger.info("\n⚠️  ADVERTENCIAS:")
        for adv in advertencias:
            logger.info(f"  {adv}")
    
    if errores:
        logger.error("\n❌ VALIDACIÓN FALLÓ:")
        for error in errores:
            logger.error(f"  {error}")
        return False
    else:
        logger.info("\n✅ TODAS LAS VALIDACIONES CRÍTICAS PASARON")
        return True

# ============================================================================
# FUNCIÓN PRINCIPAL
# ============================================================================

def main():
    """Función principal."""
    try:
        logger.info("="*70)
        logger.info("GENERACIÓN DE EPISODIOS DE COBRANZA")
        logger.info("="*70)
        logger.info(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        
        # 1. Leer datos consolidados
        logger.info("1. Leyendo datos consolidados...")
        df_cuentas = pd.read_csv('cuentas_consolidadas.csv')
        df_cuentas['Fecha_Proceso'] = pd.to_datetime(df_cuentas['Fecha_Proceso'])
        logger.info(f"✓ Cuentas: {len(df_cuentas):,} registros\n")
        
        # 2. Leer pagos
        logger.info("2. Leyendo pagos...")
        df_pagos = pd.read_csv('Pagos_CARTERA_B.csv')
        logger.info(f"✓ Pagos: {len(df_pagos):,} registros\n")
        
        # 3. Identificar episodios
        logger.info("3. Identificando episodios:")
        episodios, df_cuentas_ordenado = identificar_episodios(df_cuentas)
        
        # 4. Construir DataFrame de episodios
        logger.info("\n4. Construyendo DataFrame:")
        df_episodios = construir_dataframe_episodios(episodios, df_cuentas_ordenado)
        
        # 5. Asignar pagos
        logger.info("\n5. Asignando pagos:")
        df_episodios = asignar_pagos_a_episodios(df_episodios, df_pagos)
        
        # 6. Calcular métricas financieras
        logger.info("\n6. Calculando métricas financieras:")
        df_episodios = calcular_metricas_financieras(df_episodios)
        
        # 7. Clasificar episodios
        logger.info("\n7. Clasificando episodios:")
        # Determinar última fecha del dataset
        ultima_fecha_dataset = df_cuentas['Fecha_Proceso'].max()
        logger.info(f"   Última fecha del dataset: {ultima_fecha_dataset}")
        df_episodios = clasificar_episodios(df_episodios, ultima_fecha_dataset)
        
        # 8. Generar estadísticas
        generar_estadisticas_episodios(df_episodios)
        
        # 9. Validar
        logger.info("\n8. Validando episodios:")
        if not validar_episodios(df_episodios):
            logger.error("❌ Validación falló")
            sys.exit(1)
        
        # 10. Guardar
        logger.info("\n9. Guardando resultados...")
        ruta_salida = 'episodios_completos.csv'
        df_episodios.to_csv(ruta_salida, index=False)
        logger.info(f"✓ Archivo guardado: {ruta_salida}")
        
        # Resumen final
        logger.info("\n" + "="*70)
        logger.info("✅ GENERACIÓN DE EPISODIOS COMPLETADA")
        logger.info("="*70)
        logger.info(f"Total episodios: {len(df_episodios):,}")
        logger.info(f"Archivo: {ruta_salida}")
        logger.info("="*70)
        
        return df_episodios
        
    except Exception as e:
        logger.error(f"\n❌ ERROR: {str(e)}", exc_info=True)
        sys.exit(1)

if __name__ == "__main__":
    main()
