import io
import os
import sys
import time
import calendar
import pandas as pd
import numpy as np
from datetime import datetime, date

# db_config.py / cartera_config.py estan en la misma carpeta que este script
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db_config import get_engine_cartera_g, get_data_root
from cartera_config import cartera_g_campana_id, carpeta_cartera_g, carpeta_estrategia_del_dia

# ============================================================
# CONFIGURACIÓN CENTRAL
# ============================================================
# Credenciales: se leen del .env via db_config.get_engine_cartera_g()
#   DB_NAME_CARTERA_G (por defecto bd_cartera_g)
#   DB_USER_CARTERA_G / DB_PASSWORD_CARTERA_G / DB_HOST_CARTERA_G  (opcionales;
#   si no estan, usa DB_USER / DB_PASSWORD / DB_HOST)
#
# Campaña: la ACTIVA de bd_cartera_g, sola (ver cartera_g_campana_id en cartera_config.py).
#   CARTERA_G_CAMPANA_ID en el .env solo sirve para elegir si hay mas de una activa.
# Gestores: por defecto Asesor_17 (195) y Asesor_18 (206) (Analista 2026-11-19; antes 28 y 195).
#   Se pueden sobrescribir en el .env con CARTERA_G_GESTOR_IDS=195,206
#   El NUMERO de cada asesora no va aqui: va en Dashboard de Estrategia\asesoras_sms.json (cartera_g_asesoras).
CAMPANA_ID = cartera_g_campana_id()
GESTOR_ID  = tuple(int(x) for x in os.getenv("CARTERA_G_GESTOR_IDS", "195,206").split(",") if x.strip())
GESTOR_SQL = ", ".join(str(g) for g in GESTOR_ID)   # evita el "(28,)" invalido si queda uno solo

# --- Ventana de fechas automatica: ultimos 6 meses INCLUIDO el mes actual ---
# Ej. hoy 26-10-2026 -> desde 2026-05-01 hasta 2026-10-31 (mayo..octubre).
MESES_VENTANA = 6

def _ventana_meses(n_meses, hoy=None):
    hoy = hoy or date.today()
    m = hoy.month - (n_meses - 1)
    a = hoy.year
    while m <= 0:
        m += 12
        a -= 1
    desde = date(a, m, 1)
    hasta = hoy.replace(day=calendar.monthrange(hoy.year, hoy.month)[1])
    return desde, hasta

_desde, _hasta = _ventana_meses(MESES_VENTANA)
FECHA_DESDE = _desde.strftime('%Y-%m-%d')
FECHA_HASTA = _hasta.strftime('%Y-%m-%d')
# Para columnas DATETIME: "< dia siguiente" incluye todo el ultimo dia
# (BETWEEN '...-31' corta en 00:00:00 y pierde las gestiones de ese dia).
FECHA_HASTA_EXCL = (pd.Timestamp(_hasta) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')

print(f"\n 📅 Ventana de gestiones/pagos: {FECHA_DESDE} a {FECHA_HASTA} (ultimos {MESES_VENTANA} meses)")

# ============================================================
# RUTA DE DESTINO (AUTOMÁTICA)
# ============================================================
# Si run_pipeline / otro script pasa una carpeta como argumento, se usa esa.
# Si no, va igual que las demas carteras:
#   <CARTERA_G>\ESTRATEGIA_DIARIA\AAAA-MM\Estrategia DD-MM (Cartera_G)
# (<CARTERA_G> = DATA_ROOT\CARTERA_G o EMPRESA_DIR_CARTERA_G del .env, para OneDrive)
if len(sys.argv) > 1 and sys.argv[1].strip():
    RUTA_DESTINO = sys.argv[1].strip()
else:
    try:
        RUTA_DESTINO = carpeta_estrategia_del_dia(carpeta_cartera_g(), "Cartera_G")
    except FileNotFoundError as e:
        print(f"❌ {e}")
        sys.exit(1)

os.makedirs(RUTA_DESTINO, exist_ok=True)
print(f"\n 📁 Carpeta de destino lista: {RUTA_DESTINO}")
print(f"   ✔ Todos los archivos se guardarán automáticamente aquí.\n")

OUTPUT_FILE = os.path.join(RUTA_DESTINO, f"cartera_g_{datetime.today().strftime('%Y%m%d')}.csv")

engine = get_engine_cartera_g()  # Una sola conexión reutilizada en todas las funciones

# ============================================================
# QUERIES
# ============================================================

def CARTERA_E_clientes():
    """Trae capital, deuda, datos personales y campaña por deudor."""
    query = f'''
    SELECT
        obligacion.gestor_id,
        pg.primer_nombre                AS Asesor,      -- nombre de la asesora (dashboard: SMS)
        deudor.documento                AS Doc_Cartera,
        obligacion.portafolio,
        deudor.tipo_doc                 AS Tipo_Documento,
        deudor.razon_social             AS NombreDeudor,
        deudor.PrimerNombre             AS Nombre,
        deudor.sueldo                   AS Sueldo,
        (SELECT direccion_correo FROM correo
         WHERE Deudor_id = deudor.idDeudor LIMIT 1) AS Correo,
        ROUND(SUM(IF(Moneda='S', Capital,      0))
            + SUM(IF(Moneda='D', Capital * 3.4, 0)), 2) AS TotalCapital,
        ROUND(SUM(IF(Moneda='S', deuda_total,      0))
            + SUM(IF(Moneda='D', deuda_total * 3.4, 0)), 2) AS TotalDeuda,
        obligacion.desc_campania,
        obligacion.monto_campania,
        obligacion.cuota,
        obligacion.nro_cuota,
        obligacion.plazo               AS Plazo,
        obligacion.cuotas_vencidas,
        obligacion.cuotas_pagadas
    FROM obligacion
    INNER JOIN campana camp ON obligacion.campana_id = camp.idCampana
    INNER JOIN cartera  cart ON camp.cartera_id      = cart.idCartera
    INNER JOIN deudor        ON deudor.idDeudor      = obligacion.Deudor_id
    LEFT  JOIN operador      ON operador.idOperador  = obligacion.Operador_id
    LEFT  JOIN persona  pg   ON pg.idPersona         = obligacion.Gestor_id
    WHERE obligacion.eliminado = 0
      AND obligacion.activo    = 1
      AND obligacion.campana_id IN ({CAMPANA_ID})
      AND obligacion.Gestor_id  IN ({GESTOR_SQL})
    GROUP BY cart.idCartera, obligacion.Deudor_id;
    '''
    return pd.read_sql(query, engine)


def cartera_g_telefonos():
    """
    Teléfonos de Cartera_G directo de su BD (bd_cartera_g), en cada corrida.
    (Hasta 2026-11-03 salían de un archivo Telefonos_CARTERA_G_*.csv que dejaba descargar_telefonos.py;
    ese script se retiró: Cartera_G es una sola campaña y la consulta es corta.)
    Las tablas proveedor / operadortelefonia / origen que tenía la consulta se quitaron: eran LEFT JOIN
    sin ninguna columna en el SELECT DISTINCT, así que no cambiaban el resultado y solo la hacían más lenta.
    """
    query = f'''
    SELECT DISTINCT
        telefono.idTelefono,
        obligacion.nrooperacion,
        obligacion.operacion,
        obligacion.producto,
        deudor.Documento,
        deudor.Razon_Social              AS Cliente,
        deudor.PrimerNombre,
        deudor.Sexo,
        telefono.Numero,
        telefono.tipoCtobusqueda,
        telefono.Observacion,
        contactabilidad.descripcion      AS MejorEstadoContacto,
        resultado.codigo                 AS MejorCodigoGestion,
        resultado.descripcion            AS MejorResultadoGestion,
        obligacion.CAMPANA_ID,
        telefono.plan_regulador,
        obligacion.fecha_vencimiento,
        obligacion.fecha_pago_haberes_min AS Fecha_pago_min,
        obligacion.fecha_pago_haberes_max AS Fecha_pago_max
    FROM telefono
    INNER JOIN obligacion      ON obligacion.Deudor_id        = telefono.Deudor_id
    INNER JOIN deudor          ON deudor.idDeudor             = telefono.Deudor_id
    LEFT  JOIN gestion         ON gestion.idGestion           = telefono.mejor_ges_id
    LEFT  JOIN resultado       ON resultado.idResultado       = gestion.resultado_id
    LEFT  JOIN contactabilidad ON contactabilidad.idContactabilidad = resultado.Contactabilidad_id
    WHERE telefono.eliminado    = 0
      AND telefono.activo       = 1
      AND obligacion.campana_id IN ({int(CAMPANA_ID)})
      AND obligacion.activo     = 1;
    '''
    _t = time.perf_counter()
    df = pd.read_sql(query, engine)
    print(f"   📞 Teléfonos desde la BD (campaña {CAMPANA_ID}): {len(df):,} filas en {time.perf_counter()-_t:.1f} s")
    # Mismos tipos que cuando venía del CSV (todo texto, vacíos como ''), para que el resto del
    # script no cambie: se pasa por un CSV en memoria igual que antes por el archivo.
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    df = pd.read_csv(buf, dtype=str, keep_default_na=False)
    # La fecha llega como texto ISO (AAAA-MM-DD): se convierte aqui explicitamente.
    try:
        df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce", format="ISO8601")
    except (TypeError, ValueError):   # pandas < 2.0 no conoce "ISO8601"
        df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce")
    df["idTelefono"] = pd.to_numeric(df["idTelefono"], errors="coerce").astype("Int64")
    df["Documento"]  = df["Documento"].str.strip()
    return df


def cartera_g_gestiones():
    """Trae resumen de gestiones por deudor: mejor código, último código, fecha y conteo."""
    query = f'''
    SELECT
        obligacion.idObligacion   AS id_obligacion,
        deudor.documento          AS Doc_Cartera,
        deudor.idDeudor,
        MIN(resultado.codigo)     AS MejorCodigo,
        SUBSTRING_INDEX(
            GROUP_CONCAT(resultado.codigo ORDER BY gestion.fecha_gestion DESC),
            ',', 1
        )                         AS UltimoCodigo,
        MAX(gestion.fecha_gestion) AS MaxFecha,
        COUNT(gestion.idGestion)   AS NroGest
    FROM gestion
    INNER JOIN campana   ON campana.idCampana     = gestion.Campana_id
    INNER JOIN deudor    ON deudor.idDeudor        = gestion.Deudor_id
    LEFT  JOIN obligacion ON obligacion.Deudor_id = gestion.Deudor_id
           AND obligacion.campana_id              = gestion.Campana_id
    INNER JOIN resultado ON resultado.idResultado  = gestion.Resultado_id
    WHERE gestion.eliminado = 0
      AND gestion.tipogestion_id IN (1, 3, 10, 13, 14, 15)
      AND gestion.fecha_gestion >= '{FECHA_DESDE}'
      AND gestion.fecha_gestion <  '{FECHA_HASTA_EXCL}'
      AND campana.idCampana IN ({CAMPANA_ID})
    GROUP BY obligacion.idObligacion, deudor.documento, deudor.idDeudor;
    '''
    return pd.read_sql(query, engine)


def cartera_g_pagos():
    """
    Pagos por cliente — query simplificado.
    Suma total pagado en soles por cliente desde FECHA_DESDE hasta hoy.
    """
    query = f"""
    SELECT
        p.fecha_pago,
        d.documento                               AS Doc_Cartera,
        d.razon_social                            AS NombreDeudor,
        o.portafolio,
        ROUND(SUM(
            IF(p.moneda = 'S', p.monto,
            IF(p.moneda = 'D', p.monto * COALESCE(p.tipo_cambio, 3.4), 0))
        ), 2)                                   AS total_pagado_mn
    FROM pago p
    INNER JOIN deudor     d ON d.idDeudor       = p.Deudor_id
    INNER JOIN obligacion o ON o.idObligacion   = p.Obligacion_id
    WHERE p.Campana_id  = {CAMPANA_ID}
      AND p.Gestor_id   IN ({GESTOR_SQL})
      AND p.fecha_pago >= '{FECHA_DESDE}'
      AND p.fecha_pago <  CURDATE() + INTERVAL 1 DAY
    GROUP BY
        d.documento,
        p.fecha_pago,
        o.portafolio
    ORDER BY
        d.documento,
        p.fecha_pago;
    """
    return pd.read_sql(query, engine)


def cartera_g_compromisos():
    """
    Compromisos de pago activos del mes actual.
    Muestra qué clientes prometieron pagar este mes, cuánto y para cuándo.
    """
    query = f"""
    SELECT
        d.documento                               AS Doc_Cartera,
        d.razon_social                            AS NombreDeudor,
        t.idTelefono                              AS idTelefono,
        o.portafolio,
        c.fecha_compromiso,
        c.fecha_cronograma,
        c.NroCuota,
        c.moneda,
        ROUND(
            IF(c.moneda = 'S', c.monto,
            IF(c.moneda = 'D', c.monto * 3.4, 0))
        , 2)                                    AS monto_mn,
        c.tipo_cobro,
        c.metodo_cobro,
        c.Confirmado,
        c.TotalPagos,
        CASE
            WHEN c.Confirmado = 1             THEN 'Pagado'
            WHEN c.fecha_compromiso < CURDATE() THEN 'Vencido sin pago'
            ELSE                                   'Pendiente'
        END                                     AS estado_compromiso
    FROM compromiso c
    INNER JOIN deudor     d ON d.idDeudor      = c.Deudor_id
    INNER JOIN obligacion o ON o.idObligacion  = c.Obligacion_id
    LEFT JOIN gestion     g ON g.idGestion      = c.Gestion_id
    LEFT JOIN telefono    t ON t.idTelefono     = g.Telefono_id
    WHERE c.Campana_id  = {CAMPANA_ID}
      AND c.Gestor_id   IN ({GESTOR_SQL})
      AND MONTH(c.fecha_compromiso) = MONTH(CURDATE())
      AND YEAR(c.fecha_compromiso)  = YEAR(CURDATE())
    ORDER BY
        c.fecha_compromiso ASC,
        monto_mn DESC;
    """
    return pd.read_sql(query, engine)


def cartera_g_alarmas():
    hoy = datetime.today()
    fecha_desde_str = hoy.strftime('%Y-%m-%d')  # siempre hoy

    # Calcular último día del mes automáticamente
    ultimo_dia = calendar.monthrange(hoy.year, hoy.month)[1]
    fecha_hasta_str = hoy.replace(day=ultimo_dia).strftime('%Y-%m-%d')
    
    print(f"   ℹ️  Usando la última fecha del mes actual para fin de alarmas: {fecha_hasta_str}")

    query = f"""
    SELECT
        cartera.nombre                              AS Cartera,
        alarma.idAlarma,
        alarma.estado_alarma,
        alarma.motivo_alarma,
        deudor.Documento                            AS Doc_Cartera,
        deudor.Razon_Social                         AS NombreDeudor,
        alarma.Fecha_Alarma,
        alarma.hora_alarma,
        CONCAT(persona.primer_nombre, ' ',
               persona.apellido_paterno)            AS Asesor
    FROM alarma
    INNER JOIN deudor   ON deudor.idDeudor       = alarma.Deudor_id
    INNER JOIN persona  ON persona.idPersona     = alarma.Gestor_id
    INNER JOIN campana  ON campana.idCampana     = alarma.Campana_id
    INNER JOIN cartera  ON cartera.idCartera     = campana.cartera_id
    WHERE alarma.estado_alarma = 1
      AND alarma.eliminado     = 0
      AND campana.idCampana    IN ({CAMPANA_ID})
      AND alarma.Fecha_Alarma >= '{fecha_desde_str}'
      AND alarma.Fecha_Alarma <= '{fecha_hasta_str}'
    ORDER BY
        alarma.Fecha_Alarma ASC,
        alarma.hora_alarma  ASC;
    """
    print(f"   📅 Obteniendo alarmas desde {fecha_desde_str} hasta {fecha_hasta_str}")
    return pd.read_sql(query, engine)

# ============================================================
# EXTRACCIÓN
# ============================================================
print("⏳ Extrayendo datos...")

df_c = CARTERA_E_clientes()
print(f"   ✔ Clientes:   {len(df_c)}")

df_t = cartera_g_telefonos()
print(f"   ✔ Teléfonos:  {len(df_t)}")

df_g = cartera_g_gestiones()
print(f"   ✔ Gestiones:  {len(df_g)}")

df_p = cartera_g_pagos()
print(f"   ✔ Pagos:      {len(df_p)}")

df_comp = cartera_g_compromisos()
print(f"   ✔ Compromisos: {len(df_comp)}")

df_al = cartera_g_alarmas()
print(f"   ✔ Alarmas:     {len(df_al)}")


# ============================================================
# TRANSFORMACIÓN
# ============================================================
print("\n🔧 Procesando...")

# --- El Documento del archivo de teléfonos es texto: se iguala Doc_Cartera de la
#     BD a texto en todas las tablas que se cruzan con él ---
for _d in (df_c, df_g, df_p, df_comp, df_al):
    if "Doc_Cartera" in _d.columns:
        _d["Doc_Cartera"] = _d["Doc_Cartera"].astype(str).str.strip()

# --- Filtrar teléfonos solo de clientes en cartera y validar formato ---
df_base = df_t[df_t["Documento"].isin(df_c["Doc_Cartera"])].copy()
df_base = df_base.merge(df_c, left_on="Documento", right_on="Doc_Cartera", how="left")
df_base["Numero"] = df_base["Numero"].astype(str)
df_base = df_base[df_base["Numero"].str.match(r"^9\d{8}$", na=False)]

# --- Unir gestiones ---
df_final = df_base.merge(df_g, left_on="Documento", right_on="Doc_Cartera", how="left")

# --- Sin gestión → MejorCodigo = 1157 (No Contactado / Sin gestión) ---
df_final['MejorCodigo'] = df_final['MejorCodigo'].fillna(1157).astype(int)

# --- Días de mora ---
hoy = pd.Timestamp.today().normalize()
df_final['dias_mora'] = (hoy - pd.to_datetime(df_final['fecha_vencimiento'])).dt.days

# --- Ventana de pago ---
dia_min = pd.to_numeric(df_final['Fecha_pago_min'], errors='coerce').fillna(0).astype(int)
dia_max = pd.to_numeric(df_final['Fecha_pago_max'], errors='coerce').fillna(0).astype(int)

fecha_pago_min = pd.to_datetime({
    'year':  hoy.year,
    'month': hoy.month,
    'day':   dia_min.clip(1, 28)
})
fecha_pago_max = pd.to_datetime({
    'year':  hoy.year,
    'month': hoy.month,
    'day':   dia_max.clip(1, 28)
})

df_final['dias_para_cobro'] = (fecha_pago_min - hoy).dt.days

df_final['en_ventana_pago'] = np.where(
    (hoy >= fecha_pago_min) & (hoy <= fecha_pago_max),
    'Sí - cobró', 'No'
)

# --- Segmento mora — corte dinámico por portafolio ---
port = df_final['portafolio'].str.upper()

mask_tard = port == '3. TARDIA'
mask_prej = port == '4. PREJUDICIAL'

def punto_corte(df, mascara):
    sub = df.loc[mascara, 'dias_mora'].dropna()
    if len(sub) == 0:
        return None
    return int(sub.min() + (sub.max() - sub.min()) / 2)

corte_tard = punto_corte(df_final, mask_tard)
corte_prej = punto_corte(df_final, mask_prej)

print(f"   📊 Corte dinámico TARDIA:      día {corte_tard}")
print(f"   📊 Corte dinámico PREJUDICIAL: día {corte_prej}")

conditions_mora = [
    mask_tard & (df_final['dias_mora'] <= corte_tard),
    mask_tard & (df_final['dias_mora'] >  corte_tard),
    mask_prej & (df_final['dias_mora'] <= corte_prej),
    mask_prej & (df_final['dias_mora'] >  corte_prej),
]
choices_mora = [
    'Tardía temprana',
    'Tardía avanzada',
    'Prejudicial temprana',
    'Prejudicial avanzada',
]
df_final['segmento_mora'] = np.select(conditions_mora, choices_mora, default='Sin clasificar')

# --- Rango capital para prejudicial ---
df_final['rango_capital_I'] = pd.cut(
    df_final['TotalCapital'],
    bins=[-0.01, 1999.99, 7999.99, 19999.99, float('inf')],
    labels=['1.[0K-2K]', '2.[2K-8K]', '3.[8K-20K]', '4.[+20K]'],
    right=True
).astype(str)

# --- Rango de cuota para tardía ---
df_final['cuota'] = pd.to_numeric(df_final['cuota'], errors='coerce').fillna(0)
df_final['rango_cuota'] = pd.cut(
    df_final['cuota'],
    bins=[-0.01, 499.99, 999.99, 1999.99, float('inf')],
    labels=['1.[0-500]', '2.[500-1K]', '3.[1K-2K]', '4.[+2K]'],
    right=True
).astype(str)

# ============================================================
# COLUMNAS ANALÍTICAS
# ============================================================

# --- TARDIA: análisis de cuotas ---
df_final['cuotas_vencidas'] = pd.to_numeric(df_final['cuotas_vencidas'], errors='coerce').fillna(0)
df_final['cuota']           = pd.to_numeric(df_final['cuota'],           errors='coerce').fillna(0)
df_final['nro_cuota']       = pd.to_numeric(df_final['nro_cuota'],       errors='coerce').fillna(0)
df_final['cuotas_pagadas']  = pd.to_numeric(df_final['cuotas_pagadas'],  errors='coerce').fillna(0)
df_final['Plazo']           = pd.to_numeric(df_final['Plazo'],           errors='coerce').fillna(0)
df_final['monto_vencido']   = (df_final['cuotas_vencidas'] * df_final['cuota']).round(2)

df_final['pct_avance_credito']   = np.where(
    df_final['Plazo'] > 0,
    (df_final['cuotas_pagadas'] / df_final['Plazo'] * 100).round(1),
    np.nan
)
df_final['ratio_cumplimiento_ciclo'] = np.where(
    df_final['nro_cuota'] > 0,
    (df_final['cuotas_pagadas'] / df_final['nro_cuota']).round(3),
    np.nan
)

df_final['perfil_pago'] = pd.cut(
    df_final['pct_avance_credito'].fillna(0),
    bins=[-1, 25, 50, 75, 100],
    labels=['Bajo (0-25%)', 'Regular (25-50%)', 'Bueno (50-75%)', 'Alto (75-100%)']
).astype(str)

condiciones_estancamiento = [
    df_final['dias_mora'] <= 30,
    (df_final['dias_mora'] > 30)  & (df_final['dias_mora'] <= 90),
    (df_final['dias_mora'] > 90)  & (df_final['dias_mora'] <= 180),
    df_final['dias_mora'] > 180,
]
etiquetas_estancamiento = ['Reciente (0-30d)', 'Moderado (31-90d)', 'Antiguo (91-180d)', 'Crónico (+180d)']
df_final['antiguedad_estancamiento'] = np.select(
    condiciones_estancamiento, etiquetas_estancamiento, default='Sin dato'
)

# --- PREJUDICIAL: análisis de campaña ---
df_final['pct_descuento_campania'] = np.where(
    (df_final['portafolio'].str.upper() == '4. PREJUDICIAL') & (df_final['TotalCapital'] > 0),
    ((1 - df_final['monto_campania'] / df_final['TotalCapital']) * 100).round(1),
    np.nan
)
df_final['nivel_descuento'] = np.where(
    df_final['pct_descuento_campania'].isna(), 'N/A',
    np.where(df_final['pct_descuento_campania'] >= 50, 'Agresivo (50%+)',
    np.where(df_final['pct_descuento_campania'] >= 30, 'Moderado (30-50%)',
    np.where(df_final['pct_descuento_campania'] >= 10, 'Leve (10-30%)',
    'Sin descuento')))
)

# --- AMBOS: intensidad y abandono de gestión ---
df_final['dias_sin_gestion'] = np.where(
    df_final['MaxFecha'].notna(),
    (hoy - pd.to_datetime(df_final['MaxFecha'])).dt.days,
    df_final['dias_mora']
)
df_final['intensidad_gestion'] = np.where(
    df_final['dias_mora'] > 0,
    (df_final['NroGest'].fillna(0) / df_final['dias_mora']).round(3),
    np.nan
)
df_final['alerta_abandono'] = np.where(
    df_final['NroGest'].fillna(0) == 0, 'Sin gestión',
    np.where(df_final['dias_sin_gestion'] > 15, 'Sin contacto +15d',
    np.where(df_final['dias_sin_gestion'] > 7,  'Sin contacto +7d',
    'Gestionado reciente'))
)

# --- AMBOS: capacidad de pago ---
df_final['ratio_deuda_sueldo'] = np.where(
    df_final['Sueldo'].fillna(0) > 0,
    (df_final['TotalDeuda'] / df_final['Sueldo']).round(2),
    np.nan
)
df_final['capacidad_pago'] = np.where(
    df_final['ratio_deuda_sueldo'].isna(), 'Sin dato',
    np.where(df_final['ratio_deuda_sueldo'] <= 1,  'Alta (deuda < 1 sueldo)',
    np.where(df_final['ratio_deuda_sueldo'] <= 3,  'Media (1-3 sueldos)',
    np.where(df_final['ratio_deuda_sueldo'] <= 6,  'Baja (3-6 sueldos)',
    'Muy baja (6+ sueldos)')))
)

# --- Ordenar ---
df_final = df_final.sort_values(
    ['TotalCapital'],
    ascending=[False]
).reset_index(drop=True)

# ============================================================
# COLUMNAS FINALES
# ============================================================
columnas_excel = [
    'idTelefono', 'gestor_id', 'Asesor', 'NombreDeudor', 'Nombre', 'Sexo', 'Tipo_Documento', 'Documento',
    'Numero', 'tipoCtobusqueda', 'plan_regulador', 'Observacion', 'Correo',
    'portafolio', 'producto','nrooperacion', 'operacion' , 'TotalCapital', 'TotalDeuda',
    'monto_campania', 'desc_campania',
    'cuota', 'nro_cuota', 'Plazo', 'cuotas_pagadas', 'cuotas_vencidas',
    'monto_vencido', 'pct_avance_credito', 'ratio_cumplimiento_ciclo',
    'perfil_pago', 'antiguedad_estancamiento',
    'pct_descuento_campania', 'nivel_descuento',
    'fecha_vencimiento', 'dias_mora',
    'Fecha_pago_min', 'Fecha_pago_max', 'dias_para_cobro', 'en_ventana_pago',
    'MejorEstadoContacto', 'MejorCodigoGestion', 'MejorResultadoGestion',
    'MejorCodigo', 'UltimoCodigo', 'MaxFecha', 'NroGest',
    'dias_sin_gestion', 'intensidad_gestion', 'alerta_abandono',
    'segmento_mora', 'rango_capital_I', 'rango_cuota',
    'Sueldo', 'ratio_deuda_sueldo', 'capacidad_pago',
]

columnas_excel = [c for c in columnas_excel if c in df_final.columns]
df_excel = df_final[columnas_excel]

# ============================================================
# EXPORTAR
# ============================================================
df_excel.to_csv(OUTPUT_FILE, index=False, encoding='utf-8-sig')
print(f"\n✅ Exportado base marcación: {OUTPUT_FILE}  ({len(df_excel)} filas)")

# ============================================================
# EXPORTAR PAGOS Y COMPROMISOS
# ============================================================
OUTPUT_PAGOS = os.path.join(RUTA_DESTINO, f"pagos_cartera_g_{datetime.today().strftime('%Y%m%d')}.csv")
OUTPUT_COMPROMISOS = os.path.join(RUTA_DESTINO, f"compromisos_cartera_g_{datetime.today().strftime('%Y%m%d')}.csv")

ref_cliente = df_excel[['Documento', 'TotalCapital', 'segmento_mora', 'rango_capital_I']].drop_duplicates('Documento')

# Pagos
df_pagos = df_p.merge(ref_cliente, left_on='Doc_Cartera', right_on='Documento', how='left')
columnas_pagos = [
    'NombreDeudor', 'Doc_Cartera', 'portafolio', 'fecha_pago', 'total_pagado_mn',
    'segmento_mora', 'rango_capital_I',
]
columnas_pagos = [c for c in columnas_pagos if c in df_pagos.columns]
df_pagos = df_pagos[columnas_pagos]
df_pagos = df_pagos.sort_values(
    ['portafolio', 'fecha_pago', 'total_pagado_mn'],
    ascending=[True, True, False]
)

# Compromisos
df_comp_enr = df_comp.merge(ref_cliente, left_on='Doc_Cartera', right_on='Documento', how='left')
col_comp = [
    'NombreDeudor', 'Doc_Cartera', 'idTelefono', 'portafolio_x', 'segmento_mora', 'rango_capital_I',
    'fecha_compromiso', 'fecha_cronograma', 'NroCuota',
    'moneda', 'monto_mn', 'tipo_cobro', 'metodo_cobro',
    'estado_compromiso', 'Confirmado', 'TotalPagos',
]
col_comp = [c for c in col_comp if c in df_comp_enr.columns]
df_comp_enr = df_comp_enr[col_comp].rename(columns={"portafolio_x": "portafolio"})

df_pagos.to_csv(OUTPUT_PAGOS, index=False, encoding='utf-8-sig')
df_comp_enr.to_csv(OUTPUT_COMPROMISOS, index=False, encoding='utf-8-sig')

print(f"✅ Exportado pagos       : {OUTPUT_PAGOS}  ({len(df_pagos)} filas)")
print(f"✅ Exportado compromisos : {OUTPUT_COMPROMISOS}  ({len(df_comp_enr)} filas)")

# ============================================================
# EXPORTAR ALARMAS
# ============================================================
OUTPUT_ALARMAS = os.path.join(RUTA_DESTINO, f"alarmas_cartera_g_{datetime.today().strftime('%Y%m%d')}.csv")

if len(df_al) > 0:
    ref_alarma = df_excel[['Documento', 'portafolio', 'TotalCapital',
                             'segmento_mora', 'rango_capital_I',
                             'dias_mora', 'alerta_abandono', 'capacidad_pago']].drop_duplicates('Documento')
    df_alarmas = df_al.merge(ref_alarma, left_on='Doc_Cartera', right_on='Documento', how='left')
    col_al = [
        'Asesor', 'NombreDeudor', 'Doc_Cartera', 'Cartera',
        'portafolio', 'segmento_mora', 'rango_capital_I',
        'Fecha_Alarma', 'hora_alarma', 'motivo_alarma', 'estado_alarma',
        'dias_mora', 'TotalCapital', 'alerta_abandono', 'capacidad_pago',
        'idAlarma',
    ]
    col_al = [c for c in col_al if c in df_alarmas.columns]
    df_alarmas = df_alarmas[col_al]
    df_alarmas = df_alarmas.sort_values(['Fecha_Alarma', 'hora_alarma'], ascending=True)
    df_alarmas.to_csv(OUTPUT_ALARMAS, index=False, encoding='utf-8-sig')
    print(f"✅ Exportado alarmas:        {OUTPUT_ALARMAS}  ({len(df_alarmas)} filas)")
else:
    print(f"ℹ️  Sin alarmas activas para el periodo — archivo no generado.")


# ============================================================
# RESUMEN EN CONSOLA
# ============================================================
print("\n" + "="*55)
print("  RESUMEN DE CARTERA")
print("="*55)
print(f"  Total registros        : {len(df_excel):>6}")
print(f"  Clientes únicos        : {df_excel['Documento'].nunique():>6}")
print(f"  Capital total (S/)     : {df_excel.groupby('Documento')['TotalCapital'].first().sum():>12,.2f}")
print(f"  En ventana de pago HOY : {(df_excel['en_ventana_pago']=='Sí - cobró').sum():>6}")
print(f"  Sin gestión reciente   : {(df_excel['NroGest'].isna() | (df_excel['NroGest']==0)).sum():>6}")
print()
print("  Por segmento de mora:")
resumen = (
    df_excel.groupby('segmento_mora')
    .agg(registros=('Documento','count'), capital=('TotalCapital','sum'))
    .sort_index()
)
for seg, row in resumen.iterrows():
    print(f"    {seg:<28} {int(row['registros']):>4} reg  |  S/ {row['capital']:>12,.2f}")

print()
print("  Recaudo hasta hoy (pagos confirmados):")
if len(df_pagos) > 0:
    recaudo_total = df_pagos['total_pagado_mn'].sum()
    clientes_pagaron = df_pagos['Doc_Cartera'].nunique()
    capital_total = df_excel.groupby('Documento')['TotalCapital'].first().sum()
    print(f"    Clientes que pagaron   : {clientes_pagaron:>6}")
    print(f"    Total recaudado (S/)   : {recaudo_total:>12,.2f}")
    print(f"    % sobre capital        : {(recaudo_total / capital_total * 100) if capital_total > 0 else 0:>11.1f}%")
    print()
    print("    Por portafolio:")
    rec_port = df_pagos.groupby('portafolio')['total_pagado_mn'].sum()
    for port, monto in rec_port.items():
        print(f"      {port:<30} S/ {monto:>12,.2f}")
    print()
    print("    Por mes:")
    rec_mes = df_pagos.groupby(pd.to_datetime(df_pagos['fecha_pago']).dt.to_period('M').astype(str))['total_pagado_mn'].sum()
    for mes, monto in rec_mes.items():
        print(f"      {mes:<10} S/ {monto:>12,.2f}")
else:
    print("    Sin pagos registrados en el periodo.")
print("="*55)