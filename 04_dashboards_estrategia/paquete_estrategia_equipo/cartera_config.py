# =============================================================================
# cartera_config.py
# Configuracion por cartera para el Motor de Priorizacion (08).
# Mismo codigo, distintas features/segmentos por cartera.
# =============================================================================
import os
import re
from datetime import datetime
from db_config import get_data_root

# Carga el .env junto a este script. db_config (importado arriba) ya lo cargo y MANDA sobre las variables de
# Windows; las rutas EMPRESA_DATA_ROOT y EMPRESA_DIR_* solo salen de ese .env (TAREA-077 ronda 2). Esto no cambia nada.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

# Ruta del .env (EMPRESA_DATA_ROOT) o, si no esta, RUTA_DATOS de db_config (C:\EMPRESA_EQUIPO).
DATA_ROOT = get_data_root()

# --- Catalogo unico de carteras -------------------------------------------
# Fuente UNICA de nombres y carpetas. La usan master_strategy.py (carpeta de
# salida), run_pipeline.py (menu) y CARTERAS de abajo (carpeta que lee el
# scoring). Si renombras una cartera o su carpeta, cambialo SOLO aqui.
#   bd     : "crm_sistema" -> corre master_strategy.py (+ scoring si esta en CARTERAS)
#            "cartera_g"  -> corre script propio contra la BD de Cartera_G (DB_NAME_CARTERA_G)
#   menu   : False = no aparece en el menu de run_pipeline.py
CATALOGO_CARTERAS = {
    1:  {"nombre": "Cartera_H",     "carpeta": "CARTERA_H",    "bd": "crm_sistema"},
    19: {"nombre": "Cartera_R",    "carpeta": "Cartera_R",   "bd": "crm_sistema",
         "env": "EMPRESA_DIR_CARTERA_C"},   # nombre de variable que ya usa el .env de OneDrive
    39: {"nombre": "Cartera_O",  "carpeta": "Cartera_O",  "bd": "crm_sistema"},
    44: {"nombre": "CARTERA_B-Activa",  "carpeta": "CARTERA_B_ACTIVA", "bd": "crm_sistema"},
    50: {"nombre": "CARTERA_B-Castigo", "carpeta": "CARTERA_B",        "bd": "crm_sistema"},
    57: {"nombre": "Cartera_A",  "carpeta": "CARTERA_A",     "bd": "crm_sistema"},
    # Cartera_G dentro de bd_crm (antiguo). Fuera del menu: Cartera_G ahora se
    # procesa desde su propia BD con CARTERA_G_BD (abajo).
    31: {"nombre": "Cartera_G",      "carpeta": "CARTERA_G",     "bd": "crm_sistema", "menu": False},
}

# --- Carteras que usan la base de teléfonos de Analista (TAREA-075, Analista 2026-11-04) ------------------
# Solo Cartera_C/Cartera_R (19) es grande (millones de teléfonos, ~30 min si se baja completa). Su base la
# arma y la publica Analista cada noche en una carpeta compartida de SOLO LECTURA (EMPRESA_DIR_BASE_TELEFONOS en el .env).
# Las demás carteras son chicas: telefonos1.py baja sus teléfonos directo de la BD en cada corrida y no guarda
# ninguna base. Si algún día otra cartera crece y Analista publica también su base, se agrega aquí y en ningún otro lado.
CARTERAS_CON_BASE = {19}

# Las carpetas de Analista (BD_HISTORICO_*) son la foto del día de la corrida nocturna. Esta versión NUNCA escribe ahí:
# si una ruta del .env apunta a una de ellas, el script se detiene (TAREA-075).
PREFIJO_CARPETAS_Analista = "BD_HISTORICO_"


def _no_es_carpeta_Analista(ruta: str, origen: str) -> str:
    partes = str(ruta).replace("\\", "/").split("/")   # vale para rutas de Windows y de Linux
    if any(p.upper().startswith(PREFIJO_CARPETAS_Analista) for p in partes if p):
        raise FileNotFoundError(
            f"[Error] {origen} apunta a una carpeta de Analista ({PREFIJO_CARPETAS_Analista}*): '{ruta}'. "
            f"Esa es la foto del día de la corrida nocturna y esta versión no escribe ahí. "
            f"Pon en el .env tu carpeta propia (EMPRESA_DATA_ROOT, p. ej. C:\\EMPRESA_EQUIPO).")
    return ruta


# Cartera_G en su propia BD (bd_cartera_g). La clave "CARTERA_G" no choca con los IDs numericos.
CARTERA_G_BD = {"nombre": "Cartera_G", "carpeta": "CARTERA_G", "bd": "cartera_g",
             "script": "Cartera_G_telefonos_2.py"}


# --- Carpetas en OneDrive --------------------------------------------------
# Por defecto cada cartera vive en DATA_ROOT\<carpeta>. Si en OneDrive una cartera
# esta en otro lado (p. ej. una carpeta compartida por otra persona), se apunta
# en el .env con EMPRESA_DIR_<CARPETA>, por ejemplo:
#     EMPRESA_DIR_CARTERA_B=%OneDriveCommercial%\Cobranza\CARTERA_B
#     EMPRESA_DIR_CARTERA_C=...        (cartera 19, ver "env" en el catalogo)
#     EMPRESA_DIR_CARTERA_G=...
# Una ruta en el .env que no existe es un error (mejor parar que escribir en una
# carpeta local que nadie mas ve).
CARPETA_DIARIA = "ESTRATEGIA_DIARIA"


def _variable_carpeta(carpeta: str) -> str:
    return "EMPRESA_DIR_" + re.sub(r"[^A-Z0-9]+", "_", carpeta.upper()).strip("_")


def _carpeta_con_override(carpeta: str, extra_env: str = None) -> str:
    for var in filter(None, (extra_env, _variable_carpeta(carpeta))):
        val = (os.environ.get(var) or "").strip()
        if val:
            ruta = os.path.normpath(os.path.expanduser(os.path.expandvars(val.strip('"'))))
            if not os.path.isdir(ruta):
                raise FileNotFoundError(
                    f"[Error] La ruta configurada en {var} no existe: '{ruta}'. "
                    f"Verifica la variable en .env o que OneDrive tenga esa carpeta sincronizada."
                )
            return _no_es_carpeta_Analista(ruta, var)
    return _no_es_carpeta_Analista(os.path.join(DATA_ROOT, carpeta), "EMPRESA_DATA_ROOT")


def carpeta_cartera(cid) -> str:
    """Ruta completa de la carpeta de una cartera del catalogo (respeta EMPRESA_DIR_*)."""
    info = CATALOGO_CARTERAS[int(cid)]
    return _carpeta_con_override(info["carpeta"], info.get("env"))


def carpeta_estrategia_del_dia(ruta_base: str, etiqueta: str, fecha: datetime = None) -> str:
    """<cartera>/ESTRATEGIA_DIARIA/AAAA-MM/Estrategia DD-MM (<etiqueta>).

    ESTRATEGIA_DIARIA tiene que existir: en OneDrive suele ser una carpeta
    compartida; si falta es porque no esta sincronizada, y crearla aqui dejaria
    los archivos en una carpeta local que el equipo no ve. La del mes y la del
    dia si se crean. Devuelve la ruta (ya creada)."""
    fecha = fecha or datetime.now()
    if not os.path.isdir(ruta_base):
        raise FileNotFoundError(f"La carpeta de la cartera no existe: '{ruta_base}'.")
    diaria = os.path.join(ruta_base, CARPETA_DIARIA)
    if not os.path.isdir(diaria):
        raise FileNotFoundError(
            f"No existe la carpeta '{CARPETA_DIARIA}' en '{ruta_base}'. "
            f"Creala (o sincronizala en OneDrive) y vuelve a correr.")
    ruta = os.path.join(diaria, f"{fecha:%Y-%m}", f"Estrategia {fecha:%d-%m} ({etiqueta})")
    os.makedirs(ruta, exist_ok=True)
    return ruta


# --- Campaña de Cartera_G ------------------------------------------------------
_CARTERA_G_CAMPANA = None   # se consulta una sola vez por ejecucion


def cartera_g_campana_id() -> int:
    """Campaña de Cartera_G (bd_cartera_g): la ACTIVA (activo = 1, eliminado = 0).

    Antes salia de CARTERA_G_CAMPANA_ID en el .env (25 por defecto) y habia que
    cambiarla a mano cada mes; si no se cambiaba, se seguia sacando la campaña
    vieja sin ningun aviso. Ahora:
      - una sola campaña activa -> esa (lo normal).
      - varias activas          -> la mas reciente (fecha_inicio, idCampana), con aviso.
      - CARTERA_G_CAMPANA_ID en el .env solo elige entre las ACTIVAS (p. ej. si hay
        dos). Si apunta a una que ya no esta activa se ignora, con aviso.
      - sin conexion a la BD    -> CARTERA_G_CAMPANA_ID si esta; si no, error claro.
    """
    global _CARTERA_G_CAMPANA
    if _CARTERA_G_CAMPANA is not None:
        return _CARTERA_G_CAMPANA
    forzada = (os.getenv("CARTERA_G_CAMPANA_ID") or "").strip()
    try:
        import pandas as pd
        from db_config import get_engine_cartera_g
        activas = pd.read_sql(
            "SELECT idCampana, nombre, fecha_inicio FROM campana "
            "WHERE activo = 1 AND eliminado = 0 "
            "ORDER BY fecha_inicio DESC, idCampana DESC", get_engine_cartera_g())
    except Exception as e:
        if forzada.isdigit():
            print(f"⚠️ Cartera_G: no se pudo consultar la campaña activa ({e}). "
                  f"Se usa CARTERA_G_CAMPANA_ID={forzada} del .env.")
            _CARTERA_G_CAMPANA = int(forzada)
            return _CARTERA_G_CAMPANA
        raise RuntimeError(f"No se pudo consultar la campaña activa de Cartera_G: {e}") from e

    ids = [int(x) for x in activas["idCampana"]]
    if not ids:
        raise RuntimeError("Cartera_G no tiene ninguna campaña activa (activo = 1, eliminado = 0).")
    elegida = ids[0]
    if forzada:
        if forzada.isdigit() and int(forzada) in ids:
            elegida = int(forzada)
        else:
            print(f"⚠️ Cartera_G: CARTERA_G_CAMPANA_ID={forzada} del .env no es una campaña activa; "
                  f"se usa la activa ({elegida}). Borra esa línea del .env.")
    if len(ids) > 1:
        detalle = ", ".join(f"{r.idCampana} ({r.nombre})" for r in activas.itertuples())
        print(f"⚠️ Cartera_G tiene {len(ids)} campañas activas: {detalle}. Se usa la {elegida}.")
    _CARTERA_G_CAMPANA = elegida
    return _CARTERA_G_CAMPANA


def es_cartera_g(clave) -> bool:
    return str(clave).strip().upper() == "CARTERA_G"


def carpeta_cartera_g() -> str:
    """Carpeta de Cartera_G (BD propia). Respeta EMPRESA_DIR_CARTERA_G."""
    return _carpeta_con_override(CARTERA_G_BD["carpeta"])


# --- Codigos de tipificacion ---
# Contacto humano efectivo (hablamos con alguien): 1111-1130
CONTACTO_EFECTIVO = set(range(1111, 1131))
# Intencion real de pago. ⚠️ SIN CONSUMIDORES A PROPOSITO: ningun script lo lee
# (verificado con grep, 2026-08-10). Se conserva como referencia del negocio; el
# target de pago sale de Pagos.csv, no de codigos. No lo borres pensando que es
# codigo muerto, y no lo conectes sin leer reviews/TAREA-027.md primero.
POSITIVOS_PAGO = {1111, 1112, 1113, 1115, 1116}
FALLECIDO = 1128

# --- Features comunes a TODAS las carteras (numericas) ---
NUM_COMUNES = [
    "TotalCapital", "TotalDeuda", "Sueldo", "Edad", "monto_campania",
    "Ratio_Deuda_Sueldo", "Dias_Desde_Castigo", "Dias_Desde_Compra",
]
# Features comunes categoricas (se hace one-hot)
CAT_COMUNES = ["producto", "Tipo_InicioGestion", "plan_regulador", "Segmento"]

# --- Config especifica por cartera ---
CARTERAS = {
    "CARTERA_B": {
        "dir": carpeta_cartera(50),
        "tiene_tratamiento": True,
        "cat_extra": [],
        "id_cartera": "50", "cartera_kw": "cartera_b - castigo",
        # OJO: los IDs de segmento cambian por mes. Junio=2020/2021/2022, Mayo=1996/1997/1998.
        # (confirma con tu tabla de segmentos que el orden Convenio/CPP1/CPP_M2 sea correcto)
        "segmento_map": {"2020": "Convenio", "2021": "CPP1", "2022": "CPP_M2",
                         "1996": "Convenio", "1997": "CPP1", "1998": "CPP_M2"},
    },
    "CARTERA_B_ACTIVA": {
        "dir": carpeta_cartera(44),
        "tiene_tratamiento": False,
        "cat_extra": [],
        "id_cartera": "44", "cartera_kw": "cartera_b - activa",
        "segmento_map": {},
        # ── FUERA DEL MOTOR (00_motor_priorizacion.py) ──────────────────────
        # No es una cartera de castigo: son deudores que sí pagan. Crm_Sistema NO
        # registra pagos de esta cartera (aún está implementando cómo hacerlo),
        # así que Pagos.csv viene vacío SIEMPRE, por diseño y no por un hueco.
        # Con y_pago = 0 para todos, valor_esperado da 0 y el 100% de la cartera
        # cae en P4 (la de menor valor) — lo contrario de lo que se quiere.
        # El único evento de éxito observable es el código 1113 (pago confirmado
        # por el cliente, pendiente de aplicar), que tipifica la asesora: 11 de
        # N clientes al 2026-08-10. El 1111 nunca aparece en esta cartera.
        # Con 11 positivos y una sola cohorte mensual no hay nada que entrenar.
        # El objetivo aquí es COBERTURA (contener la mayor cantidad de clientes),
        # no monto recuperado, así que la formula p_pago x deuda tampoco aplica.
        # Sigue usando 03_scoring_telefonos.py, que sí es lo que necesita.
        # Reevaluar con ~3 meses de cohortes y varias decenas de 1113.
        # Ver reviews/TAREA-027.md.
        "excluir_motor": True,
        "motivo_exclusion": ("Crm_Sistema no registra pagos de la cartera activa (Pagos.csv vacío por "
                             "diseño). Sin target de pago no hay modelo: todo caería en P4. "
                             "Usa 03_scoring_telefonos.py. Ver reviews/TAREA-027.md."),
    },
    "CARTERA_H": {
        "dir": carpeta_cartera(1),
        "tiene_tratamiento": False,
        "cat_extra": ["PLAZO", "ORIGEN", "cosecha"],
        "id_cartera": "1", "cartera_kw": "cartera_h",
        "segmento_map": {"2011": "Convenio", "2012": "CPP1", "2013": "CPP_M2"},
    },
    "CARTERA_C": {
        "dir": carpeta_cartera(19),
        "tiene_tratamiento": False,
        "cat_extra": ["PLAZO", "ORIGEN", "cosecha"],
        "id_cartera": "19", "cartera_kw": "cartera_c",
        "segmento_map": {"2017": "Convenio", "2018": "CPP1", "2019": "CPP_M2"},
    },
    # TAREA-090 (Analista 2026-11-24: «falta score ... para Cartera_A»; «hay q empezar con la B»): con esta entrada
    # run_pipeline.py corre 03_scoring_telefonos.py también en Cartera_A (57) y deja
    # telefono_manejo_scoring_tel.csv (Score_Numero y Rank por teléfono), que el dashboard toma solo.
    # Solo la usa el 03 (y run_pipeline para hallarla): el motor de clientes de Cartera_A es su modelo XGBoost
    # de la noche (obligacion.Score y prioridad), por eso queda fuera del 00_motor_priorizacion.
    # Paso siguiente (B'): que la noche corra el 03 y el 05 en Cartera_A, como en CARTERA_B y Cartera_C.
    "CARTERA_A": {
        "dir": carpeta_cartera(57),
        "tiene_tratamiento": False,
        "cat_extra": [],
        "id_cartera": "57", "cartera_kw": "cartera_a",
        "segmento_map": {},
        "excluir_motor": True,
        "motivo_exclusion": ("Cartera_A tiene su propio modelo (XGBoost de la noche: obligacion.Score y "
                             "prioridad). Aquí solo se usa para el score de teléfonos (03). TAREA-090."),
    },
}

# --- Etiquetas de salida que consume el dashboard ---
# dashboard_masivo y los dashboards de "Dashboard de Estrategia" reconocen el cuadrante por
# "Prioridad N"; si cambias un texto, revisa tambien dashboard_estrategias.html.
# 2026-10-07 (Analista): P4 se llamaba "No Contactar (Efecto Negativo)". El banco exige cobertura de
# toda la cartera: P4 son las cuentas de menor valor de negociacion y se gestionan igual.
CUADRANTES = {
    "P1": "P1",
    "P2": "P2",
    "P3": "P3",
    "P4": "P4",
}
# Textos de antes (fotos del día hasta el 7-nov-2026): el 04 y los dashboards los siguen leyendo.
CUADRANTES_ANTES = {
    "P1": "Prioridad 1: Gestión Manual (Alto Potencial)",
    "P2": "Prioridad 2: Gestión Mixta (Predictivo/IVR)",
    "P3": "Prioridad 3: Barrido Automático (Solo Automático/IVR)",
    "P4": "Prioridad 4: Cobertura Básica (Automático/IVR)",
}