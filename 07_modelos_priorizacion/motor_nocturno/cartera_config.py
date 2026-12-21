# =============================================================================
# cartera_config.py
# Configuracion por cartera para el Motor de Priorizacion (08).
# Mismo codigo, distintas features/segmentos por cartera.
# =============================================================================
import os
from db_config import get_data_root

# Carga el .env junto a este script para poblar EMPRESA_DATA_ROOT (además del setx del sistema).
# No sobrescribe una variable ya definida en el entorno; el .env es solo respaldo.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

# En tu PC usa la ruta por defecto; permite override por variable de entorno (para pruebas).
DATA_ROOT = get_data_root()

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

# Helper para rutas configurables por .env
def _dir_cartera(env_var: str, sub: str) -> str:
    val = os.environ.get(env_var)
    if val:
        if not os.path.exists(val):
            raise FileNotFoundError(
                f"[Error] La ruta configurada en {env_var} no existe: '{val}'. "
                f"Verifica la variable en .env o la ruta en disco."
            )
        return val
    return os.path.join(DATA_ROOT, sub)

# --- Config especifica por cartera ---
CARTERAS = {
    "CARTERA_B": {
        "dir": _dir_cartera("EMPRESA_DIR_CARTERA_B", "CARTERA_B"),
        "tiene_tratamiento": True,
        "cat_extra": [],
        "id_cartera": "50", "cartera_kw": "cartera_b - castigo",
        # OJO: los IDs de segmento cambian por mes. Junio=2020/2021/2022, Mayo=1996/1997/1998.
        # (confirma con tu tabla de segmentos que el orden Convenio/CPP1/CPP_M2 sea correcto)
        "segmento_map": {"2020": "Convenio", "2021": "CPP1", "2022": "CPP_M2",
                         "1996": "Convenio", "1997": "CPP1", "1998": "CPP_M2"},
    },
    "CARTERA_B_ACTIVA": {
        "dir": os.path.join(DATA_ROOT, "CARTERA_B_ACTIVA"),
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
        "dir": os.path.join(DATA_ROOT, "CARTERA_H"),
        "tiene_tratamiento": False,
        "cat_extra": ["PLAZO", "ORIGEN", "cosecha"],
        "id_cartera": "1", "cartera_kw": "cartera_h",
        "segmento_map": {"2011": "Convenio", "2012": "CPP1", "2013": "CPP_M2"},
    },
    "CARTERA_C": {
        "dir": _dir_cartera("EMPRESA_DIR_CARTERA_C", "CARTERA_C"),
        "tiene_tratamiento": False,
        "cat_extra": ["PLAZO", "ORIGEN", "cosecha"],
        "id_cartera": "19", "cartera_kw": "cartera_c",
        "segmento_map": {"2017": "Convenio", "2018": "CPP1", "2019": "CPP_M2"},
    },
    # TAREA-090 B' (Analista 2026-11-24): score de teléfonos de Cartera_A en la noche (CARTERA_A_TEL del lanzador: master 57 2 → 03
    # → 05). La carpeta la pone el lanzador en EMPRESA_DIR_CARTERA_A_CARTERA solo durante esos pasos (la misma del modelo,
    # resuelta como rutas_cartera_a.ps1). Aquí NO se lee ningún archivo (ronda 2, Revision-090-01): sin la variable queda una
    # carpeta que no existe y master_strategy se detiene solo en Cartera_A. Fuera del motor: Cartera_A tiene su propio modelo.
    "CARTERA_A": {
        "dir": os.environ.get("EMPRESA_DIR_CARTERA_A_CARTERA") or os.path.join(DATA_ROOT, "_CARTERA_A_SIN_CARPETA"),
        "tiene_tratamiento": False,
        "cat_extra": [],
        "id_cartera": "57", "cartera_kw": "cartera_a",
        "segmento_map": {},
        "excluir_motor": True,
        "motivo_exclusion": ("Cartera_A tiene su propio modelo (correr_nocturno.ps1: obligacion.Score y prioridad). "
                             "Aquí solo se usa para el score de teléfonos (03 y 05). TAREA-090."),
    },
}

# --- Etiquetas de salida que consume el dashboard ---
# TAREA-083 (Analista 2026-11-07: «no tiene q ir toda esta tonteria GESTIÓN MANUAL»): el motor escribe solo P1-P4 en
# Cuadrante_Cobranza. Los dashboards, el 03, el 04 y Composición reconocen "P1" y tambien "Prioridad 1: ..."
# (fotos de antes); si cambias un texto, revisa esos lectores.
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
