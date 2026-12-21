import pandas as pd
import numpy as np
from datetime import datetime
from db_config import get_engine
import sys
import os
import unicodedata
from io import StringIO
import time
from db_config import get_data_root

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# ─────────────────────────────────────────────
# RUTAS FIJAS Y CONFIGURACIÓN (EDITABLES)
# ─────────────────────────────────────────────
# CONFIGURACIÓN
# ─────────────────────────────────────────────

# Opciones de plataformas (y sus rutas)l de Salida por defecto
_DATA_ROOT = get_data_root()
RUTA_SALIDA_DEFECTO = os.path.join(_DATA_ROOT, "Reportes_Automatizados")

# Si está definida EMPRESA_DIR_CARTERA_C, los canales de Cartera_C se leen desde allí; si no, desde Reportes_HT
_DIR_CARTERA_C = os.getenv("EMPRESA_DIR_CARTERA_C")
def _ruta_canal(sub_ref, sub_ht):
    if _DIR_CARTERA_C:
        p = os.path.join(_DIR_CARTERA_C, sub_ref)
        if not os.path.exists(p):
            raise FileNotFoundError(
                f"[Error] La ruta configurada en EMPRESA_DIR_CARTERA_C para '{sub_ref}' no existe: '{p}'. "
                f"Verifica la variable en .env o la ruta en disco."
            )
        return p
    return os.path.join(_DATA_ROOT, r"Reportes_HT", sub_ht)

# 4. Rutas de lectura de archivos por plataforma (Ajusta las rutas a tu PC local si es necesario)
RUTAS_PLATAFORMAS = {
    "1": {"nombre": "PROVEEDOR_SMS2",           "ruta": _ruta_canal("SMS", "PROVEEDOR_SMS2")},
    "2": {"nombre": "PROVEEDOR_SMS1",       "ruta": None},   # Extrae de BD
    "3": {"nombre": "PREDICTIVO",     "ruta": _ruta_canal("PREDICTIVO", "PREDICTIVO")},
    "4": {"nombre": "IVR",            "ruta": _ruta_canal("IVR", "IVR")},
    "5": {"nombre": "GESTIONES_CALL", "ruta": None},   # Extrae de BD
    "6": {"nombre": "EMAIL",          "ruta": _ruta_canal("CORREO", "EMAIL")},   # export Correos del dashboard_masivo
}

# Columnas esperadas al leer archivos físicos
COLUMNAS_MAP = {
    "PROVEEDOR_SMS2": {"celular": "telefono", "mensaje": "observacion", "fecha de envio": "fecha_gestion", "dni": "documento"},
    "PROVEEDOR_SMS1": {"Telefono": "telefono", "Id": "documento", "Fecha_Hora(AMERICA/Lima)": "fecha_gestion", "Mensaje": "observacion"},
    "PREDICTIVO": {"Telefono": "telefono", "DOC": "documento", "Fecha": "fecha_gestion", "Codigo ISUP": "codigo_resultado", "Estado": "estado"},
    "IVR": {"Numero marcado": "telefono", "Nombre cliente": "documento", "Codigo ISDN": "codigo_resultado", "Fecha de inicio": "fecha_gestion", "Estado": "estado"},
    "EMAIL": {"Doc_Cartera": "documento", "Correo": "correo"},
}

REQUERIDAS = {
    "IVR": ["telefono", "documento", "fecha_gestion", "estado"],
}

MAPEO_CODIGO_CALL_GENERAL = {
    "1111": ("Llamada Saliente", "Ya Pago",                          "Titular"),
    "1112": ("Llamada Saliente", "Ya Pago",                          "Titular"),
    "1113": ("Llamada Saliente", "Recordatorio Pdp",                 "Titular"),
    "1114": ("Llamada Saliente", "Recordatorio Pdp",                 "Titular"),
    "1115": ("Llamada Saliente", "Negociación",                      "Titular"),
    "1116": ("Llamada Saliente", "Negociación",                      "Titular"),
    "1117": ("Llamada Saliente", "Llamada Informativa",              "Titular"),
    "1118": ("Llamada Saliente", "Dificultad Pago",                  "Titular"),
    "1119": ("Llamada Saliente", "Cita Presencial",                  "Titular"),
    "1120": ("Llamada Saliente", "Renuente",                         "Titular"),
    "1121": ("Llamada Saliente", "Renuente",                         "Titular"),
    "1122": ("Llamada Saliente", "Reclamo",                          "Titular"),
    "1123": ("Llamada Saliente", "Desacuerdo",                       "Titular"),
    "1124": ("Llamada Saliente", "Cita Telefonica",                  "Titular"),
    "1125": ("Llamada Saliente", "Llamada Informativa",              "Conyuge"),
    "1126": ("Llamada Saliente", "Mensaje",                          "Se Hablo Con Familiar"),
    "1127": ("Llamada Saliente", "Mensaje",                          "Se Hablo Con Tercero"),
    "1128": ("Llamada Saliente", "Cliente Fallecido",                "Se Hablo Con Familiar"),
    "1129": ("Reportar Visita",  "Dejo Mensaje Bajo Puerta",         "Ninguno"),
    "1130": ("Reportar Visita",  "Dejo Mensaje Bajo Puerta",         "Ninguno"),
    "1131": ("Llamada Saliente", "Colgo",                            "Ninguno"),
    "1132": ("Llamada Saliente", "No Contestan",                     "Ninguno"),
    "1133": ("Llamada Saliente", "Mensaje",                          "Contestador"),
    "1134": ("Llamada Saliente", "Mensaje",                          "Contestador"),
    "1135": ("Reportar Visita",  "Ilocalizado",                      "Se Mudo"),
    "1136": ("Reportar Visita",  "Ilocalizado",                      "No Lo Conocen / Nadie Da Razon"),
    "1137": ("Reportar Visita",  "Ilocalizado",                      "No Lo Conocen / Nadie Da Razon"),
    "1138": ("Llamada Saliente", "Ilocalizado",                      "Telefono No Existe"),
    "1139": ("Llamada Saliente", "Ilocalizado",                      "Telefono Equivocado"),
    "1140": ("Reportar Visita",  "Ilocalizado",                      "No Lo Conocen / Nadie Da Razon"),
    "1141": ("Reportar Visita",  "Ilocalizado",                      "Direccion No Existe"),
    "1142": ("Correo Web",       "Consulta",                         "Titular"),
    "1143": ("Correo Web",       "Consulta",                         "Titular"),
    "1144": ("", "", ""),
    "1145": ("", "", ""),
    "1146": ("", "", ""),
    "1147": ("WhatsApp",         "Consulta",                         "Titular"),
    "1148": ("WhatsApp",         "Consulta",                         "Titular"),
    "1149": ("Envío WhatsApp",   "No Visto",                         "Ninguno"),
    "1150": ("Envío Sms",        "Mensaje Envíado",                  "Ninguno"),
    "1151": ("Envío Sms",        "Mensaje Envíado",                  "Ninguno"),
    "1152": ("Llamada Saliente", "No Contestan",                     "Ninguno"),
    "1153": ("Llamada Saliente", "No Contestan",                     "Ninguno"),
    "1154": ("Llamada Saliente", "No Contestan",                     "Ninguno"),
    "1155": ("Busqueda De Información", "Busqueda",                  "Ninguno"),
    "1156": ("Busqueda De Información", "Busqueda",                  "Ninguno"),
    "1157": ("", "", ""),
}

# Cartera_H hereda el mapeo general y solo sobreescribe los códigos que difieren
# (ajustes de terminología exigidos por el catálogo oficial de Cartera_H).
MAPEO_CODIGO_CALL_CARTERA_H = {
    **MAPEO_CODIGO_CALL_GENERAL,
    "1115": ("Llamada Saliente", "Solicita Negociación",             "Titular"),
    "1116": ("Llamada Saliente", "Solicita Negociación",             "Titular"),
    "1125": ("Llamada Saliente", "Llamada Informativa",              "Cónyuge"),   # con tilde
    "1129": ("Llamada Saliente", "Bajo Puerta",                      "Ninguno"),
    "1130": ("Llamada Saliente", "Bajo Puerta",                      "Ninguno"),
    "1135": ("Llamada Saliente", "Se Mudo",                          "Ninguno"),
    "1136": ("Llamada Saliente", "No Lo Conocen / Nadie Da Razon",   "Ninguno"),
    "1137": ("Llamada Saliente", "No Lo Conocen / Nadie Da Razon",   "Ninguno"),
    "1138": ("Llamada Saliente", "Telefono No Existe",               "Ninguno"),
    "1139": ("Llamada Saliente", "Telefono Equivocado",              "Ninguno"),
    "1140": ("Llamada Saliente", "No Lo Conocen / Nadie Da Razon",   "Ninguno"),
    "1141": ("Llamada Saliente", "Direccion No Existe",              "Ninguno"),
    "1142": ("Llamada Saliente", "Llamada Informativa",              "Titular"),
    "1143": ("Llamada Saliente", "Llamada Informativa",              "Titular"),
    "1147": ("Llamada Saliente", "Llamada Informativa",              "Titular"),
    "1148": ("Llamada Saliente", "Llamada Informativa",              "Titular"),
    "1149": ("Llamada Saliente", "No Contestan",                     "Ninguno"),
    "1150": ("Llamada Saliente", "Mensaje",                          "Contestador"),
    "1151": ("Llamada Saliente", "Mensaje",                          "Contestador"),
    "1155": ("Llamada Saliente", "No Lo Conocen / Nadie Da Razon",   "Ninguno"),
    "1156": ("Llamada Saliente", "No Lo Conocen / Nadie Da Razon",   "Ninguno"),
}

# Mapeo de códigos para Cartera_C — terminología exigida por el sistema Cartera_C/Cartera_R.
# Cada entrada: codigo -> (Canal, Resultado_Interaccion, Parentesco)
MAPEO_CODIGO_CALL_CARTERA_C = {
    "1111": ("Llamada Saliente", "Contacto Directo Ya Pago",       "Titular"),
    "1112": ("Llamada Saliente", "Contacto Directo Ya Pago",       "Titular"),
    "1113": ("Llamada Saliente", "Contacto Directo Con Promesa",   "Titular"),
    "1114": ("Llamada Saliente", "Contacto Directo Con Promesa",   "Titular"),
    "1115": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1116": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1117": ("Llamada Saliente", "Contacto Directo Seguimiento",   "Titular"),
    "1118": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1119": ("Llamada Saliente", "Contacto Directo Seguimiento",   "Titular"),
    "1120": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1121": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1122": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1123": ("Llamada Saliente", "Contacto Directo Sin Promesa",   "Titular"),
    "1124": ("Llamada Saliente", "Contacto Directo Seguimiento",   "Titular"),
    "1125": ("Llamada Saliente", "Contacto Indirecto",             "Cónyuge"),
    "1126": ("Llamada Saliente", "Contacto Indirecto",             "Familiar"),
    "1127": ("Llamada Saliente", "Contacto Indirecto",             "Terceros"),
    "1128": ("Llamada Saliente", "Contacto Indirecto",             "Familiar"),
    "1129": ("Llamada Saliente", "Contacto Indirecto",             "No contacto"),
    "1130": ("Llamada Saliente", "Contacto Indirecto",             "No contacto"),
    "1131": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1132": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1133": ("Llamada Saliente", "Buzón de Voz",                  "Bandeja de entrada"),
    "1134": ("Llamada Saliente", "Buzón de Voz",                  "Bandeja de entrada"),
    "1135": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1136": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1137": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1138": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1139": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1140": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1141": ("Llamada Saliente", "Número No Válido",              "No contacto"),
    "1142": ("Email",           "Contacto Directo Seguimiento",   "Titular"),
    "1143": ("Email",           "Contacto Directo Seguimiento",   "Titular"),
    "1144": ("", "", ""),
    "1145": ("", "", ""),
    "1146": ("", "", ""),
    "1147": ("WhatsApp",        "Contacto Directo Seguimiento",   "Titular"),
    "1148": ("WhatsApp",        "Contacto Directo Seguimiento",   "Titular"),
    "1149": ("WhatsApp",        "No Contesta",                   "No contacto"),
    "1150": ("SMS",             "No Contesta",                   "Bandeja de entrada"),
    "1151": ("SMS",             "No Contesta",                   "Bandeja de entrada"),
    "1152": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1153": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1154": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1155": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1156": ("Llamada Saliente", "No Contesta",                   "No contacto"),
    "1157": ("", "", ""),
}

# ─────────────────────────────────────────────
# MAPEO DE ESTADOS (PREDICTIVO / IVR) -> TÉRMINOS OFICIALES (REACCION, CONTACTO)
# Los estados crudos de los archivos PREDICTIVO/IVR no existen en el catálogo
# oficial, así que se traducen aquí. La clave es el estado NORMALIZADO con _norm().
# ─────────────────────────────────────────────
MAPEO_ESTADO_REACCION = {
    # PREDICTIVO
    "buzon_de_voz": ("Mensaje", "Contestador"),
    "no_responde":  ("No Contestan", "Ninguno"),
    "abandonada":   ("Colgo", "Ninguno"),
    # IVR
    "llamada_contestada": ("No Contestan", "Ninguno"),
    "revisar_numero":     ("Telefono No Existe", "Ninguno"),
}

MAPEO_ESTADO_REACCION_CARTERA_C = {
    # PREDICTIVO
    "buzon_de_voz": ("Buzón de Voz", "Bandeja de entrada"),
    "no_responde":  ("No Contesta", "No contacto"),
    "abandonada":   ("No Contesta", "No contacto"),
    # IVR
    "llamada_contestada": ("No Contesta", "No contacto"),
    "revisar_numero":     ("Número No Válido", "No contacto"),
}

# ─────────────────────────────────────────────
# CATÁLOGO OFICIAL DE COMBOS VÁLIDOS (ACCION, REACCION, CONTACTO)
# Cualquier combo fuera de esta lista se marca en la columna _REVISAR del Excel.
# ─────────────────────────────────────────────
COMBOS_OFICIALES = {
    ("Llamada Saliente", "Ya Pago", "Aval"),
    ("Llamada Saliente", "Ya Pago", "Cónyuge"),
    ("Llamada Saliente", "Ya Pago", "Se Hablo Con Familiar"),
    ("Llamada Saliente", "Ya Pago", "Titular"),
    ("Llamada Saliente", "Recordatorio Pdp", "Aval"),
    ("Llamada Saliente", "Propuesta de Pago", "Aval"),
    ("Llamada Saliente", "Recordatorio Pdp", "Cónyuge"),
    ("Llamada Saliente", "Propuesta de Pago", "Cónyuge"),
    ("Llamada Saliente", "Recordatorio Pdp", "Titular"),
    ("Llamada Saliente", "Propuesta de Pago", "Titular"),
    ("Llamada Saliente", "Cita Telefonica", "Titular"),
    ("Llamada Saliente", "Cita Presencial", "Titular"),
    ("Llamada Saliente", "Cita Telefonica", "Aval"),
    ("Llamada Saliente", "Cita Presencial", "Aval"),
    ("Llamada Saliente", "Solicita Negociación", "Aval"),
    ("Llamada Saliente", "Cita Telefonica", "Cónyuge"),
    ("Llamada Saliente", "Cita Presencial", "Cónyuge"),
    ("Llamada Saliente", "Solicita Negociación", "Cónyuge"),
    ("Llamada Saliente", "Cita Telefonica", "Se Hablo Con Familiar"),
    ("Llamada Saliente", "Cita Presencial", "Se Hablo Con Familiar"),
    ("Llamada Saliente", "Cita Telefonica", "Se Hablo Con Tercero"),
    ("Llamada Saliente", "Cita Presencial", "Se Hablo Con Tercero"),
    ("Llamada Saliente", "Solicita Negociación", "Titular"),
    ("Llamada Saliente", "Dificultad Pago", "Titular"),
    ("Llamada Saliente", "Llamada Informativa", "Titular"),
    ("Llamada Saliente", "Desacuerdo", "Titular"),
    ("Llamada Saliente", "Dificultad Pago", "Aval"),
    ("Llamada Saliente", "Llamada Informativa", "Aval"),
    ("Llamada Saliente", "Desacuerdo", "Aval"),
    ("Llamada Saliente", "Dificultad Pago", "Cónyuge"),
    ("Llamada Saliente", "Llamada Informativa", "Cónyuge"),
    ("Llamada Saliente", "Desacuerdo", "Cónyuge"),
    ("Llamada Saliente", "Renuente", "Titular"),
    ("Llamada Saliente", "Reclamo", "Titular"),
    ("Llamada Saliente", "Renuente", "Aval"),
    ("Llamada Saliente", "Reclamo", "Aval"),
    ("Llamada Saliente", "Renuente", "Cónyuge"),
    ("Llamada Saliente", "Reclamo", "Cónyuge"),
    ("Llamada Saliente", "Reclamo", "Se Hablo Con Tercero"),
    ("Llamada Saliente", "Programa Reinsertar", "Titular"),
    ("Llamada Saliente", "Mensaje", "Se Hablo Con Familiar"),
    ("Llamada Saliente", "Mensaje", "Se Hablo Con Tercero"),
    ("Llamada Saliente", "Cliente Fallecido", "Aval"),
    ("Llamada Saliente", "Cliente Fallecido", "Cónyuge"),
    ("Llamada Saliente", "Cliente Fallecido", "Se Hablo Con Familiar"),
    ("Llamada Saliente", "Mensaje", "Contestador"),
    ("Llamada Saliente", "Bajo Puerta", "Ninguno"),
    ("Llamada Saliente", "Rechazado", "Ninguno"),
    ("Llamada Saliente", "Ocupado", "Ninguno"),
    ("Llamada Saliente", "No Contestan", "Ninguno"),
    ("Llamada Saliente", "Colgo", "Ninguno"),
    ("Llamada Saliente", "Dañado", "Ninguno"),
    ("Llamada Saliente", "Telefono Equivocado", "Ninguno"),
    ("Llamada Saliente", "No Lo Conocen / Nadie Da Razon", "Ninguno"),
    ("Llamada Saliente", "Telefono No Existe", "Ninguno"),
    ("Llamada Saliente", "Direccion No Existe", "Ninguno"),
    ("Llamada Saliente", "Se Mudo", "Ninguno"),
}

# ─────────────────────────────────────────────
# FUNCIONES AUXILIARES (HELPERS)
# ─────────────────────────────────────────────
def separador(titulo=""):
    print("\n" + "-" * 60)
    if titulo: print(f"  {titulo}")
    print("-" * 60)

def clean_key(series):
    return series.astype(str).str.strip().str.replace(r'\.0$', '', regex=True)

def _norm(s: str) -> str:
    if pd.isna(s): return ""
    s = str(s).strip().replace('"', '').replace("'", "")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return " ".join(s.split()).lower().replace(" ", "_")

def _fila_cabecera(path: str, canal: str, max_filas: int = 15):
    """Devuelve el índice (0-based) de la fila que contiene la cabecera esperada del canal, o None."""
    claves = [_norm(k) for k in COLUMNAS_MAP[canal]]
    try:
        if path.lower().endswith(".xlsx"):
            filas = pd.read_excel(path, header=None, nrows=max_filas, dtype=str).fillna("").astype(str).agg(",".join, axis=1).tolist()
        else:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as fp:
                filas = [next(fp, "") for _ in range(max_filas)]
    except Exception as e:
        print(f"  ⚠️ {os.path.basename(path)}: no se pudo inspeccionar la cabecera ({e})")
        return None
    for i, fila in enumerate(filas):
        texto = _norm(fila)
        if sum(k in texto for k in claves) >= 3:
            return i
    return None

def pedir_fecha(etiqueta: str) -> str:
    while True:
        raw = input(f"  {etiqueta} (DD/MM/YYYY): ").strip()
        try:
            return datetime.strptime(raw, "%d/%m/%Y").strftime("%Y-%m-%d")
        except ValueError:
            print("  ❌ Formato inválido.")

# ─────────────────────────────────────────────
# MENÚS INTERACTIVOS DE CONSOLA
# ─────────────────────────────────────────────
def elegir_carteras(engine) -> tuple[list[int], list[int]]:
    separador("SELECCIONA CARTERA(S)")
    df_cart = pd.read_sql("""
        SELECT DISTINCT cartera.idCartera, cartera.nombre
        FROM cartera
        INNER JOIN campana ON campana.Cartera_id = cartera.idCartera
        WHERE cartera.idCartera IN (1, 19, 50)
        ORDER BY cartera.idCartera
    """, engine)

    mapa_cart = {str(i+1): row for i, row in df_cart.iterrows()}
    for k, row in mapa_cart.items():
        print(f"  {k}. [{row['idCartera']}] {row['nombre']}")
    
    while True:
        raw = input("\n  Elige cartera(s) separadas por coma: ").strip()
        indices = [x.strip() for x in raw.split(",")]
        validos = [mapa_cart[i] for i in indices if i in mapa_cart]
        if validos:
            cartera_ids = [r["idCartera"] for r in validos]
            break
        print("  ❌ Opción inválida.")

    separador("SELECCIONA CAMPAÑA(S)")
    placeholders = ",".join(str(c) for c in cartera_ids)
    
    # Mostrar dinámicamente el año actual y el anterior para no saturar la pantalla
    current_year = datetime.now().year
    
    df_camp = pd.read_sql(f"""
        SELECT DISTINCT campana.idCampana, campana.nombre, cartera.nombre AS cartera
        FROM campana
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        WHERE campana.Cartera_id IN ({placeholders}) AND campana.eliminado = 0
          AND (campana.nombre LIKE '%%{current_year}%%' OR campana.nombre LIKE '%%{current_year - 1}%%')
        ORDER BY campana.idCampana
    """, engine)

    mapa_camp = {str(i+1): row for i, row in df_camp.iterrows()}
    for k, row in mapa_camp.items():
        print(f"  {k}. [{row['idCampana']}] {row['nombre']}  ({row['cartera']})")
    print(f"  {len(mapa_camp)+1}. Todas (del listado)")

    while True:
        raw = input("\n  Elige campaña(s) separadas por coma: ").strip()
        indices = [x.strip() for x in raw.split(",")]
        if str(len(mapa_camp)+1) in indices:
            campana_ids = df_camp["idCampana"].tolist()
            nombres_campana = "Todas_Campanas"
            break
        validos = [mapa_camp[i] for i in indices if i in mapa_camp]
        if validos:
            campana_ids = [r["idCampana"] for r in validos]
            nombres_list = [str(r["nombre"]) for r in validos]
            nombres_campana = "_".join(nombres_list[:2]).replace(" ", "_")
            if len(nombres_list) > 2:
                nombres_campana += "_y_mas"
            break
        print("  ❌ Opción inválida.")

    return cartera_ids, campana_ids, nombres_campana

# ─────────────────────────────────────────────
# EXTRACCIÓN Y LECTURA
# ─────────────────────────────────────────────
def leer_archivos_carpeta(ruta_carpeta: str, canal: str, fecha_ini: str, fecha_fin: str) -> pd.DataFrame:
    separador(f"LEYENDO ARCHIVOS — {canal}")
    if not os.path.exists(ruta_carpeta):
        print(f"  ⚠️ Carpeta no encontrada: {ruta_carpeta}. Omitiendo {canal}...")
        return pd.DataFrame()
        
    archivos = []
    for root, dirs, files in os.walk(ruta_carpeta):
        dirs[:] = [d for d in dirs if d.lower() != "errores" and not d.startswith(".")]
        for f in files:
            if f.lower().endswith((".xlsx", ".csv")) and not f.startswith("~$"):
                archivos.append((os.path.join(root, f), f))
    if not archivos:
        print(f"  ⚠️ AVISO: {canal} no tiene archivos en la ruta leída: '{ruta_carpeta}'. Omitiendo...")
        return pd.DataFrame()

    fecha_inicio_dt = pd.to_datetime(fecha_ini)
    fecha_fin_dt = pd.to_datetime(fecha_fin) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)

    dataframes = []
    omitidos = []
    for path, archivo in archivos:

        saltar = 0
        if canal == "IVR":
            saltar = _fila_cabecera(path, canal)
            if saltar is None:
                print(f"  ❌ {archivo}: no se encontró la cabecera de IVR en las primeras 15 líneas. Archivo omitido.")
                omitidos.append(archivo)
                continue

        try:
            if archivo.lower().endswith(".xlsx"):
                df = pd.read_excel(path, skiprows=saltar, dtype=str)
            else:
                df = pd.read_csv(path, sep=None, engine='python', dtype=str, encoding='utf-8-sig', skiprows=saltar)
            
            # Arreglar archivos donde la primera fila está vacía y Pandas asigna 'Unnamed'
            if any(str(c).startswith('Unnamed') for c in df.columns) and len(df) > 0:
                df.columns = df.iloc[0].astype(str).str.strip().str.replace('"', '').str.replace("'", "")
                df = df.iloc[1:].reset_index(drop=True)

            # Normalizar nombres de columnas y filtrar solo lo necesario
            df_cols_norm = {_norm(c): c for c in df.columns}
            map_norm = {_norm(k): v for k, v in COLUMNAS_MAP[canal].items()}
            df = df.rename(columns={df_cols_norm.get(k): v for k, v in map_norm.items() if k in df_cols_norm})
            
            # Fallback robusto por si el archivo tiene nombres ligeramente diferentes
            if 'documento' not in df.columns:
                for col in df.columns:
                    if _norm(col) in ['doc', 'dni', 'documento', 'nro_doc', 'codigo_cliente']:
                        df = df.rename(columns={col: 'documento'})
                        break
            
            if 'telefono' not in df.columns:
                for col in df.columns:
                    if 'tel' in _norm(col) or _norm(col) in ['celular', 'numero_marcado']:
                        df = df.rename(columns={col: 'telefono'})
                        break
                        
            if 'codigo_resultado' not in df.columns:
                for col in df.columns:
                    if 'isup' in _norm(col) or 'isdn' in _norm(col) or _norm(col) == 'codigo_resultado':
                        df = df.rename(columns={col: 'codigo_resultado'})
                        break
            
            # Forzar código por defecto si no viene en el archivo (ej. PROVEEDOR_SMS2 -> 82 enviado)
            if "codigo_resultado" not in df.columns:
                df["codigo_resultado"] = "82" if canal in ["PROVEEDOR_SMS2", "PROVEEDOR_SMS1"] else ""
                
            # Validar que el archivo trae lo mínimo; si no, omitirlo con aviso (nunca en silencio)
            faltan = [c for c in REQUERIDAS.get(canal, []) if c not in df.columns]
            if faltan:
                print(f"  ❌ {archivo}: faltan columnas {faltan}. Archivo omitido.")
                omitidos.append(archivo)
                continue

            # EMAIL: el export del dashboard no trae fecha; la gestion va con la fecha inicio del menu.
            if canal == "EMAIL" and 'fecha_gestion' not in df.columns:
                df['fecha_gestion'] = fecha_inicio_dt.strftime('%d/%m/%Y')

            if 'fecha_gestion' in df.columns:
                df = df[df['fecha_gestion'].notna() & (df['fecha_gestion'].astype(str).str.strip() != '') & (df['fecha_gestion'].astype(str).str.lower() != 'nan')]
                
                # Filtro temprano de memoria por fechas
                fecha_temp = pd.to_datetime(df['fecha_gestion'], dayfirst=True, format='mixed', errors='coerce')
                df = df[(fecha_temp >= fecha_inicio_dt) & (fecha_temp <= fecha_fin_dt)].copy()
            
            # Filtro de negocio: Eliminar 'Llamada Fallida' y 'Contestada' en Predictivo
            if canal == "PREDICTIVO" and 'estado' in df.columns:
                estados_a_eliminar = ['llamada fallida', 'contestada']
                df = df[~df['estado'].astype(str).str.strip().str.lower().isin(estados_a_eliminar)].copy()
                
            if len(df) == 0:
                print(f"  ⚠️ {archivo}: Ignorado (0 filas coinciden con las fechas o están vacías)")
                continue
                
            dataframes.append(df)
            print(f"  ✅ {archivo}: {len(df)} filas (dentro del rango de fechas)")
        except Exception as e:
            print(f"  ⚠️ Error en {archivo}: {e}")
            omitidos.append(archivo)

    if omitidos:
        print(f"  ⚠️ {canal}: {len(omitidos)} archivo(s) omitido(s): {omitidos}")

    if not dataframes:
        print(f"  ⚠️ AVISO: {canal} no tiene registros en el rango [{fecha_ini} a {fecha_fin}] en la ruta leída: '{ruta_carpeta}'. Omitiendo...")
        return pd.DataFrame()

    df_final = pd.concat(dataframes, ignore_index=True)
    df_final['tipo_gestion'] = canal
    return df_final

def extraccion_bd_gestiones(engine, cartera_ids: list[int], fecha_ini: str, fecha_fin: str) -> pd.DataFrame:
    separador("EXTRAYENDO GESTIONES CALL DESDE BD")
    placeholders = ",".join(str(c) for c in cartera_ids)
    query = f"""
    SELECT
        deudor.documento               AS documento,
        telefono.numero                AS telefono,
        resultado.codigo               AS codigo_resultado,
        gestion.fecha_gestion          AS fecha_gestion,
        gestion.hora_inicio            AS hora_inicio,
        gestion.observaciones          AS observacion,
        obligacion.nrooperacion        AS nrooperacion,
        obligacion.operacion           AS id_cliente
    FROM gestion
    INNER JOIN campana         ON campana.idCampana              = gestion.Campana_id
    INNER JOIN deudor          ON deudor.idDeudor                = gestion.Deudor_id
    LEFT  JOIN telefono        ON telefono.idTelefono            = gestion.Telefono_id
    INNER JOIN resultado       ON resultado.idResultado          = gestion.Resultado_id
    LEFT  JOIN obligacion      ON obligacion.Deudor_id           = gestion.Deudor_id
                              AND obligacion.campana_id          = gestion.Campana_id
                              AND obligacion.eliminado = 0
                              AND obligacion.activo    = 1
    WHERE gestion.eliminado = 0
      AND gestion.tipogestion_id IN (1,3,10,13,8,14,15)
      AND gestion.fecha_gestion >= '{fecha_ini}'
      AND gestion.fecha_gestion <= '{fecha_fin}'
      AND campana.Cartera_id IN ({placeholders})
    ORDER BY gestion.fecha_gestion
    """
    df = pd.read_sql(query, engine)
    df['tipo_gestion'] = "GESTIONES_CALL"
    print(f"  ✅ {len(df)} gestiones extraídas")
    return df

# ─────────────────────────────────────────────
# EXTRACCIÓN DIRECTA — PROVEEDOR_SMS1 SMS (BD)
# ─────────────────────────────────────────────
def get_proveedor_sms1_bd(engine, campana_ids: list[int], fecha_ini: str, fecha_fin: str) -> pd.DataFrame:
    """Extrae gestiones SMS de PROVEEDOR_SMS1 directamente desde la tabla gest_sms."""
    separador("EXTRAYENDO PROVEEDOR_SMS1 SMS DESDE BD")
    placeholders = ",".join(str(c) for c in campana_ids)
    query = f"""
    SELECT
        Documento      AS documento,
        Telefono       AS telefono,
        fecha_registro AS fecha_gestion,
        Speech         AS observacion
    FROM gest_sms
    WHERE fecha_registro >= '{fecha_ini}'
      AND fecha_registro <= '{fecha_fin} 23:59:59'
      AND Campana_id IN ({placeholders})
    """
    df = pd.read_sql(query, engine)
    df['tipo_gestion'] = "PROVEEDOR_SMS1"
    df['codigo_resultado'] = '82'
    # Si Speech viene vacío, dejar texto genérico como fallback
    df['observacion'] = df['observacion'].fillna('Envio sms').replace('', 'Envio sms')
    print(f"  ✅ {len(df)} registros extraídos de gest_sms")
    return df


# ─────────────────────────────────────────────
# OBTENER OBLIGACIONES DE BD (Reemplazo del Excel)
# ─────────────────────────────────────────────
def get_obligaciones_bd(engine, campana_ids: list[int]) -> pd.DataFrame:
    """Extrae las obligaciones al vuelo para las campañas seleccionadas. Optimizado."""
    separador("CONECTANDO A BD — Extrayendo Obligaciones")
    print("  ⏳ Consultando la Base de Datos. Si la cartera (ej. Cartera_H) es muy grande, puede tardar unos segundos...")
    start = time.time()
    
    placeholders = ",".join(str(c) for c in campana_ids)
    query = f"""
    SELECT
        deudor.documento         AS Doc_Cartera,
        obligacion.nrooperacion  AS nrooperacion,
        obligacion.operacion     AS id_cliente
    FROM obligacion
    INNER JOIN deudor  ON deudor.idDeudor   = obligacion.Deudor_id
    WHERE obligacion.eliminado  = 0
      AND obligacion.activo     = 1
      AND obligacion.campana_id IN ({placeholders})
    GROUP BY deudor.documento, obligacion.nrooperacion, obligacion.operacion
    """
    df_ob = pd.read_sql(query, engine)
    df_ob["Doc_Cartera"] = clean_key(df_ob["Doc_Cartera"])
    
    end = time.time()
    print(f"  ✅ {len(df_ob)} obligaciones extraídas en {round(end - start, 2)} segundos.")
    return df_ob

def get_telefonos_titulares_bd(engine, campana_ids: list[int], documentos: list[str]) -> pd.DataFrame:
    """Extrae el teléfono titular principal SOLO de los documentos indicados
    (los que necesitan fallback: GESTIONES_CALL + Solicita Negociación con teléfono vacío)."""
    documentos = [str(d).strip() for d in documentos if str(d).strip() not in ('', 'nan', 'none', 'null')]
    if not documentos:
        return pd.DataFrame(columns=['documento', 'telefono_titular'])

    print(f"  ► Consultando teléfonos titulares SOLO para {len(documentos)} documento(s) de Solicita Negociación sin teléfono...")
    placeholders = ",".join(str(c) for c in campana_ids)
    docs_ph = ",".join("'" + d.replace("'", "") + "'" for d in documentos)
    query = f"""
    SELECT
        deudor.documento AS documento,
        MAX(telefono.numero) AS telefono_titular
    FROM telefono
    INNER JOIN deudor ON deudor.idDeudor = telefono.Deudor_id
    INNER JOIN obligacion ON obligacion.Deudor_id = telefono.Deudor_id
    WHERE obligacion.eliminado = 0
      AND obligacion.activo = 1
      AND obligacion.campana_id IN ({placeholders})
      AND telefono.tipoCtobusqueda IN ('0', '1')
      AND deudor.documento IN ({docs_ph})
    GROUP BY deudor.documento
    """
    df = pd.read_sql(query, engine)
    df["documento"] = clean_key(df["documento"])
    df["telefono_titular"] = clean_key(df["telefono_titular"])
    return df

def get_telefonos_bd(engine, campana_ids: list[int]) -> pd.DataFrame:
    """Extrae el tipo de contacto de los teléfonos desde la BD para la campaña."""
    print("  ⏳ Consultando teléfonos para mapear tipo de contacto...")
    start = time.time()
    placeholders = ",".join(str(c) for c in campana_ids)
    query = f"""
    SELECT DISTINCT
        telefono.numero AS telefono,
        telefono.tipoCtobusqueda
    FROM telefono
    INNER JOIN obligacion ON obligacion.Deudor_id = telefono.Deudor_id
    WHERE obligacion.eliminado = 0
      AND obligacion.activo = 1
      AND obligacion.campana_id IN ({placeholders})
    """
    df = pd.read_sql(query, engine)
    df["telefono"] = clean_key(df["telefono"])
    df = df.drop_duplicates(subset=["telefono"])
    
    def map_contacto(x):
        x = str(x).strip()
        if x in ['0', '1']: return 'Titular'
        if x == '2': return 'Rep. Legal'
        if x == '3': return 'Encargado de Pagos'
        if x == '4': return 'Cónyuge'
        if x == '5': return 'Aval/Garante'
        if x == '6': return 'Familiar'
        if x == '7': return 'Terceros'
        if x in ['None', 'nan', '']: return ''
        return 'Otros'
        
    df['CONTACTO_TEL'] = df['tipoCtobusqueda'].apply(map_contacto)
    end = time.time()
    print(f"  ✅ {len(df)} teléfonos mapeados en {round(end - start, 2)} segundos.")
    return df[['telefono', 'CONTACTO_TEL']]

# ─────────────────────────────────────────────
# FLUJO PRINCIPAL
# ─────────────────────────────────────────────
def main():
    engine = get_engine()

    separador("SELECCIONE PLATAFORMA A REPORTAR")
    for k, v in RUTAS_PLATAFORMAS.items():
        print(f"  {k}. {v['nombre']}")
    print(f"  {len(RUTAS_PLATAFORMAS)+1}. TODAS")
    
    while True:
        raw = input(f"\n  Opción (separadas por coma o {len(RUTAS_PLATAFORMAS)+1} para TODAS): ").strip()
        opciones = [x.strip() for x in raw.split(",")]
        
        if str(len(RUTAS_PLATAFORMAS)+1) in opciones:
            opciones_elegidas = list(RUTAS_PLATAFORMAS.keys())
            break
            
        validas = [opt for opt in opciones if opt in RUTAS_PLATAFORMAS]
        if validas:
            opciones_elegidas = validas
            break
        print("  ❌ Opción inválida.")

    cartera_ids, campana_ids, nombres_campana = elegir_carteras(engine)
    
    # Determinar formato según cartera (1 = Cartera_H, resto = Cartera_C/Cartera_R)
    formato_reporte = "CARTERA_H" if 1 in cartera_ids else "CARTERA_C"
    
    separador("RANGO DE FECHAS")
    fecha_ini = pedir_fecha("Fecha inicio")
    fecha_fin = pedir_fecha("Fecha fin   ")

    # 1. Obtener gestiones (BD o Archivos)
    dataframes_gestiones = []
    
    for opcion in opciones_elegidas:
        plataforma = RUTAS_PLATAFORMAS[opcion]
        canal = plataforma["nombre"]

        if canal == "GESTIONES_CALL":
            df_temp = extraccion_bd_gestiones(engine, cartera_ids, fecha_ini, fecha_fin)
        elif canal == "PROVEEDOR_SMS1":
            # Para Cartera_C, PROVEEDOR_SMS1 se extrae directo de BD (tabla gest_sms)
            df_temp = get_proveedor_sms1_bd(engine, campana_ids, fecha_ini, fecha_fin)
        else:
            df_temp = leer_archivos_carpeta(plataforma["ruta"], canal, fecha_ini, fecha_fin)

        if len(df_temp) > 0:
            dataframes_gestiones.append(df_temp)
        else:
            print(f"  ⚠️ No hay gestiones para {canal} en estas fechas/campañas.")

    if not dataframes_gestiones:
        print("\n  ❌ ERROR: No se encontró NINGUNA gestión en las plataformas seleccionadas.")
        return
        
    df_gest = pd.concat(dataframes_gestiones, ignore_index=True)

    if 'documento' not in df_gest.columns:
        print(f"\n  ❌ ERROR CRÍTICO: No se pudo identificar la columna de DNI/Documento en los archivos.")
        print(f"  Columnas detectadas en el archivo: {list(df_gest.columns)}")
        print("  Revisa que el archivo contenga alguna columna llamada 'DOC', 'DNI' o 'DOCUMENTO'.")
        return

    # Preparar llave en gestiones
    df_gest['__Key_Documento'] = clean_key(df_gest['documento'])
    df_gest['__Key_Codigo'] = clean_key(df_gest.get('codigo_resultado', pd.Series(dtype=str)))

    # 3. Obtener Obligaciones (DB en lugar de Excel local)
    df_ob = get_obligaciones_bd(engine, campana_ids)
    df_ob = df_ob.rename(columns={'nrooperacion': 'NROOPERACION', 'id_cliente': 'ID_CLIENTE'})
    # Eliminar duplicados si un cliente tiene múltiples, o se replicarán las filas (mantenemos 1 por doc para simplificar como el script original)
    df_ob_sub = df_ob.drop_duplicates(subset=['Doc_Cartera']) 

    # get_telefonos_bd (CONTACTO_TEL) permanece DESACTIVADO: cada columna ya se llena
    # con tablas predefinidas, esa lógica de contacto no es la adecuada.
    df_tel = pd.DataFrame(columns=['telefono', 'CONTACTO_TEL'])

    # Los teléfonos titulares NO se consultan aquí: se piden más abajo, en el fallback,
    # SOLO para los documentos de GESTIONES_CALL + Solicita Negociación que tengan el teléfono vacío.
    
    df_gest['telefono'] = clean_key(df_gest.get('telefono', pd.Series(dtype=str)))

    # 4. CRUCES
    separador("CRUZANDO DATOS...")
    df_merged = pd.merge(df_gest, df_ob_sub, left_on='__Key_Documento', right_on='Doc_Cartera', how='inner')
    df_merged = pd.merge(df_merged, df_tel, on='telefono', how='left')

    # 5. CONSTRUCCIÓN FINAL (Formato estricto)
    df_final = pd.DataFrame()
    df_final['DNI'] = df_merged['documento']
    df_final['TIPO_GESTION'] = df_merged['tipo_gestion']
    df_final['ACCION'] = ''
    df_final['REACCION'] = ''
    
    df_final['CONTACTO'] = df_merged.get('CONTACTO_TEL', pd.Series(dtype=str)).fillna('')
    
    df_final['CODUSU'] = 'EST_EMPRESA'
    
    # Reglas personalizadas para PREDICTIVO e IVR
    mask_saliente = df_final['TIPO_GESTION'].isin(['PREDICTIVO', 'IVR'])
    if mask_saliente.any():
        df_final.loc[mask_saliente, 'ACCION'] = 'Llamada Saliente'
        if 'estado' in df_merged.columns:
            # El estado crudo (ej. 'Buzon de Voz', 'Llamada contestada') NO existe en el
            # catálogo oficial. Se traduce vía MAPEO_ESTADO_REACCION usando el estado normalizado.
            # Interceptamos "revisar_numero" para que agrupe todas las variaciones (ej. revisar numero:1543).
            estados_norm = df_merged.loc[mask_saliente, 'estado'].apply(
                lambda x: "revisar_numero" if _norm(x).startswith("revisar_numero") else _norm(x)
            )

            if formato_reporte == "CARTERA_C":
                dict_estado = MAPEO_ESTADO_REACCION_CARTERA_C
                def_contacto = "No contacto"
            else:
                dict_estado = MAPEO_ESTADO_REACCION
                def_contacto = "Ninguno"

            def map_estado_reaccion(est_norm, crudo):
                return dict_estado.get(est_norm, (str(crudo).strip(), def_contacto))[0]
            def map_estado_contacto(est_norm):
                return dict_estado.get(est_norm, ("", def_contacto))[1]

            df_final.loc[mask_saliente, 'REACCION'] = [
                map_estado_reaccion(en, cr)
                for en, cr in zip(estados_norm, df_merged.loc[mask_saliente, 'estado'])
            ]
            df_final.loc[mask_saliente, 'CONTACTO'] = [
                map_estado_contacto(en) for en in estados_norm
            ]

    # Reglas personalizadas para PROVEEDOR_SMS2 y PROVEEDOR_SMS1
    mask_sms = df_final['TIPO_GESTION'].isin(['PROVEEDOR_SMS2', 'PROVEEDOR_SMS1'])
    if mask_sms.any():
        df_final.loc[mask_sms, 'ACCION'] = 'SMS'
        df_final.loc[mask_sms, 'REACCION'] = 'Enviado'

    # Reglas personalizadas para EMAIL (envio masivo de correos)
    mask_email = df_final['TIPO_GESTION'] == 'EMAIL'
    if mask_email.any():
        df_final.loc[mask_email, 'ACCION'] = 'Correo Web'
        df_final.loc[mask_email, 'REACCION'] = 'Enviado'

    # Reglas personalizadas para GESTIONES_CALL
    mask_call = df_final['TIPO_GESTION'] == 'GESTIONES_CALL'
    if mask_call.any():
        if formato_reporte == "CARTERA_C":
            dict_mapeo = MAPEO_CODIGO_CALL_CARTERA_C
        elif formato_reporte == "CARTERA_H":
            dict_mapeo = MAPEO_CODIGO_CALL_CARTERA_H
        else:
            dict_mapeo = MAPEO_CODIGO_CALL_GENERAL

        def map_accion(cod):
            return dict_mapeo.get(str(cod).strip(), ("", "", ""))[0]
        def map_reaccion(cod):
            return dict_mapeo.get(str(cod).strip(), ("", "", ""))[1]
        def map_contacto(cod):
            return dict_mapeo.get(str(cod).strip(), ("", "", ""))[2]

        codigos_call = df_merged.loc[mask_call, '__Key_Codigo']
        df_final.loc[mask_call, 'ACCION']   = codigos_call.apply(map_accion)
        df_final.loc[mask_call, 'REACCION'] = codigos_call.apply(map_reaccion)

        # Mapear contactos desde tipificacion
        contactos_tipif = codigos_call.apply(map_contacto)
        mask_con_contacto_tipif = mask_call & (contactos_tipif != "")
        df_final.loc[mask_con_contacto_tipif, 'CONTACTO'] = contactos_tipif[mask_con_contacto_tipif]

    # Para GESTIONES_CALL: nrooperacion e id_cliente ya vienen de la query rica (df_merged).
    # Para otros canales: viene del cruce con get_obligaciones_bd (NROOPERACION, ID_CLIENTE).
    
    if 'nrooperacion' in df_merged.columns:
        nro = df_merged['nrooperacion'].fillna('').astype(str).str.replace(r'\.0$', '', regex=True)
        df_final.loc[df_final['TIPO_GESTION'] == 'GESTIONES_CALL', 'OPERACION'] = nro[df_final['TIPO_GESTION'] == 'GESTIONES_CALL'].values
        if 'id_cliente' in df_merged.columns:
            df_final.loc[df_final['TIPO_GESTION'] == 'GESTIONES_CALL', '__ID_CLIENTE'] = df_merged['id_cliente'][df_final['TIPO_GESTION'] == 'GESTIONES_CALL'].values
            
    if 'NROOPERACION' in df_merged.columns:
        nro_ob = df_merged['NROOPERACION'].fillna('').astype(str).str.replace(r'\.0$', '', regex=True)
        mask_otros = df_final['TIPO_GESTION'] != 'GESTIONES_CALL'
        df_final.loc[mask_otros, 'OPERACION'] = nro_ob[mask_otros].values
        if 'ID_CLIENTE' in df_merged.columns:
            df_final.loc[mask_otros, '__ID_CLIENTE'] = df_merged['ID_CLIENTE'][mask_otros].values

    # ── PARCHE TEMPORAL: Reemplazar '_' por '-' en nrooperacion ──
    if 'OPERACION' in df_final.columns:
        df_final['OPERACION'] = df_final['OPERACION'].astype(str).str.replace('_', '-')

    # ── MAPEO DE CODIGO DE CREDITO (Solo Cartera_C) ──
    # [DESACTIVADO] Se usaba un CSV para cruzar el crédito, pero ahora usamos directamente el nrooperacion de la BD.
    # Si se requiere reactivar en el futuro, descomentar el bloque inferior.
    # if formato_reporte == "CARTERA_C" and '__ID_CLIENTE' in df_final.columns:
    #     ruta_csv_creditos = os.path.join(_DATA_ROOT, r"Reportes_HT\Creditos_202604_Empresa.csv")
    #     try:
    #         # Leer el CSV asegurando formato string
    #         df_creditos = pd.read_csv(ruta_csv_creditos, sep=';', dtype=str)
    #         if len(df_creditos.columns) == 1:
    #             df_creditos = pd.read_csv(ruta_csv_creditos, sep=',', dtype=str)
    #             
    #         # Limpiar la columna Credito quitando la comilla simple inicial
    #         df_creditos['Credito'] = df_creditos['Credito'].astype(str).str.lstrip("'")
    #         
    #         # Crear diccionario IDCliente -> Credito
    #         map_creditos = df_creditos.set_index('IDCliente')['Credito'].to_dict()
    #         
    #         # Limpiar __ID_CLIENTE: quitar el ".0" al final
    #         id_cli_series = df_final['__ID_CLIENTE'].fillna('').astype(str).str.replace(r'\.0$', '', regex=True)
    #         
    #         # Mapear los ID_CLIENTE a sus respectivos Creditos. Si no encuentra, regresa al NROOPERACION original.
    #         # (Si sale con el sufijo _, indicará visualmente que falló el cruce con el CSV)
    #         df_final['OPERACION'] = id_cli_series.map(map_creditos).fillna(df_final['OPERACION'])
    #         
    #         # ── AUDITORÍA DE FALTANTES ──
    #         # Las que fallaron en cruzar mantendrán el valor original, que suele tener un '_' (ej. 3505119_219)
    #         mask_vacios = ~id_cli_series.isin(map_creditos.keys()) & (id_cli_series != '')
    #         if mask_vacios.any():
    #             faltantes_unicos = df_final.loc[mask_vacios, '__ID_CLIENTE'].unique()
    #             separador(f"⚠️ ATENCIÓN: {mask_vacios.sum()} gestiones NO cruzaron con el CSV de Créditos")
    #             print(f"  Se conservará el NROOPERACION original (con sufijo) para estos registros.")
    #             print(f"  IDs de Cliente (operacion) no encontrados en el CSV (muestras): {list(faltantes_unicos)[:15]}")
    #         else:
    #             print("  ✅ Todos los clientes de las gestiones cruzaron exitosamente con el CSV de créditos.")
    #             
    #     except Exception as e:
    #         print(f"  ⚠️ Error al cruzar con Creditos_202604_Empresa.csv: {e}")
            
    # Borrar columna auxiliar
    if '__ID_CLIENTE' in df_final.columns:
        df_final = df_final.drop(columns=['__ID_CLIENTE'])
    dt_gestion = pd.to_datetime(df_merged['fecha_gestion'], dayfirst=True, format='mixed', errors='coerce')
    df_final['FECHA_GESTION'] = dt_gestion.dt.strftime('%d/%m/%Y')

    # Hora: para GESTIONES_CALL usar hora_inicio de BD (más precisa); resto del datetime
    if 'hora_inicio' in df_merged.columns:
        def _hora_str(row):
            hi = row.get('hora_inicio')
            if pd.notna(hi) and hi != '':
                try:
                    return (datetime.min + hi).strftime('%H:%M:%S')
                except Exception:
                    return str(hi)
            return dt_gestion.iloc[row.name].strftime('%H:%M:%S') if pd.notna(dt_gestion.iloc[row.name]) else '00:00:00'
        df_final['__HORA_GESTION'] = df_merged.apply(_hora_str, axis=1)
    else:
        df_final['__HORA_GESTION'] = dt_gestion.dt.strftime('%H:%M:%S').fillna('00:00:00')

    df_final['FECHA_CITA'] = ''
    df_final['TELEFONO'] = df_merged.get('telefono', '').copy()
    
    # ── FALLBACK DE TELÉFONO — CASO ÚNICO ──
    # Solo para GESTIONES_CALL con REACCION 'Solicita Negociación' donde el TELEFONO viene
    # vacío. (Antes este término era 'Negociación'; al alinearlo al catálogo oficial pasó a
    # 'Solicita Negociación', por eso el filtro debe usar el nuevo nombre o el fallback no
    # encuentra nada y esas gestiones quedan sin teléfono.)
    # En esas gestiones no hay Telefono_id asociado, así que se usa el teléfono titular
    # (Contacto directo) del deudor. NO se modifica ninguna otra columna (CONTACTO ya viene
    # de la tabla predefinida).
    tel_norm = df_final['TELEFONO'].astype(str).str.strip().str.lower()
    mask_negociacion_sin_tel = (
        (df_final['TIPO_GESTION'] == 'GESTIONES_CALL')
        & (df_final['REACCION'].isin(['Solicita Negociación', 'Negociación']))
        & (tel_norm.isin(['', 'nan', 'none', 'null']))
    )
    if mask_negociacion_sin_tel.any():
        # Solo aquí se consulta la BD, y SOLO para estos documentos puntuales.
        docs_fallback = clean_key(df_final.loc[mask_negociacion_sin_tel, 'DNI']).unique().tolist()
        df_titulares = get_telefonos_titulares_bd(engine, campana_ids, docs_fallback)
        if not df_titulares.empty:
            mapper_tel = df_titulares.set_index('documento')['telefono_titular']
            dni_key = clean_key(df_final.loc[mask_negociacion_sin_tel, 'DNI'])
            df_final.loc[mask_negociacion_sin_tel, 'TELEFONO'] = dni_key.map(mapper_tel).fillna('')

    # Limpieza: cualquier TELEFONO residual tipo 'nan'/'none'/'null' queda como vacío
    # (no debe escribirse texto basura en el Excel).
    df_final['TELEFONO'] = df_final['TELEFONO'].astype(str).str.strip()
    df_final.loc[df_final['TELEFONO'].str.lower().isin(['nan', 'none', 'null']), 'TELEFONO'] = ''

    df_final['DIRECCION'] = ''
    df_final['VOBSERVACION'] = df_merged.get('observacion', '')
    if (df_final['TIPO_GESTION'] == 'EMAIL').any():
        df_final.loc[df_final['TIPO_GESTION'] == 'EMAIL', 'VOBSERVACION'] = 'Envio correo'

    # VOBSERVACION no puede ir vacío para PREDICTIVO/IVR. Se llena con el estado
    # crudo original (ej. 'Buzon de Voz', 'Llamada contestada'), NO con la REACCION
    # oficial mapeada, para conservar la descripción real de la gestión.
    #
    # Algunos estados crudos pueden malinterpretarse al ponerse junto a la REACCION oficial
    # (ej. estado 'Llamada contestada' con REACCION 'No Contestan'). Para esos casos se usa
    # MAPEO_OBSERVACION_ACLARADA, que reescribe la observación a un texto más explícito.
    # La clave es el estado NORMALIZADO con _norm(). Si un estado no está aquí, se deja crudo.
    if formato_reporte == "CARTERA_C":
        MAPEO_OBSERVACION_ACLARADA = {
            "llamada_contestada": "IVR contestado. Cliente no marcó opción 1, sin derivación a asesor.",
        }
    else:
        MAPEO_OBSERVACION_ACLARADA = {
            "llamada_contestada": "Llamada contestada (Robotizada, sin reingreso al asesor)",
        }
    mask_pred_ivr = df_final['TIPO_GESTION'].isin(['PREDICTIVO', 'IVR'])
    if mask_pred_ivr.any():
        if 'estado' in df_merged.columns:
            estados_crudos = df_merged.loc[mask_pred_ivr, 'estado'].astype(str).str.strip()
            df_final.loc[mask_pred_ivr, 'VOBSERVACION'] = [
                MAPEO_OBSERVACION_ACLARADA.get(_norm(e), e) for e in estados_crudos
            ]
        else:
            df_final.loc[mask_pred_ivr, 'VOBSERVACION'] = df_final.loc[mask_pred_ivr, 'REACCION']

    df_final = df_final.fillna('')

    # ── VALIDACIÓN CONTRA CATÁLOGO OFICIAL ──
    if formato_reporte == "CARTERA_H":
        # Marca cualquier combo (ACCION, REACCION, CONTACTO) que NO esté en COMBOS_OFICIALES.
        combos = list(zip(df_final['ACCION'], df_final['REACCION'], df_final['CONTACTO']))
        df_final['_REVISAR'] = ['' if c in COMBOS_OFICIALES else 'REVISAR' for c in combos]
        n_revisar = (df_final['_REVISAR'] == 'REVISAR').sum()
        if n_revisar > 0:
            separador("⚠️ COMBOS NO OFICIALES DETECTADOS")
            no_ok = df_final[df_final['_REVISAR'] == 'REVISAR']
            resumen = no_ok.groupby(['ACCION', 'REACCION', 'CONTACTO']).size().reset_index(name='n')
            for _, r in resumen.iterrows():
                print(f"  • [{r['n']:>4}] {r['ACCION']} | {r['REACCION']} | {r['CONTACTO']}")
            print(f"\n  Total filas marcadas en columna '_REVISAR': {n_revisar}")
        else:
            print("\n  ✅ Todos los combos coinciden con el catálogo oficial.")

    # ── ADAPTACIÓN DE FORMATO ──
    if formato_reporte == "CARTERA_C":
        # ── Tipo_Documento: derivado por longitud del documento ──
        def _tipo_doc(doc):
            d = str(doc).strip()
            if len(d) == 11: return 'RUC'
            if len(d) == 8:  return 'DNI'
            if len(d) == 9:  return 'CE'
            return 'PA'

        # ── Canal: mapear canales internos a los permitidos por Cartera_C ──
        CANAL_MAP_CARTERA_C = {
            'Reportar Visita':        'Llamada Saliente',
            'Correo Web':             'Email',
            'Envío WhatsApp':         'WhatsApp',
            'Envío Sms':             'SMS',
            'Busqueda De Información': 'Llamada Saliente',
            'SMS':                    'SMS',
        }

        # ── Resultado/Parentesco para PROVEEDOR_SMS2 y PROVEEDOR_SMS1 (SMS masivo) ──
        mask_sms_ref = df_final['TIPO_GESTION'].isin(['PROVEEDOR_SMS2', 'PROVEEDOR_SMS1', 'EMAIL'])

        df_ref = pd.DataFrame()
        df_ref['Tipo_Documento']      = df_final['DNI'].apply(_tipo_doc)
        df_ref['Documento_Cliente']   = df_final['DNI'].astype(str).str.strip()
        df_ref['Codigo_Credito']      = df_final['OPERACION'].astype(str).str.strip()
        # Fecha en formato AA/MM/DD (2 dígitos de año)
        df_ref['Fecha_Gestion']       = pd.to_datetime(
            df_final['FECHA_GESTION'], format='%d/%m/%Y', errors='coerce'
        ).dt.strftime('%y/%m/%d')
        df_ref['Hora_Inicio']         = df_final['__HORA_GESTION']
        df_ref['Hora_Fin']            = df_final['__HORA_GESTION']
        # Canal
        df_ref['Canal'] = df_final['ACCION'].map(
            lambda x: CANAL_MAP_CARTERA_C.get(x, x) if x else 'Llamada Saliente'
        )
        # Resultado_Interaccion y Parentesco
        df_ref['Resultado_Interaccion'] = df_final['REACCION']
        df_ref['Parentesco']            = df_final['CONTACTO']
        # SMS masivo -> sin resultado de contacto directo
        df_ref.loc[mask_sms_ref, 'Resultado_Interaccion'] = 'No Contesta'
        df_ref.loc[mask_sms_ref, 'Parentesco']            = 'Bandeja de entrada'
        df_ref['Numero']      = df_final['TELEFONO']
        df_ref['Correo']      = ''
        if 'correo' in df_merged.columns:
            correo = df_merged['correo'].fillna('').astype(str).str.strip().values
            mask_email_ref = (df_final['TIPO_GESTION'] == 'EMAIL').values
            df_ref.loc[mask_email_ref, 'Correo'] = correo[mask_email_ref]
        df_ref['Observacion'] = df_final['VOBSERVACION']
        df_final = df_ref
    else:
        if '__HORA_GESTION' in df_final.columns:
            df_final = df_final.drop(columns=['__HORA_GESTION'])

    # 6. EXPORTAR
    separador("EXPORTANDO EXCEL")
    os.makedirs(RUTA_SALIDA_DEFECTO, exist_ok=True)

    import re
    nombres_campana_safe = re.sub(r'[\\/*?:"<>|]', "", nombres_campana)

    fecha_ini_str = datetime.strptime(fecha_ini, "%Y-%m-%d").strftime("%d%m%Y")
    fecha_fin_str = datetime.strptime(fecha_fin, "%Y-%m-%d").strftime("%d%m%Y")

    if fecha_ini_str == fecha_fin_str:
        rango_fechas = fecha_ini_str
    else:
        rango_fechas = f"{fecha_ini_str}_al_{fecha_fin_str}"

    prefijo = "Reportes_Gestiones" if formato_reporte == "CARTERA_H" else "Cartera_C_Gestiones"

    try:
        LIMITE_CARTERA_C = 10_000

        if formato_reporte == "CARTERA_C" and len(df_final) > LIMITE_CARTERA_C:
            # Dividir en archivos de máximo 10,000 filas
            total = len(df_final)
            n_partes = (total + LIMITE_CARTERA_C - 1) // LIMITE_CARTERA_C
            separador(f"⚠️  {total:,} gestiones → se dividirán en {n_partes} archivos (límite: {LIMITE_CARTERA_C:,} por carga)")
            for i in range(n_partes):
                chunk = df_final.iloc[i * LIMITE_CARTERA_C : (i + 1) * LIMITE_CARTERA_C]
                nombre_archivo = f"{prefijo}_{rango_fechas}_{nombres_campana_safe}_parte{i+1}de{n_partes}.xlsx"
                output_path = os.path.join(RUTA_SALIDA_DEFECTO, nombre_archivo)
                chunk.to_excel(output_path, index=False)
                print(f"  ✅ Parte {i+1}/{n_partes} → {len(chunk):,} filas → {output_path}")
            print(f"\n  🎉 ¡Listo! {n_partes} archivos generados en:\n  {RUTA_SALIDA_DEFECTO}")
        else:
            nombre_archivo = f"{prefijo}_{rango_fechas}_{nombres_campana_safe}.xlsx"
            output_path = os.path.join(RUTA_SALIDA_DEFECTO, nombre_archivo)
            df_final.to_excel(output_path, index=False)
            print(f"  🎉 ¡Éxito! Archivo guardado correctamente en:\n  {output_path}")
    except Exception as e:
        print(f"  ❌ Error al guardar el archivo: {e}")

if __name__ == "__main__":
    main()