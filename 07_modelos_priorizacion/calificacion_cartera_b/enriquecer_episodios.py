"""
════════════════════════════════════════════════════════════════════════════════
ENRIQUECIMIENTO DE EPISODIOS CON MÉTRICAS DE GESTIÓN
════════════════════════════════════════════════════════════════════════════════

REGLA CRÍTICA: 
- Fecha_Inicio y Fecha_Fin NO se modifican (se mantienen como están en el CSV)
- Para filtrar gestiones: Fecha_Inicio <= Fecha_Interaccion <= (Fecha_Fin + 5 días)
- Esto da margen de 5 días para capturar gestiones post-cierre del episodio

NUEVA MÉTRICA CD_R (Contactado Real):
- Contacto = TITULAR
- Y Respuesta ≠ 'CORTÓ LLAMADA'
- Diferencia con "Contactado": filtra llamadas cortadas (contacto sin conversación real)

════════════════════════════════════════════════════════════════════════════════
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import warnings
import os
import shutil

warnings.filterwarnings('ignore')

# ══════════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN
# ══════════════════════════════════════════════════════════════════════════════

RUTA_EPISODIOS = "episodios_completos.csv"
RUTA_GESTIONES = "Gestiones.csv"

# Margen de días adicionales después de Fecha_Fin para capturar gestiones
DIAS_MARGEN = 5

# Canales de contacto
CANALES = [
    'MANUAL',
    'PREDICTIVO', 
    'WHATSAPP',
    'IVR',
    'SMS',
    'CORREO',
    'CHAT_BOT'
]

# Canales que implican gestión por agente humano
CANALES_AGENTE = ['MANUAL', 'WHATSAPP']


# ══════════════════════════════════════════════════════════════════════════════
# FUNCIÓN AUXILIAR: DETECTAR ENCODING
# ══════════════════════════════════════════════════════════════════════════════

def detectar_encoding(ruta_archivo):
    """Intenta detectar el encoding correcto del archivo"""
    encodings = ['utf-8', 'latin-1', 'iso-8859-1', 'cp1252', 'utf-8-sig']
    
    for encoding in encodings:
        try:
            with open(ruta_archivo, 'r', encoding=encoding) as f:
                f.read(1000)
            return encoding
        except (UnicodeDecodeError, UnicodeError):
            continue
    
    return 'latin-1'


# ══════════════════════════════════════════════════════════════════════════════
# FUNCIÓN AUXILIAR: PARSEAR FECHAS FLEXIBLEMENTE
# ══════════════════════════════════════════════════════════════════════════════

def parsear_fecha_flexible(fecha_str):
    """
    Parsea fechas en múltiples formatos sin modificar el valor original
    
    Formatos soportados:
    - DD/MM/YYYY (12/12/2025)
    - D/M/YYYY (1/8/2026)
    - YYYY-MM-DD (2025-12-12)
    - DD-MM-YYYY (12-12-2025)
    """
    if pd.isna(fecha_str) or fecha_str == '':
        return pd.NaT
    
    fecha_str = str(fecha_str).strip()
    
    # Lista de formatos a probar
    formatos = [
        '%d/%m/%Y',    # 12/12/2025
        '%d/%m/%y',    # 12/12/25
        '%Y-%m-%d',    # 2025-12-12
        '%d-%m-%Y',    # 12-12-2025
        '%m/%d/%Y',    # 12/12/2025 (formato US)
        '%d/%m/%Y %H:%M:%S',  # Con hora
        '%Y-%m-%d %H:%M:%S'   # ISO con hora
    ]
    
    for formato in formatos:
        try:
            return pd.to_datetime(fecha_str, format=formato)
        except:
            continue
    
    # Si ningún formato funciona, intentar parseo automático de pandas
    try:
        return pd.to_datetime(fecha_str, dayfirst=True)
    except:
        return pd.NaT


# ══════════════════════════════════════════════════════════════════════════════
# FUNCIÓN PRINCIPAL
# ══════════════════════════════════════════════════════════════════════════════

def actualizar_episodios_con_gestiones():
    """
    Actualiza episodios_completos.csv agregando columnas de gestión
    
    IMPORTANTE: 
    - NO modifica Fecha_Inicio ni Fecha_Fin
    - Filtra gestiones: Fecha_Inicio <= Fecha_Interaccion <= (Fecha_Fin + 5 días)
    """
    
    print("\n" + "="*80)
    print("🔄 ACTUALIZANDO EPISODIOS CON MÉTRICAS DE GESTIÓN")
    print("="*80)
    print(f"\n⚙️  CONFIGURACIÓN:")
    print(f"   - Margen de días post-cierre: {DIAS_MARGEN} días")
    print(f"   - Fechas originales: NO se modifican")
    print(f"\n📋 NUEVAS MÉTRICAS:")
    print(f"   - Contactado: Contacto=TITULAR (cualquier respuesta)")
    print(f"   - CD_R: Contacto=TITULAR + Respuesta≠'CORTÓ LLAMADA'")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 1: CREAR BACKUP
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n💾 Paso 1: Creando backup del archivo original...")
    
    if os.path.exists(RUTA_EPISODIOS):
        backup_path = RUTA_EPISODIOS.replace('.csv', '_backup.csv')
        try:
            shutil.copy2(RUTA_EPISODIOS, backup_path)
            print(f"   ✅ Backup creado: {backup_path}")
        except Exception as e:
            print(f"   ⚠️  No se pudo crear backup: {e}")
    else:
        print(f"   ❌ Error: No se encontró {RUTA_EPISODIOS}")
        return
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 2: DETECTAR ENCODING Y CARGAR DATOS
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n📂 Paso 2: Detectando encoding y cargando archivos...")
    
    encoding_episodios = detectar_encoding(RUTA_EPISODIOS)
    print(f"   └─ Encoding episodios: {encoding_episodios}")
    
    encoding_gestiones = detectar_encoding(RUTA_GESTIONES)
    print(f"   └─ Encoding gestiones: {encoding_gestiones}")
    
    try:
        # ⚠️ CRÍTICO: Cargar SIN parsear fechas automáticamente
        df_episodios = pd.read_csv(RUTA_EPISODIOS, encoding=encoding_episodios)
        print(f"   ✅ Episodios cargados: {len(df_episodios):,} registros")
        
        df_gestiones = pd.read_csv(RUTA_GESTIONES, encoding=encoding_gestiones)
        print(f"   ✅ Gestiones cargadas: {len(df_gestiones):,} registros")
        
    except Exception as e:
        print(f"   ❌ Error al cargar archivos: {e}")
        return
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 3: VALIDAR COLUMNAS
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n🔍 Paso 3: Validando estructura de datos...")
    
    cols_episodios_req = ['CUENTA', 'Fecha_Inicio', 'Fecha_Fin']
    cols_faltantes_ep = [col for col in cols_episodios_req if col not in df_episodios.columns]
    
    if cols_faltantes_ep:
        print(f"   ❌ Error: Faltan columnas en episodios: {cols_faltantes_ep}")
        print(f"   📋 Columnas disponibles: {df_episodios.columns.tolist()}")
        return
    
    cols_gestiones_req = ['Cuenta_BT', 'Fecha_Interaccion', 'Contacto', 'Respuesta', 'MEDIO_CONTACTO']
    cols_faltantes_gest = [col for col in cols_gestiones_req if col not in df_gestiones.columns]
    
    if cols_faltantes_gest:
        print(f"   ❌ Error: Faltan columnas en gestiones: {cols_faltantes_gest}")
        print(f"   📋 Columnas disponibles: {df_gestiones.columns.tolist()}")
        return
    
    print(f"   ✅ Validación exitosa")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 4: VERIFICAR COLUMNAS EXISTENTES
    # ══════════════════════════════════════════════════════════════════════════
    
    nuevas_columnas = ['Contactado', 'CD_R', 'Intentos', 'PDP', 'DIAS_GESTION'] + CANALES
    columnas_existentes = [col for col in nuevas_columnas if col in df_episodios.columns]
    
    if columnas_existentes:
        print(f"\n⚠️  Advertencia: Columnas existentes se sobrescribirán:")
        for col in columnas_existentes:
            print(f"      - {col}")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 5: PREPARAR DATOS (SIN MODIFICAR FECHAS ORIGINALES)
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n🔧 Paso 5: Preparando datos...")
    
    # Guardar columnas originales de fechas para no perderlas
    df_episodios['_Fecha_Inicio_Original'] = df_episodios['Fecha_Inicio']
    df_episodios['_Fecha_Fin_Original'] = df_episodios['Fecha_Fin']
    
    # Crear columnas TEMPORALES parseadas para filtrado
    print("   └─ Parseando fechas para procesamiento...")
    df_episodios['_Fecha_Inicio_Parsed'] = df_episodios['Fecha_Inicio'].apply(parsear_fecha_flexible)
    df_episodios['_Fecha_Fin_Parsed'] = df_episodios['Fecha_Fin'].apply(parsear_fecha_flexible)
    
    # Crear columna con fecha fin + margen
    df_episodios['_Fecha_Fin_Margen'] = df_episodios['_Fecha_Fin_Parsed'] + pd.Timedelta(days=DIAS_MARGEN)
    
    # Parsear fecha de gestiones
    df_gestiones['_Fecha_Interaccion_Parsed'] = df_gestiones['Fecha_Interaccion'].apply(parsear_fecha_flexible)
    
    # Estandarizar cuentas
    df_episodios['CUENTA'] = df_episodios['CUENTA'].astype(str).str.strip().str.upper()
    df_gestiones['Cuenta_BT'] = df_gestiones['Cuenta_BT'].astype(str).str.strip().str.upper()
    
    # Validar fechas parseadas
    indices_validos = df_episodios[
        df_episodios['_Fecha_Inicio_Parsed'].notna() & 
        df_episodios['_Fecha_Fin_Parsed'].notna()
    ].index
    
    filas_invalidas = len(df_episodios) - len(indices_validos)
    if filas_invalidas > 0:
        print(f"   ⚠️  {filas_invalidas} episodios con fechas inválidas")
    
    # Limpiar gestiones con fechas inválidas
    df_gestiones = df_gestiones[df_gestiones['_Fecha_Interaccion_Parsed'].notna()]
    
    # Estandarizar valores
    df_gestiones['Contacto'] = df_gestiones['Contacto'].astype(str).str.strip().str.upper()
    df_gestiones['Respuesta'] = df_gestiones['Respuesta'].astype(str).str.strip().str.upper()
    df_gestiones['MEDIO_CONTACTO'] = df_gestiones['MEDIO_CONTACTO'].astype(str).str.strip().str.upper()
    df_gestiones['MEDIO_CONTACTO'] = df_gestiones['MEDIO_CONTACTO'].str.replace(' ', '_').str.replace('-', '_')
    
    print(f"   ✅ Datos preparados:")
    print(f"      - Episodios con fechas válidas: {len(indices_validos):,}")
    print(f"      - Gestiones válidas: {len(df_gestiones):,}")
    
    # Mostrar ejemplo de rango de fechas
    if len(indices_validos) > 0:
        ejemplo = df_episodios.iloc[indices_validos[0]]
        print(f"\n   📅 Ejemplo de rango (Episodio {ejemplo.get('Episodio_ID', 'N/A')}):")
        print(f"      - Fecha_Inicio: {ejemplo['_Fecha_Inicio_Original']}")
        print(f"      - Fecha_Fin: {ejemplo['_Fecha_Fin_Original']}")
        print(f"      - Fecha_Fin + {DIAS_MARGEN} días: {ejemplo['_Fecha_Fin_Margen'].strftime('%d/%m/%Y') if pd.notna(ejemplo['_Fecha_Fin_Margen']) else 'N/A'}")
        print(f"      - Rango de búsqueda: {ejemplo['_Fecha_Inicio_Original']} hasta {ejemplo['_Fecha_Fin_Margen'].strftime('%d/%m/%Y') if pd.notna(ejemplo['_Fecha_Fin_Margen']) else 'N/A'}")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 6: INICIALIZAR COLUMNAS
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n📊 Paso 6: Inicializando columnas de métricas...")
    
    for col in nuevas_columnas:
        if col in df_episodios.columns:
            df_episodios = df_episodios.drop(columns=[col])
    
    df_episodios['Contactado'] = 'NO'
    df_episodios['CD_R'] = 'NO'  # ← NUEVA COLUMNA
    df_episodios['Intentos'] = 0
    df_episodios['PDP'] = 'NO'
    df_episodios['DIAS_GESTION'] = 0
    
    for canal in CANALES:
        df_episodios[canal] = 0
    
    print(f"   ✅ {len(nuevas_columnas)} columnas nuevas agregadas (incluye CD_R)")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 7: PROCESAR CADA EPISODIO
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n🔄 Paso 7: Procesando episodios...")
    print(f"   Regla: Fecha_Inicio <= Fecha_Interaccion <= (Fecha_Fin + {DIAS_MARGEN} días)")
    print(f"\n   📋 Criterios de contacto:")
    print(f"      • Contactado: Contacto='TITULAR' (incluye llamadas cortadas)")
    print(f"      • CD_R:       Contacto='TITULAR' + Respuesta≠'CORTÓ LLAMADA'")
    
    total_episodios = len(df_episodios)
    episodios_procesados = 0
    episodios_con_gestion = 0
    episodios_contactado = 0
    episodios_cd_r = 0
    
    TAMAÑO_LOTE = 1000
    
    for inicio in range(0, total_episodios, TAMAÑO_LOTE):
        fin = min(inicio + TAMAÑO_LOTE, total_episodios)
        
        for idx in range(inicio, fin):
            if idx not in indices_validos:
                episodios_procesados += 1
                continue
            
            episodio = df_episodios.iloc[idx]
            
            cuenta = episodio['CUENTA']
            fecha_inicio = episodio['_Fecha_Inicio_Parsed']
            fecha_fin_margen = episodio['_Fecha_Fin_Margen']
            
            # ⚠️ FILTRO CRÍTICO: Fecha_Inicio <= Fecha_Interaccion <= (Fecha_Fin + MARGEN)
            gestiones_episodio = df_gestiones[
                (df_gestiones['Cuenta_BT'] == cuenta) &
                (df_gestiones['_Fecha_Interaccion_Parsed'] >= fecha_inicio) &
                (df_gestiones['_Fecha_Interaccion_Parsed'] <= fecha_fin_margen)
            ].copy()
            
            if len(gestiones_episodio) > 0:
                episodios_con_gestion += 1
                
                # ══════════════════════════════════════════════════════════════
                # MÉTRICA 1: CONTACTADO (criterio original)
                # ══════════════════════════════════════════════════════════════
                
                contacto_titular = gestiones_episodio['Contacto'].str.contains('TITULAR', na=False).any()
                df_episodios.at[idx, 'Contactado'] = 'SÍ' if contacto_titular else 'NO'
                
                if contacto_titular:
                    episodios_contactado += 1
                
                # ══════════════════════════════════════════════════════════════
                # MÉTRICA 1B: CD_R (Contactado Real - NUEVA)
                # ══════════════════════════════════════════════════════════════
                # Criterio: Contacto=TITULAR + Respuesta≠'CORTÓ LLAMADA'
                
                # Filtrar gestiones con titular
                gestiones_titular = gestiones_episodio[
                    gestiones_episodio['Contacto'].str.contains('TITULAR', na=False)
                ]
                
                # De las gestiones con titular, verificar si alguna NO es cortó llamada
                if len(gestiones_titular) > 0:
                    contacto_real = ~gestiones_titular['Respuesta'].str.contains('CORTÓ LLAMADA', na=False).all()
                    # Es decir: al menos UNA gestión con titular donde respuesta ≠ 'CORTÓ LLAMADA'
                    
                    df_episodios.at[idx, 'CD_R'] = 'SÍ' if contacto_real else 'NO'
                    
                    if contacto_real:
                        episodios_cd_r += 1
                else:
                    df_episodios.at[idx, 'CD_R'] = 'NO'
                
                # ══════════════════════════════════════════════════════════════
                # MÉTRICA 2: INTENTOS
                # ══════════════════════════════════════════════════════════════
                
                df_episodios.at[idx, 'Intentos'] = len(gestiones_episodio)
                
                # ══════════════════════════════════════════════════════════════
                # MÉTRICA 3: PDP
                # ══════════════════════════════════════════════════════════════
                
                pdp_total = gestiones_episodio['Respuesta'].str.contains('PDP TOTAL', na=False).any()
                df_episodios.at[idx, 'PDP'] = 'SÍ' if pdp_total else 'NO'
                
                # ══════════════════════════════════════════════════════════════
                # MÉTRICA 4: GESTIONES POR CANAL
                # ══════════════════════════════════════════════════════════════
                
                conteo_canales = gestiones_episodio['MEDIO_CONTACTO'].value_counts()
                
                for canal in CANALES:
                    if canal in conteo_canales.index:
                        df_episodios.at[idx, canal] = int(conteo_canales[canal])
                
                # ══════════════════════════════════════════════════════════════
                # MÉTRICA 5: DIAS_GESTION
                # ══════════════════════════════════════════════════════════════
                
                gestiones_agente = gestiones_episodio[
                    gestiones_episodio['MEDIO_CONTACTO'].isin(CANALES_AGENTE)
                ]
                
                if len(gestiones_agente) > 0:
                    dias_unicos = gestiones_agente['_Fecha_Interaccion_Parsed'].dt.date.nunique()
                    df_episodios.at[idx, 'DIAS_GESTION'] = dias_unicos
            
            episodios_procesados += 1
        
        progreso = (fin / total_episodios) * 100
        print(f"   └─ Procesados: {fin:,}/{total_episodios:,} ({progreso:.1f}%)", end='\r')
    
    print(f"\n   ✅ Procesamiento completado:")
    print(f"      - Episodios procesados: {episodios_procesados:,}")
    print(f"      - Episodios con gestión: {episodios_con_gestion:,} ({episodios_con_gestion/episodios_procesados*100:.1f}%)")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 8: ESTADÍSTICAS
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n📈 Paso 8: Estadísticas de gestión:")
    
    # Comparación Contactado vs CD_R
    print(f"\n   📞 COMPARACIÓN CONTACTABILIDAD:")
    print(f"      ┌────────────────────────────────────────────────────┐")
    print(f"      │ Contactado (incluye cortó llamada):                │")
    print(f"      │   {episodios_contactado:>6,} episodios ({episodios_contactado/len(df_episodios)*100:>5.1f}%)                   │")
    print(f"      ├────────────────────────────────────────────────────┤")
    print(f"      │ CD_R (excluye cortó llamada):                      │")
    print(f"      │   {episodios_cd_r:>6,} episodios ({episodios_cd_r/len(df_episodios)*100:>5.1f}%)                   │")
    print(f"      ├────────────────────────────────────────────────────┤")
    print(f"      │ Diferencia (llamadas cortadas):                    │")
    print(f"      │   {episodios_contactado - episodios_cd_r:>6,} episodios ({(episodios_contactado - episodios_cd_r)/len(df_episodios)*100:>5.1f}%)                   │")
    print(f"      └────────────────────────────────────────────────────┘")
    
    con_pdp = (df_episodios['PDP'] == 'SÍ').sum()
    print(f"\n   💼 PROMESAS DE PAGO:")
    print(f"      - Episodios con PDP: {con_pdp:,} ({con_pdp/len(df_episodios)*100:.1f}%)")
    
    print(f"\n   📊 INTENTOS:")
    print(f"      - Total: {df_episodios['Intentos'].sum():,}")
    print(f"      - Promedio: {df_episodios['Intentos'].mean():.1f}")
    
    print(f"\n   📡 GESTIONES POR CANAL:")
    for canal in CANALES:
        total = df_episodios[canal].sum()
        if total > 0:
            eps_con_canal = (df_episodios[canal] > 0).sum()
            print(f"      - {canal:15s}: {total:>6,} gestiones en {eps_con_canal:>5,} episodios")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 8B: ESTADÍSTICAS CRUZADAS CONTACTADO vs CD_R
    # ══════════════════════════════════════════════════════════════════════════
    
    print(f"\n   🔍 ANÁLISIS CRUZADO CONTACTADO vs CD_R:")
    
    # Matriz de contingencia
    contactado_si = (df_episodios['Contactado'] == 'SÍ')
    cd_r_si = (df_episodios['CD_R'] == 'SÍ')
    
    ambos_si = (contactado_si & cd_r_si).sum()
    solo_contactado = (contactado_si & ~cd_r_si).sum()
    ninguno = (~contactado_si & ~cd_r_si).sum()
    
    print(f"      - Ambos SÍ (contacto efectivo): {ambos_si:,} ({ambos_si/len(df_episodios)*100:.1f}%)")
    print(f"      - Solo Contactado=SÍ (cortó llamada): {solo_contactado:,} ({solo_contactado/len(df_episodios)*100:.1f}%)")
    print(f"      - Ninguno (no contactado): {ninguno:,} ({ninguno/len(df_episodios)*100:.1f}%)")
    
    if solo_contactado > 0:
        print(f"\n      ⚠️  {solo_contactado:,} episodios tienen llamadas cortadas")
        print(f"         (Contactado=SÍ pero CD_R=NO)")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 9: RESTAURAR FECHAS ORIGINALES Y LIMPIAR COLUMNAS TEMPORALES
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n🔄 Paso 9: Restaurando fechas originales...")
    
    # ⚠️ CRÍTICO: Restaurar fechas originales
    df_episodios['Fecha_Inicio'] = df_episodios['_Fecha_Inicio_Original']
    df_episodios['Fecha_Fin'] = df_episodios['_Fecha_Fin_Original']
    
    # Eliminar columnas temporales
    columnas_temporales = ['_Fecha_Inicio_Original', '_Fecha_Fin_Original', 
                          '_Fecha_Inicio_Parsed', '_Fecha_Fin_Parsed', '_Fecha_Fin_Margen']
    df_episodios = df_episodios.drop(columns=columnas_temporales)
    
    print(f"   ✅ Fechas originales restauradas")
    print(f"   ✅ Columnas temporales eliminadas")
    
    # ══════════════════════════════════════════════════════════════════════════
    # PASO 10: GUARDAR ARCHIVO
    # ══════════════════════════════════════════════════════════════════════════
    
    print(f"\n💾 Paso 10: Guardando archivo actualizado...")
    
    try:
        df_episodios.to_csv(RUTA_EPISODIOS, index=False, encoding='utf-8-sig')
        
        print(f"   ✅ Archivo actualizado: {RUTA_EPISODIOS}")
        print(f"      - Registros: {len(df_episodios):,}")
        print(f"      - Columnas totales: {len(df_episodios.columns)}")
        print(f"      - Columnas agregadas: {len(nuevas_columnas)}")
        
    except Exception as e:
        print(f"   ❌ Error al guardar: {e}")
        return
    
    # ══════════════════════════════════════════════════════════════════════════
    # REPORTE FINAL
    # ══════════════════════════════════════════════════════════════════════════
    
    print("\n" + "="*80)
    print("✅ PROCESO COMPLETADO EXITOSAMENTE")
    print("="*80)
    
    print(f"\n📋 RESUMEN:")
    print(f"   - Archivo: {RUTA_EPISODIOS}")
    print(f"   - Backup: episodios_completos_backup.csv")
    print(f"   - Margen aplicado: +{DIAS_MARGEN} días después de Fecha_Fin")
    print(f"   - Fechas originales: ✅ PRESERVADAS (no modificadas)")
    
    print(f"\n📊 MÉTRICAS:")
    print(f"   - Total episodios: {len(df_episodios):,}")
    print(f"   - Con gestión: {episodios_con_gestion:,}")
    print(f"   - Contactado: {episodios_contactado:,} ({episodios_contactado/len(df_episodios)*100:.1f}%)")
    print(f"   - CD_R (real): {episodios_cd_r:,} ({episodios_cd_r/len(df_episodios)*100:.1f}%)")
    print(f"   - Llamadas cortadas: {episodios_contactado - episodios_cd_r:,}")
    
    print(f"\n✅ COLUMNAS AGREGADAS:")
    for col in nuevas_columnas:
        if col == 'CD_R':
            print(f"   • {col} ⭐ NUEVA (contacto efectivo sin cortó llamada)")
        else:
            print(f"   • {col}")
    
    print("\n" + "="*80)


# ══════════════════════════════════════════════════════════════════════════════
# FUNCIÓN REPORTE DETALLADO
# ══════════════════════════════════════════════════════════════════════════════

def generar_reporte_detallado():
    """Genera reporte detallado por producto con comparación Contactado vs CD_R"""
    
    print("\n" + "="*80)
    print("📊 REPORTE DETALLADO POR PRODUCTO")
    print("="*80)
    
    try:
        encoding = detectar_encoding(RUTA_EPISODIOS)
        df = pd.read_csv(RUTA_EPISODIOS, encoding=encoding)
    except Exception as e:
        print(f"❌ Error: {e}")
        return
    
    if 'Grupo_Producto' not in df.columns:
        print("⚠️  No existe columna 'Grupo_Producto'")
        return
    
    print(f"\n{'='*80}")
    print(f"{'PRODUCTO':<30} {'Eps':>8} {'Contactado':>12} {'CD_R':>12} {'Delta':>12} {'PDP':>8}")
    print(f"{'='*80}")
    
    for producto in sorted(df['Grupo_Producto'].unique()):
        df_prod = df[df['Grupo_Producto'] == producto]
        total = len(df_prod)
        
        contactados = (df_prod['Contactado'] == 'SÍ').sum()
        cd_r = (df_prod['CD_R'] == 'SÍ').sum()
        delta = contactados - cd_r
        pdp = (df_prod['PDP'] == 'SÍ').sum()
        
        print(f"{producto:<30} {total:>8,} {contactados:>6,}({contactados/total*100:>4.1f}%) "
              f"{cd_r:>6,}({cd_r/total*100:>4.1f}%) {delta:>6,}({delta/total*100:>4.1f}%) "
              f"{pdp:>6,}")
    
    print(f"{'='*80}")
    
    # Resumen global
    print(f"\n{'TOTAL':<30} {len(df):>8,}")
    print(f"   - Contactado (incluye cortó): {(df['Contactado']=='SÍ').sum():>6,} ({(df['Contactado']=='SÍ').sum()/len(df)*100:.1f}%)")
    print(f"   - CD_R (efectivo):            {(df['CD_R']=='SÍ').sum():>6,} ({(df['CD_R']=='SÍ').sum()/len(df)*100:.1f}%)")
    print(f"   - Llamadas cortadas:          {((df['Contactado']=='SÍ').sum() - (df['CD_R']=='SÍ').sum()):>6,}")
    
    # Análisis de contención por contacto
    if 'Resultado' in df.columns:
        print(f"\n{'='*80}")
        print(f"📈 ANÁLISIS DE CONTENCIÓN POR TIPO DE CONTACTO")
        print(f"{'='*80}")
        
        df_cerrados = df[df['Resultado'].isin(['CONTENIDO', 'NO CONTENIDO'])]
        
        if len(df_cerrados) > 0:
            # Sin contacto
            sin_contacto = df_cerrados[df_cerrados['CD_R'] == 'NO']
            if len(sin_contacto) > 0:
                cont_sin = (sin_contacto['Resultado'] == 'CONTENIDO').sum()
                pct_sin = cont_sin / len(sin_contacto) * 100
                print(f"\nSIN CONTACTO (CD_R=NO):")
                print(f"   Episodios: {len(sin_contacto):,}")
                print(f"   Contenidos: {cont_sin:,} ({pct_sin:.1f}%)")
            
            # Con contacto
            con_contacto = df_cerrados[df_cerrados['CD_R'] == 'SÍ']
            if len(con_contacto) > 0:
                cont_con = (con_contacto['Resultado'] == 'CONTENIDO').sum()
                pct_con = cont_con / len(con_contacto) * 100
                print(f"\nCON CONTACTO (CD_R=SÍ):")
                print(f"   Episodios: {len(con_contacto):,}")
                print(f"   Contenidos: {cont_con:,} ({pct_con:.1f}%)")
            
            # Efecto de contacto
            if len(sin_contacto) > 0 and len(con_contacto) > 0:
                efecto = pct_con - pct_sin
                print(f"\nEFECTO DE CONTACTO:")
                print(f"   Lift: +{efecto:.1f} puntos porcentuales")
                print(f"   Interpretación: {'⭐ Gestión es MUY efectiva' if efecto > 40 else '✅ Gestión es efectiva' if efecto > 20 else '⚠️ Gestión tiene efecto moderado' if efecto > 10 else '❌ Gestión tiene poco efecto'}")


# ══════════════════════════════════════════════════════════════════════════════
# EJECUCIÓN
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    actualizar_episodios_con_gestiones()
    print("\n")
    generar_reporte_detallado()
    
    print("\n" + "="*80)
    print("🎉 FINALIZADO")
    print("="*80 + "\n")