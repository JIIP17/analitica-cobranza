import pandas as pd
import numpy as np
from db_config import get_engine
import sys
import os
import re
import time
import json
import pickle
import getpass
from datetime import datetime, timedelta

# ─────────────────────────────────────────────
# TIPO DE CAMBIO (solarizacion SOLO para segmentar)
# ─────────────────────────────────────────────
# `TotalCapital`, `TotalDeuda` y `DeudaVencida` salen en MONEDA DE ORIGEN: asi
# estan en la BD y asi deben quedar en el CSV (solarizarlos aqui producia una
# doble conversion aguas abajo). Pero los cortes de `RangoCapital` estan en soles,
# asi que la segmentacion usa una columna PARALELA, `MontoSegmentacion`, que nunca
# reemplaza al monto real. OJO: esa columna NO es capital en todas las carteras --
# en ACTIVA (44) lleva la deuda vencida. `BaseSegmentacion` dice cual se uso.
# (rev. Equipo 2026-09-16, TAREA-028 + TAREA-034)
#
# TODO: lo correcto es persistir `saldo_capital_actual_mn` -- el capital en soles
# que el propio banco manda en el Excel de asignacion y que hoy
# `upsert_obligacion.py` descarta -- y leerlo de la BD en vez de aplicar este TC.
# Convencion de EMPRESA: se usa 3.5 SIEMPRE, aunque el banco mande otro TC.
# (En la asignacion de set-2026 el banco usa 3.5 para Total Deuda y 3.375 para el
# capital; ese 3.375 se ignora a proposito.)
TC_USD_SOLES = 3.5


def solarizar(montos, monedas):
    """Convierte a soles solo las filas en dolares. Tolera 'D', 'DOLARES', 2, etc."""
    m = monedas.astype(str).str.strip().str.upper()
    es_dolar = m.str.startswith("D") | m.str.startswith("US") | m.isin(["2", "2.0"])
    return np.where(es_dolar, montos * TC_USD_SOLES, montos)


# ─────────────────────────────────────────────
# CARTERAS A GESTIONAR (Desde el Maestro)
# ─────────────────────────────────────────────
try:
    carteras_str = sys.argv[2]
    # Convierte el string "57,50" en la tupla (57, 50)
    CARTERAS_ACTIVAS = tuple(map(int, carteras_str.split(',')))
except IndexError:
    print("❌ Error: No se proporcionaron las carteras. Ejecuta desde el maestro.")
    sys.exit(1)

# ─────────────────────────────────────────────
# 0. CAMPAÑAS VIGENTES
# ─────────────────────────────────────────────
def get_campanas(carteras: tuple) -> pd.DataFrame:
    # Esta línea limpia la tupla para que SQL no falle con la coma
    filtro_sql = f"({', '.join(map(str, carteras))})"
    
    engine = get_engine()
    query = f"""
    SELECT
        ca.idCampana,
        ca.Cartera_id AS idCartera,
        c.nombre  AS Cartera,
        ca.nombre AS Mes
    FROM campana ca
    INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE ca.Cartera_id IN {filtro_sql}
      AND ca.activo    = 1
      AND ca.eliminado = 0
    """
    return pd.read_sql(query, engine)


# ─────────────────────────────────────────────
# 1. TELÉFONOS  (base principal)
# ─────────────────────────────────────────────
# ─────────────────────────────────────────────
# MODOS DE DESCARGA (TAREA-060, Analista 2026-11-03)
# ─────────────────────────────────────────────
# argv[3] = "diario" (por defecto) o "completo".
#   completo: descarga la BASE pesada (teléfonos, clientes/obligaciones, demográficos y, en la 50, los documentos
#             de la campaña anterior) y la guarda en ESTRATEGIA_DIARIA\AAAA-MM\_base_telefonos\.
#   diario  : usa la base guardada de la campaña vigente y descarga solo lo que cambia en el día: gestiones,
#             inbound y el ESTADO de cada obligación (viva, prioridad, Tipo_InicioGestion, Operador_id, montos,
#             IdSegmento...). Si no hay base de esa campaña, hace el completo (día 1 de la campaña).
# En los dos modos el telefono_manejo.csv sale con las mismas columnas de siempre (el motor y el 03 no cambian).
# Medición (ANALISIS-040, Cartera_C): teléfonos 1.607 s y clientes 294 s; gestiones, inbound y estado, segundos.
# Las obligaciones nuevas de la campaña (altas a mitad de mes) se bajan solas y se guardan en un archivo chico
# aparte (base_..._altas.pkl): la base grande se escribe una sola vez por campaña, así OneDrive la sube una vez.
# Score (TAREA-068, Analista 2026-11-03): junto a prioridad trae obligacion.Score (lo escriben de noche el modelo Cartera_A y
# 04_escribir_prioridades.py). Va en el estado del día, así sale fresco también en modo diario. El motor y el 03 no lo usan.
# Las retiradas (retirado = 1) ya no entran (antes se filtraba solo activo/eliminado; ANALISIS-041).
VERSION_BASE = 1

# Versión de pandas con la que se arma y se lee la base (la de requirements.txt). Un pickle de pandas solo es
# seguro de leer con la misma versión con que se escribió. Junto a cada base va base_..._info.json con la versión
# real que la escribió (lo usa cargar_base para dar un mensaje claro).
# Reglas (2026-11-03): si tu pandas NO puede leer la base, el script se detiene y NO la vuelve a descargar ni la
# reemplaza (antes la reemplazaba para todos, ~30 min). Si tu pandas es otra pero sí la lee, se usa, pero las
# altas no se guardan (se bajan en memoria) para no dejar en OneDrive un archivo que los demás no puedan leer.
PANDAS_ESPERADO = "2.3.3"


class BaseIlegible(Exception):
    """La base existe pero esta versión de pandas no la puede leer."""


# TAREA-077 (Analista 2026-11-05) · Ranking de teléfonos de la noche. En CARTERA_B (50) y Cartera_C (19) la noche de Analista calcula el
# score y el Rank de cada teléfono (03) y los deja en Crm_Sistema (telefono.Score, 05_escribir_score_telefono.py). Aquí se
# bajan y se agregan a telefono_manejo.csv como Score_Numero y Rank (los nombres del 03: el dashboard ya lee Rank).
# Mismo conjunto que SCORE_DESDE_BD de run_pipeline.py (allí no se corre el 03 en estas carteras). La columna Score de
# siempre (obligacion.Score, score del cliente) no cambia.
RANKING_DESDE_BD = {19, 50}
BASE_SCORE_TEL = 1_000_000        # mismo valor que 05_escribir_score_telefono.py
LOTE_SCORE_TEL = 1000
# TAREA-079 (Analista 2026-11-06: «yo queria q funcionara en 40 segundos o maximo 1 minuto»): leer de la BD el telefono.Score
# de los N M teléfonos de Cartera_R tardaba 6-7 min (ANALISIS-057/058: 383-432 s). La noche de Analista (05) deja ese mismo dato
# en ranking_<cartera>_<campañas>.npz junto a la base del mes y aquí se lee en segundos. Si no está, se baja de la BD
# como antes (con aviso); si es de una noche anterior, se usa igual (con aviso). CARTERA_B (50) sigue leyendo de la BD (~1 s).

COLS_OBLIG_TEL = ["Operador_id", "nrooperacion", "operacion", "producto", "moneda", "PLAZO", "ORIGEN",
                  "prioridad", "Score", "fecha_vencimiento", "campana_id", "Tipo_InicioGestion"]
COLS_OBLIG_CLI = ["campana_id", "desc_campania", "monto_campania", "moneda", "dias_mora", "TotalCapital",
                  "TotalDeuda", "DeudaVencida", "IdSegmento", "cosecha"]


def _filtro_ids(alias, ids):
    """Filtro opcional por idObligacion (para bajar solo las obligaciones nuevas). Sin ids no filtra nada."""
    if ids is None:
        return ""
    ids = sorted({int(x) for x in ids})
    return f"AND {alias}.idObligacion IN ({', '.join(map(str, ids))})" if ids else "AND 1 = 0"


def get_estado_obligaciones(campanas: tuple) -> pd.DataFrame:
    """Estado del día de cada obligación viva (consulta liviana, solo la tabla obligacion).

    Vivas = activo 1, eliminado 0 y no retiradas. Trae las columnas de la obligación que cambian dentro del mes
    (prioridad la escribe el modelo cada tarde; Tipo_InicioGestion, Operador_id e IdSegmento cambian con la
    gestión) con los mismos nombres y formatos que get_telefonos y get_clientes.
    """
    filtro_sql = f"({', '.join(map(str, campanas))})"
    engine = get_engine()
    query = f"""
    SELECT
        obligacion.idObligacion,
        obligacion.Operador_id,
        obligacion.nrooperacion,
        obligacion.operacion,
        obligacion.producto,
        obligacion.moneda,
        obligacion.plazo AS PLAZO,
        obligacion.origen AS ORIGEN,
        IFNULL(obligacion.prioridad, '') AS prioridad,
        IFNULL(obligacion.Score, '') AS Score,
        obligacion.fecha_vencimiento,
        obligacion.campana_id,
        CASE
            WHEN obligacion.Tipo_InicioGestion = 0 THEN 'Ilocalizado'
            WHEN obligacion.Tipo_InicioGestion = 1 THEN 'Seguimiento'
            WHEN obligacion.Tipo_InicioGestion = 2 THEN 'Prob. Pago'
            WHEN obligacion.Tipo_InicioGestion = 3 THEN 'Convenio'
            ELSE '-'
        END AS Tipo_InicioGestion,
        obligacion.desc_campania,
        obligacion.monto_campania,
        IFNULL(obligacion.dias_mora, 0) AS dias_mora,
        obligacion.Capital       AS TotalCapital,
        obligacion.deuda_total   AS TotalDeuda,
        obligacion.deuda_vencida AS DeudaVencida,
        obligacion.IdSegmento,
        obligacion.cosecha
    FROM obligacion
    WHERE obligacion.campana_id IN {filtro_sql}
      AND obligacion.activo    = 1
      AND obligacion.eliminado = 0
      AND IFNULL(obligacion.retirado, 0) = 0
    """
    return pd.read_sql(query, engine)


def ruta_base(ruta_destino: str, cartera: str, campanas: tuple) -> str:
    """Ruta de la base (solo carteras de CARTERAS_CON_BASE): base_<cartera>_<campañas>.pkl.

    TAREA-077 (Analista 2026-11-05): no hay carpeta EMPRESA_BASES_TELEFONOS. La base es la que arma la noche de Analista en
    <OneDrive>\\BD_HISTORICO_Cartera_C\\ESTRATEGIA_DIARIA\\<AAAA-MM>\\_base_telefonos (toda el área tiene acceso). Aquí solo
    se LEE: esta versión nunca escribe en las carpetas de Analista. EMPRESA_DIR_BASE_TELEFONOS del .env apunta a ESTRATEGIA_DIARIA
    de esa carpeta y el mes sale solo: se busca el archivo en cada <AAAA-MM>\\_base_telefonos, del mes más nuevo al más
    viejo (en el cambio de mes la campaña vieja sigue un par de días). También sirve si la variable apunta a la carpeta
    que tiene la base (como en TAREA-075) o a BD_HISTORICO_Cartera_C. Sin la variable se busca en
    <cartera>/ESTRATEGIA_DIARIA/_base_telefonos (la carpeta propia), que normalmente no la tendrá."""
    camp = "-".join(str(int(c)) for c in sorted(campanas))
    nombre = f"base_{cartera.replace(',', '-')}_{camp}.pkl"
    diaria = os.path.dirname(os.path.dirname(os.path.abspath(ruta_destino)))
    otra = (os.environ.get("EMPRESA_DIR_BASE_TELEFONOS") or "").strip().strip('"')
    if not otra:
        return os.path.join(diaria, "_base_telefonos", nombre)
    carpeta = os.path.normpath(os.path.expandvars(otra))
    if os.path.isfile(os.path.join(carpeta, nombre)):
        return os.path.join(carpeta, nombre)
    if os.path.isdir(os.path.join(carpeta, "ESTRATEGIA_DIARIA")):      # apunta a BD_HISTORICO_Cartera_C
        carpeta = os.path.join(carpeta, "ESTRATEGIA_DIARIA")
    try:
        meses = sorted((d for d in os.listdir(carpeta)
                        if re.fullmatch(r"\d{4}-\d{2}", d) and os.path.isdir(os.path.join(carpeta, d))), reverse=True)
    except OSError:
        meses = []
    for mes in meses:
        p = os.path.join(carpeta, mes, "_base_telefonos", nombre)
        if os.path.isfile(p):
            return p
    # No está: se devuelve dónde debería estar (el mes más nuevo), para el mensaje de error
    return os.path.join(carpeta, meses[0], "_base_telefonos", nombre) if meses else os.path.join(carpeta, nombre)


def ruta_ranking(p_base: str, cartera: str, campanas: tuple):
    """TAREA-079: ranking_<cartera>_<campañas>.npz que deja la noche de Analista (05). Se busca en <AAAA-MM>\\_base_telefonos
    de cada mes de la carpeta ESTRATEGIA_DIARIA de la base, del más nuevo al más viejo (la noche lo deja en el mes de
    la noche), y si no, junto a la base. None si no está."""
    camp = "-".join(str(int(c)) for c in sorted(campanas))
    nombre = f"ranking_{cartera.replace(',', '-')}_{camp}.npz"
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(p_base))))   # ...\ESTRATEGIA_DIARIA
    try:
        meses = sorted((d for d in os.listdir(raiz) if re.fullmatch(r"\d{4}-\d{2}", d)), reverse=True)
    except OSError:
        meses = []
    for mes in meses:
        p = os.path.join(raiz, mes, "_base_telefonos", nombre)
        if os.path.isfile(p):
            return p
    junto = os.path.join(os.path.dirname(os.path.abspath(p_base)), nombre)
    return junto if os.path.isfile(junto) else None


def leer_ranking_archivo(p: str):
    """(Serie idTelefono -> telefono.Score, noche AAAA-MM-DD) del archivo de la noche (numpy, sin pickle)."""
    with np.load(p, allow_pickle=False) as z:
        sc = pd.Series(z["Score"].astype("int64"), index=pd.Index(z["idTelefono"].astype("int64")))
        noche = str(z["noche"][0])
    return sc[~sc.index.duplicated(keep="last")], noche


def migrar_base_del_mes(p_base: str, ruta_destino: str) -> None:
    # TAREA-075: no se usa en la versión del equipo (la base es de Analista y no se copia ni se mueve).
    """Bases armadas antes del 2026-11-03 quedaron en ESTRATEGIA_DIARIA/AAAA-MM/_base_telefonos. Si la base de
    la campaña no está en el lugar nuevo pero sí en la carpeta del mes, se copia (byte a byte: no depende de la
    versión de pandas) con su archivo de altas e info."""
    if os.path.isfile(p_base):
        return
    vieja = os.path.join(os.path.dirname(os.path.abspath(ruta_destino)), "_base_telefonos", os.path.basename(p_base))
    if not os.path.isfile(vieja):
        return
    import shutil
    os.makedirs(os.path.dirname(p_base), exist_ok=True)
    for origen, destino in ((ruta_altas(vieja), ruta_altas(p_base)), (ruta_info(vieja), ruta_info(p_base)),
                            (vieja, p_base)):   # la base al final: si algo falla, no queda una base sin altas
        if os.path.isfile(origen) and not os.path.isfile(destino):
            _reintentar(lambda: shutil.copy2(origen, destino + ".tmp"), os.path.basename(destino))
            _reintentar(lambda: os.replace(destino + ".tmp", destino), os.path.basename(destino))
    print(f"   Base movida a su lugar nuevo (por campaña): {p_base}")


REINTENTOS_ARCHIVO, ESPERA_REINTENTO_S = 10, 3   # OneDrive puede tener el archivo ocupado mientras lo sincroniza


def _reintentar(accion, que: str):
    """Repite una operación de archivo si Windows/OneDrive la rechaza por archivo ocupado."""
    for intento in range(1, REINTENTOS_ARCHIVO + 1):
        try:
            return accion()
        except PermissionError as e:
            if intento == REINTENTOS_ARCHIVO:
                raise
            print(f"   [Aviso] {que}: archivo ocupado ({e.strerror}); reintento {intento} de {REINTENTOS_ARCHIVO - 1} "
                  f"en {ESPERA_REINTENTO_S} s...")
            time.sleep(ESPERA_REINTENTO_S)


def ruta_altas(ruta: str) -> str:
    return ruta[:-4] + "_altas.pkl"


def _escribir_pkl(ruta: str, obj) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "wb") as fh:
        pickle.dump(obj, fh, protocol=pickle.HIGHEST_PROTOCOL)
    # se escribe aparte y se reemplaza: una corrida cortada no deja un archivo a medias
    _reintentar(lambda: os.replace(tmp, ruta), os.path.basename(ruta))


def _leer_pkl(ruta: str):
    def leer():
        with open(ruta, "rb") as fh:
            return pickle.load(fh)
    return _reintentar(leer, os.path.basename(ruta))


def ruta_info(ruta: str) -> str:
    return ruta[:-4] + "_info.json"


def pandas_de_la_base(ruta: str) -> str:
    """Versión de pandas que escribió la base (de su _info.json). Las bases sin info son de antes del
    2026-11-03 y se armaron con PANDAS_ESPERADO."""
    try:
        with open(ruta_info(ruta), encoding="utf-8") as fh:
            return str(json.load(fh).get("pandas") or PANDAS_ESPERADO)
    except (OSError, ValueError):
        return PANDAS_ESPERADO


def puedo_escribir(ruta: str) -> bool:
    """Solo se escribe en la carpeta compartida con la misma versión de pandas que la base."""
    return pd.__version__ == pandas_de_la_base(ruta)


def guardar_base(ruta: str, base: dict) -> None:
    # TAREA-075: no se usa en la versión del equipo (no arma ni reemplaza la base de Analista).
    """Base completa (una vez por campaña). Deja vacío el archivo de altas de esa campaña."""
    principal = {k: v for k, v in base.items() if k != "altas"}
    _escribir_pkl(ruta, principal)
    info = {"pandas": pd.__version__, "python": sys.version.split()[0], "version_base": VERSION_BASE,
            "campanas": list(base["campanas"]), "creada": base.get("creada"), "usuario": _usuario()}
    tmp = ruta_info(ruta) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=1)
    _reintentar(lambda: os.replace(tmp, ruta_info(ruta)), os.path.basename(ruta_info(ruta)))
    _escribir_pkl(ruta_altas(ruta), {"version": VERSION_BASE, "campanas": base["campanas"], "tel": None, "cli": None,
                                     "demo": None})
    print(f"   Base guardada: {ruta} ({len(base['tel']):,} filas de teléfonos, {len(base['cli']):,} obligaciones)")
    print(f"   (Las bases de campañas anteriores en {os.path.dirname(ruta)} se pueden borrar a mano.)")


def guardar_altas(ruta, base: dict) -> None:
    """TAREA-075: la versión del equipo NO guarda altas (la base es de Analista, solo lectura). Las obligaciones nuevas
    de la campaña se bajan en memoria cada día; son pocas."""
    altas = base.get("altas") or {}
    n = len(altas["cli"]) if altas.get("cli") is not None else 0
    print(f"   {n:,} obligaciones nuevas de la campaña se usan hoy (no se guardan: la base es de Analista).")


def cargar_base(ruta: str, campanas: tuple):
    """La base guardada de esas campañas más sus altas, o None si no existe o no sirve (versión o campañas
    distintas)."""
    if not os.path.isfile(ruta):
        return None
    try:
        base = _leer_pkl(ruta)
    except PermissionError:
        raise
    except Exception as e:
        raise BaseIlegible(f"{type(e).__name__}: {e}") from e
    if base.get("version") != VERSION_BASE or tuple(sorted(base.get("campanas", ()))) != tuple(sorted(campanas)):
        print(f"   [Aviso] La base {os.path.basename(ruta)} es de otra versión o de otras campañas: no se usa.")
        return None
    base["altas"] = {"tel": base["tel"].iloc[0:0], "cli": base["cli"].iloc[0:0], "demo": base["demo"].iloc[0:0]}
    p_alt = ruta_altas(ruta)
    if os.path.isfile(p_alt):
        try:
            alt = _leer_pkl(p_alt)
        except Exception as e:
            print(f"   [Aviso] No se pudo leer {os.path.basename(p_alt)} ({e}): se vuelven a bajar las altas.")
            alt = None
        if alt and alt.get("version") == VERSION_BASE and tuple(sorted(alt.get("campanas", ()))) == tuple(sorted(campanas)) \
                and alt.get("cli") is not None:
            base["altas"] = {k: alt[k] for k in ("tel", "cli", "demo")}
            base["tel"] = pd.concat([base["tel"], alt["tel"]], ignore_index=True)
            base["cli"] = pd.concat([base["cli"], alt["cli"]], ignore_index=True)
            base["demo"] = pd.concat([base["demo"], alt["demo"]], ignore_index=True).drop_duplicates()
            print(f"   + {len(alt['cli']):,} obligaciones nuevas de la campaña ({os.path.basename(p_alt)})")
    return base


def _usuario() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USERNAME", "")


def docs_campana_anterior(df_cam: pd.DataFrame):
    """Cartera 50: (campaña anterior, documentos) para la columna NUEVO; None si no aplica."""
    cam_50 = df_cam[pd.to_numeric(df_cam["idCartera"], errors="coerce").eq(50)]["idCampana"].tolist()
    if len(cam_50) != 1:
        return None
    id_anterior = get_campana_anterior(cam_50[0])
    if id_anterior is None:
        return {"id_anterior": None, "docs": set()}
    return {"id_anterior": id_anterior, "docs": get_documentos_campana(id_anterior)}


def descargar_base(campanas: tuple, df_cam: pd.DataFrame) -> dict:
    print("\n→ Cargando teléfonos (base)...")
    _t = time.perf_counter()
    df_tel = get_telefonos(campanas, con_inbound=False)
    print(f"   {len(df_tel)} registros ({time.perf_counter()-_t:.0f} s)")
    print("→ Cargando clientes/obligaciones (base)...")
    _t = time.perf_counter()
    df_cli = get_clientes(campanas)
    print(f"   {len(df_cli)} obligaciones ({time.perf_counter()-_t:.0f} s)")
    print("→ Cargando datos demográficos (base)...")
    df_demo = get_demograficos(campanas)
    print(f"   {len(df_demo)} perfiles encontrados")
    try:
        ant = docs_campana_anterior(df_cam)
    except Exception as e:
        print(f"   [Error] Falló la consulta de la campaña anterior (NUEVO): {e}")
        ant = None
    return {"version": VERSION_BASE, "creada": datetime.now().isoformat(timespec="seconds"),
            "campanas": tuple(sorted(int(c) for c in campanas)), "tel": df_tel, "cli": df_cli, "demo": df_demo,
            "anterior": ant}


def completar_base(base: dict, campanas: tuple, nuevas) -> dict:
    """Agrega a la base las obligaciones nuevas de la campaña (altas a mitad de mes)."""
    nuevas = sorted({int(x) for x in nuevas})
    print(f"→ {len(nuevas):,} obligaciones nuevas desde la base: se descargan solo esas...")
    tel, cli, demo = [], [], []
    for i in range(0, len(nuevas), 1000):
        lote = nuevas[i:i + 1000]
        tel.append(get_telefonos(campanas, lote, con_inbound=False))
        cli.append(get_clientes(campanas, lote))
        demo.append(get_demograficos(campanas, lote))
    base = dict(base)
    tel, cli, demo = (pd.concat(x, ignore_index=True) for x in (tel, cli, demo))
    base["tel"] = pd.concat([base["tel"], tel], ignore_index=True)
    base["cli"] = pd.concat([base["cli"], cli], ignore_index=True)
    base["demo"] = pd.concat([base["demo"], demo], ignore_index=True).drop_duplicates()
    alt = base.get("altas") or {"tel": tel.iloc[0:0], "cli": cli.iloc[0:0], "demo": demo.iloc[0:0]}
    base["altas"] = {"tel": pd.concat([alt["tel"], tel], ignore_index=True),
                     "cli": pd.concat([alt["cli"], cli], ignore_index=True),
                     "demo": pd.concat([alt["demo"], demo], ignore_index=True).drop_duplicates()}
    return base


def con_estado(base: dict, estado: pd.DataFrame):
    """Teléfonos y clientes de la base con las columnas de la obligación tomadas del estado del día. Solo quedan las
    obligaciones vivas hoy (el estado ya excluye retiradas, inactivas y eliminadas)."""
    est = estado.drop_duplicates("idObligacion")
    tel = base["tel"].drop(columns=COLS_OBLIG_TEL, errors="ignore")
    tel = tel.merge(est[["idObligacion"] + COLS_OBLIG_TEL], on="idObligacion", how="inner")
    cli = base["cli"].drop(columns=COLS_OBLIG_CLI, errors="ignore")
    cli = cli.merge(est[["idObligacion"] + COLS_OBLIG_CLI], on="idObligacion", how="inner")
    return tel, cli



# ─────────────────────────────────────────────
# 1a. REFRESCO DE LO GESTIONADO (TAREA-077)
# ─────────────────────────────────────────────
# Analista (2026-11-05): «refrescar cada noche solo lo gestionado». La base guarda las columnas de cada teléfono como estaban
# al armarla (MejorEstadoContacto, MejorCodigoGestion, MejorResultadoGestion, NroGest_CallTel y cuáles siguen activos).
# Crm_Sistema solo las cambia cuando se gestiona el teléfono (ANALISIS-052/053, Agente_Ejecutor). En cada corrida con base se vuelven a bajar
# los teléfonos de las obligaciones de los clientes gestionados desde que se armó la base, con la misma consulta que
# armó la base (activos, no eliminados, solo celulares): entran los cambios, salen los desactivados después de la
# gestión y entran los teléfonos nuevos de esos clientes. No se guarda nada (son segundos). Queda fuera lo que cambia
# sin gestión (p. ej. un teléfono dado de baja a mano: 22 de 127 en Cartera_C, ANALISIS-053).
def get_deudores_gestionados(campanas: tuple, desde: str) -> set:
    """Deudores con alguna gestión de esas campañas registrada desde `desde` (AAAA-MM-DDTHH:MM:SS). Usa el índice
    Campana_id de gestion (ANALISIS-052/053: ~1 s en Cartera_C). Con EMPRESA_FECHA_NOCHE, hasta las 23:59:59 de esa noche."""
    filtro_sql = f"({', '.join(str(int(c)) for c in campanas)})"
    d = datetime.fromisoformat(desde)
    query = f"""
    SELECT DISTINCT gestion.Deudor_id
    FROM gestion
    WHERE gestion.Campana_id IN {filtro_sql}
      AND gestion.eliminado = 0
      AND (gestion.fecha_gestion >= '{d:%Y-%m-%d}' OR gestion.fecha_registro >= '{d:%Y-%m-%d %H:%M:%S}')
      {_corte_gestiones()}
    """
    s = pd.read_sql(query, get_engine())["Deudor_id"]
    return set(pd.to_numeric(s, errors="coerce").dropna().astype("int64"))


def refrescar_gestionados(base: dict, campanas: tuple) -> dict:
    """Base con los teléfonos de los clientes gestionados bajados de nuevo (ver arriba). Si algo falla, avisa y sigue
    con la base como está (como antes de TAREA-077)."""
    desde = str(base.get("creada") or "")
    try:
        datetime.fromisoformat(desde)
    except ValueError:
        print("   [Aviso] La base no dice cuándo se armó: no se refresca lo gestionado.")
        return base
    _t = time.perf_counter()
    try:
        deud = get_deudores_gestionados(campanas, desde)
        cli = base["cli"]
        es = pd.to_numeric(cli["deudor_id"], errors="coerce").isin(deud)
        obl = sorted({int(x) for x in pd.to_numeric(cli.loc[es, "idObligacion"], errors="coerce").dropna()})
        if not obl:
            print(f"→ Refresco de lo gestionado desde {desde[:16].replace('T', ' ')}: ningún cliente gestionado "
                  f"({time.perf_counter()-_t:.1f} s)")
            return base
        nuevos = pd.concat([get_telefonos(campanas, obl[i:i + 1000], con_inbound=False)
                            for i in range(0, len(obl), 1000)], ignore_index=True)
    except Exception as e:
        print(f"   [Aviso] Falló el refresco de lo gestionado ({type(e).__name__}: {e}). Se usa la base como está.")
        return base
    tel = base["tel"]
    quitar = pd.to_numeric(tel["idObligacion"], errors="coerce").isin(obl)
    base = dict(base)
    base["tel"] = pd.concat([tel[~quitar], nuevos], ignore_index=True)
    print(f"→ Refresco de lo gestionado desde {desde[:16].replace('T', ' ')}: {len(deud):,} clientes · "
          f"{len(obl):,} obligaciones · teléfonos {int(quitar.sum()):,} → {len(nuevos):,} ({time.perf_counter()-_t:.1f} s)")
    return base



# ─────────────────────────────────────────────
# 7a. RANKING DE TELÉFONOS DE LA NOCHE (TAREA-077, solo RANKING_DESDE_BD)
# ─────────────────────────────────────────────
def leer_score_telefonos(ids) -> pd.DataFrame:
    """telefono.Score de esos teléfonos, por lotes de 1,000 en una sola conexión (solo lectura).
    Cartera_C (~N M teléfonos): ~4-5 min (ANALISIS-056); CARTERA_B: ~1 s."""
    ids = sorted({int(x) for x in ids})
    partes = []
    with get_engine().connect() as con:
        for i in range(0, len(ids), LOTE_SCORE_TEL):
            lote = ", ".join(map(str, ids[i:i + LOTE_SCORE_TEL]))
            partes.append(pd.read_sql(f"SELECT idTelefono, Score FROM telefono WHERE idTelefono IN ({lote})", con))
            if (i // LOTE_SCORE_TEL + 1) % 200 == 0:
                print(f"   ranking: {min(i + LOTE_SCORE_TEL, len(ids)):,} de {len(ids):,} teléfonos", flush=True)
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["idTelefono", "Score"])


def decodificar_score_tel(serie):
    """telefono.Score -> (Score_Numero, Rank). Desde 1,000,000 es el valor de la noche:
    Score_Numero = ((S - 1e6) // 100) / 10 y Rank = 100 - (S - 1e6) % 100. Menos (0 o los valores viejos de Crm_Sistema,
    1 a 17) -> vacío: ese teléfono no tiene Rank (nuevo de hoy o «no marcar» del 03)."""
    v = pd.to_numeric(serie, errors="coerce").fillna(0).astype("int64")
    nuestro = v >= BASE_SCORE_TEL
    r = (v - BASE_SCORE_TEL).where(nuestro)
    score = ((r // 100) / 10).where(nuestro).round(1)
    rank = (100 - r % 100).where(nuestro).astype("Int64")
    return score, rank


def renumerar_rank(df: pd.DataFrame) -> pd.DataFrame:
    """TAREA-097 (Analista 2026-11-27): el Rank de la noche se vuelve a numerar 1..N por cliente con los teléfonos que SÍ
    están en la base de hoy, sin cambiar su orden. La noche numera todos los teléfonos activos a esa hora; si en la
    mañana una asesora marca uno como «no pertenece» (1139) el sistema lo desactiva y la base ya no lo trae: sin esto
    el cliente quedaba sin Rank 1 (o con huecos) y el SMS de «solo Rank 1» no le llegaba (CARTERA_B 46****63, 27-11).
    Un mismo número en varias filas (una por obligación) lleva el mismo Rank. Teléfonos sin Rank siguen sin Rank."""
    con = df["Rank"].notna() & df["Numero"].notna()
    if not con.any():
        return df
    u = (df.loc[con, ["Doc_Cartera", "Numero", "Rank", "Score_Numero"]]
         .sort_values(["Doc_Cartera", "Rank", "Score_Numero", "Numero"], ascending=[True, True, False, True])
         .drop_duplicates(["Doc_Cartera", "Numero"]))
    u["_nuevo"] = u.groupby("Doc_Cartera").cumcount() + 1
    nuevo = (df.loc[con, ["Doc_Cartera", "Numero"]]
             .merge(u[["Doc_Cartera", "Numero", "_nuevo"]], on=["Doc_Cartera", "Numero"], how="left")["_nuevo"])
    antes = df.loc[con, "Rank"].to_numpy()
    cambia = antes != nuevo.to_numpy()
    df.loc[con, "Rank"] = pd.array(nuevo.to_numpy(), dtype="Int64")
    if cambia.any():
        # Revision-097-01: separar las dos causas en el log (huecos ≠ empates de la noche, p. ej. el tope 99 del 05)
        docs = set(df.loc[con, "Doc_Cartera"].to_numpy()[cambia])
        empate = set(u.loc[u.duplicated(["Doc_Cartera", "Rank"], keep=False), "Doc_Cartera"])
        r = u.drop_duplicates(["Doc_Cartera", "Rank"]).groupby("Doc_Cartera")["Rank"].agg(["max", "count"])
        hueco = set(r.index[r["max"] != r["count"]])
        print(f"   Rank renumerado 1..N en {len(docs):,} clientes: {len(docs & hueco):,} con huecos (teléfonos de la "
              f"noche que ya no están en la base: desactivados hoy o fuera del filtro) y {len(docs & empate):,} con "
              f"empates de la noche (mismo Rank en números distintos, p. ej. más de 99 teléfonos)")
    return df


def agregar_ranking_noche(df: pd.DataFrame, p_rank: str = None, espera_archivo: bool = False) -> pd.DataFrame:
    """Score_Numero y Rank de cada teléfono, de la última noche de Analista. TAREA-079: si hay archivo de la noche
    (p_rank, Cartera_R) se lee de ahí en segundos; si no, de la BD (Cartera_R ~6 min, con aviso si se esperaba el
    archivo; CARTERA_B ~1 s). Si la consulta falla, el archivo sale igual con las dos columnas vacías y un aviso."""
    _t = time.perf_counter()
    ids_s = pd.to_numeric(df["idTelefono"], errors="coerce").astype("Int64")
    mapa = None
    if p_rank:
        try:
            mapa, noche = leer_ranking_archivo(p_rank)
            print(f"→ Ranking de teléfonos de la noche del {noche} (archivo {os.path.basename(p_rank)}: "
                  f"{len(mapa):,} teléfonos)", flush=True)
            if noche < f"{datetime.now() - timedelta(days=1):%Y-%m-%d}":
                print("   ⚠️ Es de una noche anterior (no hay uno más nuevo): se usa igual. ¿Corrió la noche de Analista? "
                      "Avisa a Analista.")
        except Exception as e:
            print(f"   [Aviso] No se pudo leer {os.path.basename(p_rank)} ({type(e).__name__}: {e}): se baja de la BD.")
            mapa = None
    if mapa is None:
        ids = ids_s.dropna().unique()
        print(f"→ Ranking de teléfonos de la noche (telefono.Score): {len(ids):,} teléfonos...", flush=True)
        if espera_archivo and not p_rank:
            print("   ⚠️ No está el archivo del ranking de la noche (ranking_<cartera>_<campaña>.npz junto a la base): "
                  "se lee de la BD y tarda varios minutos. Avisa a Analista.", flush=True)
        try:
            sc = leer_score_telefonos(ids)
        except Exception as e:
            print(f"   [Aviso] No se pudo bajar el ranking de la noche ({type(e).__name__}: {e}). "
                  f"Score_Numero y Rank salen vacíos: avisa a Analista.")
            df["Score_Numero"], df["Rank"] = np.nan, pd.array([pd.NA] * len(df), dtype="Int64")
            return df
        sc_ids = pd.to_numeric(sc["idTelefono"], errors="coerce")
        ok_ids = sc_ids.notna()
        mapa = pd.Series(pd.to_numeric(sc["Score"], errors="coerce").fillna(0).astype("int64")[ok_ids].to_numpy(),
                         index=pd.Index(sc_ids[ok_ids].astype("int64").to_numpy()))
        mapa = mapa[~mapa.index.duplicated(keep="last")]
    df["Score_Numero"], df["Rank"] = decodificar_score_tel(ids_s.map(mapa))
    df = renumerar_rank(df)
    con_rank = int(df["Rank"].notna().sum())
    cobertura = con_rank / max(len(df), 1)
    print(f"   {con_rank:,} de {len(df):,} filas con Rank ({cobertura:.0%}) · {int(df['Rank'].eq(1).sum()):,} filas en "
          f"Rank 1 ({time.perf_counter()-_t:.0f} s)")
    if cobertura < 0.5:
        print("   ⚠️ Menos de la mitad trae el ranking de la noche. ¿Corrió la noche de Analista? Avisa a Analista; el resto del "
              "archivo sale igual.")
    return df


def get_telefonos(campanas: tuple, ids=None, con_inbound: bool = True) -> pd.DataFrame:
    # ⚠️ NO escribir el signo de porcentaje dentro de `query`, ni siquiera en un
    # comentario SQL: pymysql hace `query % args` y lo toma como formato (ver
    # rules/00-core.md §7). Por eso los dos IFNULL de abajo van sin comentario:
    #   · anio_enriquecimiento — NULLIF(…, 1970) descarta la fecha cero de MySQL,
    #     que no es un año real (unas N filas en la 44).
    #   · prioridad — es TEXTO con etiquetas ('1. AUTOPAGO', '4. ALTO RIESGO', …)
    #     y el vacío va como '' y no como 0, para que el dashboard lo descarte en
    #     vez de mostrarlo como una categoría más: 9 de cada 10 filas no traen valor.
    filtro_sql = f"({', '.join(map(str, campanas))})"

    engine = get_engine()
    query = f"""
    SELECT DISTINCT
        obligacion.idObligacion,
        obligacion.Operador_id,
        obligacion.nrooperacion,
        obligacion.operacion,
        obligacion.producto,
        obligacion.moneda,
        obligacion.plazo AS PLAZO,
        obligacion.origen AS ORIGEN,
        telefono.idTelefono,
        telefono.Numero,
        telefono.Contacto,
        telefono.tipoCtobusqueda,
        contactabilidad.descripcion  AS MejorEstadoContacto,
        resultado.codigo             AS MejorCodigoGestion,
        resultado.descripcion        AS MejorResultadoGestion,
        telefono.NroGest_CallTel,
        telefono.plan_regulador,
        telefono.Solicitud_credito AS solicitud_credito,
        IFNULL(NULLIF(YEAR(telefono.FechaUltimaAct), 1970), 0) AS anio_enriquecimiento,
        IFNULL(obligacion.prioridad, '') AS prioridad,
        obligacion.fecha_vencimiento,
        obligacion.campana_id,
        CASE
            WHEN obligacion.Tipo_InicioGestion = 0 THEN 'Ilocalizado'
            WHEN obligacion.Tipo_InicioGestion = 1 THEN 'Seguimiento'
            WHEN obligacion.Tipo_InicioGestion = 2 THEN 'Prob. Pago'
            WHEN obligacion.Tipo_InicioGestion = 3 THEN 'Convenio'
            ELSE '-'
        END AS Tipo_InicioGestion
    FROM telefono
    INNER JOIN obligacion
        ON obligacion.Deudor_id  = telefono.Deudor_id
       AND obligacion.campana_id IN {filtro_sql}
    INNER JOIN deudor
        ON deudor.idDeudor = telefono.Deudor_id
    LEFT JOIN gestion
        ON gestion.idGestion = telefono.mejor_ges_id
    LEFT JOIN resultado
        ON resultado.idResultado = gestion.resultado_id
    LEFT JOIN contactabilidad
        ON contactabilidad.idContactabilidad = resultado.Contactabilidad_id
    WHERE telefono.eliminado   = 0
      AND telefono.activo      = 1
      AND obligacion.activo    = 1
      AND obligacion.eliminado = 0
      {_filtro_ids('obligacion', ids)}
    """
    print("   [1/2] consulta principal...", flush=True)
    _t = time.perf_counter()
    df = pd.read_sql(query, engine)
    print(f"   [1/2] listo en {time.perf_counter()-_t:.1f}s ({len(df):,} filas)", flush=True)

    df["Numero"] = df["Numero"].astype(str).str.strip()
    # Filtra solo celulares de Perú (empiezan con 9 y tienen 9 dígitos)
    df = df[df["Numero"].str.match(r"^9\d{8}$", na=False)].copy()

    if not con_inbound:   # la base no guarda inbound: main() lo calcula cada día
        return df

    # Marca de INBOUND: se resuelve en pandas, NO con un JOIN.
    # Ver `docs\Scripts\reviews\TAREA-026.md`.
    print("   [2/2] consulta de inbound...", flush=True)
    _t = time.perf_counter()
    inb = get_inbound(campanas)
    df["inbound"] = df["Numero"].isin(inb).astype("int8")
    print(f"   [2/2] listo en {time.perf_counter()-_t:.1f}s | "
          f"{len(inb):,} números en `inbound` | "
          f"{int(df['inbound'].sum()):,} de {len(df):,} filas marcadas", flush=True)
    return df


# ─────────────────────────────────────────────
# 1b. INBOUND  (llamadas / SMS entrantes)
# ─────────────────────────────────────────────
def get_inbound(campanas: tuple) -> set:
    """Números con al menos un entrante en las campañas vigentes.

    Se trae como consulta suelta de una sola columna y el cruce se hace en
    memoria con `isin`. Cruzarlo dentro de la consulta principal (LEFT JOIN a
    una derivada, o subconsulta correlacionada en el SELECT) cuelga la corrida:
    la consulta externa es `SELECT DISTINCT`, `inbound.telefono` no tiene un
    índice utilizable, y `usuario_lectura` es solo lectura, así que crearlo no es
    una opción. Así son dos consultas rápidas en vez de una que no termina.

    Normaliza a 9 dígitos (quita no-dígitos y el prefijo 51) para que el cruce
    no dependa de cómo esté guardado el número del lado de `inbound`.
    """
    filtro_sql = f"({', '.join(map(str, campanas))})"

    engine = get_engine()
    query = f"""
    SELECT DISTINCT telefono
    FROM inbound
    WHERE activo    = 1
      AND eliminado = 0
      AND Campana_id IN {filtro_sql}
    """
    s = pd.read_sql(query, engine)["telefono"]
    s = (s.astype(str).str.strip()
          .str.replace(r"\D", "", regex=True)
          .str.replace(r"^51", "", regex=True))
    return set(s[s.str.match(r"^9\d{8}$", na=False)])


# ─────────────────────────────────────────────
# 2. CLIENTES / OBLIGACIONES
# ─────────────────────────────────────────────
def get_clientes(campanas: tuple, ids=None) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    
    engine = get_engine()
    query = f"""
    SELECT
        obligacion.idObligacion,
        obligacion.deudor_id,
        deudor.documento           AS Doc_Cartera,
        deudor.tipo_doc            AS Tipo_Documento,
        deudor.razon_social        AS NombreDeudor,
        deudor.PrimerNombre        AS Nombre,
        deudor.sueldo              AS Sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        obligacion.moneda,
        IFNULL(obligacion.dias_mora, 0) AS dias_mora,

        MAX(obligacion.Capital) AS TotalCapital,
        MAX(obligacion.deuda_total) AS TotalDeuda,
        MAX(obligacion.deuda_vencida) AS DeudaVencida,
        obligacion.IdSegmento,
        obligacion.cosecha,
        MAX(oc.FechComp)           AS FechaCompra
    FROM obligacion
    INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
    LEFT JOIN obligacioncartera oc
        ON oc.NroOperacion = obligacion.nrooperacion
    WHERE obligacion.eliminado = 0
      AND obligacion.activo    = 1
      AND obligacion.campana_id IN {filtro_sql}
      {_filtro_ids('obligacion', ids)}
    GROUP BY
        obligacion.idObligacion,
        obligacion.deudor_id,
        deudor.documento,
        deudor.tipo_doc,
        deudor.razon_social,
        deudor.PrimerNombre,
        deudor.sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        obligacion.dias_mora,
        obligacion.IdSegmento,
        obligacion.cosecha
    """
    return pd.read_sql(query, engine)


# ─────────────────────────────────────────────
# 3. GESTIONES
# ─────────────────────────────────────────────
def _corte_gestiones() -> str:
    """TAREA-070: con EMPRESA_FECHA_NOCHE (corrida nocturna) solo entran las gestiones REGISTRADAS hasta las 23:59:59 de esa
    noche. Se corta por fecha_registro (fecha y hora) porque fecha_gestion no guarda la hora (00:00:00 en el 100 % de
    las filas, ANALISIS-009 Agente_Ejecutor-1); Cartera_A corta igual (app_modelo_cartera_a\\cartera_a\\extraer.py). Sin la variable, sin corte."""
    f = (os.environ.get("EMPRESA_FECHA_NOCHE") or "").strip()
    if not f:
        return ""
    datetime.strptime(f, "%Y-%m-%d")          # valida el formato (master_strategy ya lo validó)
    return f"AND gestion.fecha_registro <= '{f} 23:59:59'"


def get_gestiones(campanas: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    corte = _corte_gestiones()
    
    engine = get_engine()
    query = f"""
    SELECT
        deudor.documento           AS Doc_Cartera,
        MIN(resultado.codigo)      AS MejorCodigo,
        SUBSTRING_INDEX(
            GROUP_CONCAT(resultado.codigo
                         ORDER BY gestion.fecha_gestion DESC),
            ',', 1
        )                          AS UltimoCodigo,
        MAX(gestion.fecha_gestion) AS FechaUltimaGestion,
        COUNT(gestion.idGestion)   AS NroGestiones
    FROM gestion
    INNER JOIN campana
        ON campana.idCampana = gestion.Campana_id
       AND campana.idCampana IN {filtro_sql}
    INNER JOIN deudor
        ON deudor.idDeudor = gestion.Deudor_id
    INNER JOIN resultado
        ON resultado.idResultado = gestion.Resultado_id
    WHERE gestion.eliminado      = 0
      AND gestion.tipogestion_id IN (1, 3, 10, 13, 14, 15)
      AND gestion.fecha_gestion  >= DATE_FORMAT(CURRENT_DATE - INTERVAL 3 MONTH, '%%Y-%%m-01')
      {corte}
    GROUP BY
        deudor.documento
    """
    return pd.read_sql(query, engine)


# ─────────────────────────────────────────────
# 4. DATOS DEMOGRÁFICOS Y RUTINA (NUEVO)
# ─────────────────────────────────────────────
def get_demograficos(campanas: tuple, ids=None) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    
    engine = get_engine()
    # Nota: No llamamos 'sueldo' aquí porque ya lo traes en get_clientes()
    query = f"""
    SELECT DISTINCT
        d.documento AS Doc_Cartera,
        d.cargo_trab,
        d.conyuge AS info_patrimonial,
        d.sexo,
        TIMESTAMPDIFF(YEAR, d.fecha_nacimiento, CURDATE()) AS Edad
    FROM obligacion o
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    WHERE o.campana_id IN {filtro_sql}
      AND d.activo = 1 
      AND d.fallecido = 0
      {_filtro_ids('o', ids)}
    """
    return pd.read_sql(query, engine)



# ─────────────────────────────────────────────
# FUNCIONES PARA CALCULO DE NUEVO
# ─────────────────────────────────────────────
def get_campana_anterior(campana_actual_id):
    engine = get_engine()
    query = f"""
    SELECT ant.idCampana
    FROM campana act
    INNER JOIN campana ant
            ON ant.Cartera_id = act.Cartera_id
           AND ant.eliminado  = 0
           AND (ant.fecha_inicio < act.fecha_inicio
                OR (ant.fecha_inicio = act.fecha_inicio AND ant.idCampana < act.idCampana))
    WHERE act.idCampana = {campana_actual_id}
    ORDER BY ant.fecha_inicio DESC, ant.idCampana DESC
    LIMIT 1
    """
    res = pd.read_sql(query, engine)
    return res.iloc[0, 0] if not res.empty else None

def get_documentos_campana(campana_id):
    engine = get_engine()
    query = f"""
    SELECT DISTINCT d.documento
    FROM obligacion o
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    WHERE o.campana_id = {campana_id} AND o.eliminado = 0
    """
    s = pd.read_sql(query, engine)['documento']
    return set(s.astype(str).str.strip())

def _base_ilegible(p_base: str, e: Exception) -> None:
    print(f"\n❌ La base de teléfonos de Analista existe pero tu Python no la puede leer:\n   {p_base}\n   ({e})")
    if pd.__version__ != PANDAS_ESPERADO:
        print(f"   Tienes pandas {pd.__version__} y la base se maneja con {PANDAS_ESPERADO}.\n"
              f"   Arreglo: pip install -r requirements.txt  y vuelve a correr.")
    else:
        print("   Tu pandas es la correcta: puede que OneDrive no haya terminado de bajarla. Espera a que se\n"
              "   sincronice y vuelve a correr; si sigue, avisa a Analista.")
    print("   Mientras tanto PASOS 1 (alarmas y pagos) funciona normal.")


def main():
    _T0 = time.perf_counter()   # TAREA-079: tiempo total y por paso, para medir
    # 0. Campañas vigentes
    print("→ Cargando campañas vigentes...")
    df_cam = get_campanas(CARTERAS_ACTIVAS)
    
    # Validamos si la consulta devolvió datos para evitar errores
    if df_cam.empty:
        print("❌ No se encontraron campañas activas para las carteras indicadas. Deteniendo el proceso.")
        sys.exit(1)
        
    campanas_activas = tuple(df_cam["idCampana"].tolist())
    print(f"   Campañas activas: {campanas_activas}")
    print(df_cam.to_string(index=False))

    # Modo y base (TAREA-060)
    try:
        ruta_destino = sys.argv[1]
    except IndexError:
        print("❌ Error: No se proporcionó la ruta de destino. Ejecuta este script desde el archivo maestro.")
        sys.exit(1)
    # TAREA-075 (Analista 2026-11-04): esta es la versión del EQUIPO. Escribe solo en su carpeta propia y nunca arma ni
    # reemplaza la base de teléfonos.
    #   diario  -> carteras de cartera_config.CARTERAS_CON_BASE (Cartera_R 19): lee la base que publica Analista cada
    #              noche (EMPRESA_DIR_BASE_TELEFONOS, solo lectura) y baja de la BD solo lo del día.
    #   directo -> carteras chicas: baja los teléfonos directo de la BD en memoria; no guarda ninguna base.
    modo = (sys.argv[3] if len(sys.argv) > 3 else "diario").strip().lower()
    if modo == "completo":
        print("❌ Esta versión no baja ni reemplaza la base de teléfonos: la de Cartera_R la publica Analista cada noche.\n"
              "   Usa PASOS 2 (o PASOS 1 para solo alarmas y pagos).")
        sys.exit(1)
    if modo not in ("diario", "directo"):
        print(f"❌ Modo no válido: {modo!r}. Usa 'diario' (cartera con base de Analista) o 'directo' (cartera chica).")
        sys.exit(1)
    p_base = None
    if modo == "directo":
        print("\n→ Cartera chica: teléfonos directo de la BD (no se usa ni se guarda base de teléfonos)")
        _t0 = time.perf_counter()
        base = descargar_base(campanas_activas, df_cam)
        print(f"   Descarga directa: {time.perf_counter()-_t0:.0f} s")
        modo_real = "directo"
    else:
        p_base = ruta_base(ruta_destino, sys.argv[2], campanas_activas)
        if pd.__version__ != PANDAS_ESPERADO:
            print(f"⚠️ Tienes pandas {pd.__version__}; la base de teléfonos se maneja con {PANDAS_ESPERADO}. "
                  f"Corre: pip install -r requirements.txt")
        _t = time.perf_counter()
        try:
            base = cargar_base(p_base, campanas_activas)
        except BaseIlegible as e:
            _base_ilegible(p_base, e)
            sys.exit(3)
        if base is None:
            print(f"\n❌ No está la base de teléfonos de la campaña {campanas_activas}.\n"
                  f"   Se buscó en: {p_base}\n"
                  f"   La arma la noche de Analista (campaña nueva: desde la noche en que se sube).\n"
                  f"   Revisa que EMPRESA_DIR_BASE_TELEFONOS del .env apunte a ...\\BD_HISTORICO_Cartera_C\\ESTRATEGIA_DIARIA\n"
                  f"   y que OneDrive la tenga sincronizada. Mientras tanto PASOS 1 (alarmas y pagos) funciona normal.")
            sys.exit(4)
        modo_real = "diario"
        print(f"\n→ Base de teléfonos de Analista del {str(base.get('creada', ''))[:16].replace('T', ' ')}: "
              f"{len(base['tel']):,} filas (solo lectura; no se descargan teléfonos ni clientes) "
              f"({time.perf_counter()-_t:.1f} s)")

    # 1. Estado del día de las obligaciones (vivas, prioridad, Tipo_InicioGestion, montos...)
    print("→ Cargando estado del día de las obligaciones...")
    _t = time.perf_counter()
    df_est = get_estado_obligaciones(campanas_activas)
    print(f"   {len(df_est)} obligaciones vivas ({time.perf_counter()-_t:.1f} s)")
    conocidas = set(pd.to_numeric(base["cli"]["idObligacion"], errors="coerce").dropna().astype(int))
    nuevas = set(pd.to_numeric(df_est["idObligacion"], errors="coerce").dropna().astype(int)) - conocidas
    if nuevas:
        base = completar_base(base, campanas_activas, nuevas)
        guardar_altas(p_base, base)
    if modo_real == "diario":
        base = refrescar_gestionados(base, campanas_activas)   # TAREA-077: columnas de gestión al día
    _t = time.perf_counter()
    df_tel, df_cli = con_estado(base, df_est)
    print(f"   Estado del día aplicado ({time.perf_counter()-_t:.1f} s)")
    df_demo = base["demo"].copy()

    # 2. Inbound (se recalcula cada día: cambia con los entrantes)
    _t = time.perf_counter()
    inb = get_inbound(campanas_activas)
    df_tel["inbound"] = df_tel["Numero"].isin(inb).astype("int8")
    print(f"→ Inbound: {int(df_tel['inbound'].sum()):,} de {len(df_tel):,} filas ({time.perf_counter()-_t:.1f} s)")

    # 3. Gestiones
    print("→ Cargando gestiones...")
    _t = time.perf_counter()
    df_ges = get_gestiones(campanas_activas)
    print(f"   {len(df_ges)} clientes con gestiones ({time.perf_counter()-_t:.1f} s)")
    _t_armado = time.perf_counter()
    print(f"   Modo: {modo_real} | teléfonos {len(df_tel):,} filas | obligaciones {len(df_cli):,}")

    # ── Merge 1: teléfonos + clientes
    df = df_tel.merge(df_cli, on="idObligacion", how="left")

    # ── Merge 2: + gestiones
    df["Doc_Cartera"]     = df["Doc_Cartera"].astype(str).str.strip()
    df_ges["Doc_Cartera"] = df_ges["Doc_Cartera"].astype(str).str.strip()
    df = df.merge(df_ges, on="Doc_Cartera", how="left")

    # -- NUEVO: Merge 4: + demográficos --
    df_demo["Doc_Cartera"] = df_demo["Doc_Cartera"].astype(str).str.strip()
    df = df.merge(df_demo, on="Doc_Cartera", how="left")

    # ── Merge 3: + nombre de cartera y mes
    df = df.merge(
        df_cam[["idCampana", "idCartera", "Cartera", "Mes"]],
        left_on="campana_id_x",
        right_on="idCampana",
        how="left"
    ).drop(columns=["idCampana", "campana_id_y"])
    df = df.rename(columns={"campana_id_x": "campana_id"})

    if "moneda_x" in df.columns:
        df = df.rename(columns={"moneda_x": "moneda"})
        if "moneda_y" in df.columns:
            df = df.drop(columns=["moneda_y"])

    # [NUEVO] Cálculo de clientes nuevos para CARTERA_B Castigo (50). Los documentos de la campaña anterior se guardan
    # en la base (no cambian dentro del mes).
    es_50 = pd.to_numeric(df["idCartera"], errors="coerce").eq(50)
    if es_50.any():
        df["NUEVO"] = ""
        ant = base.get("anterior")
        if ant is None:
            print("   [Aviso] Hay 0 o más de 1 campaña activa para la cartera 50 (o falló la consulta). No se calcula NUEVO.")
        elif ant["id_anterior"] is None:
            print("   [Aviso] No hay campaña anterior para la cartera 50.")
        elif not ant["docs"]:
            print("   [Aviso] La campaña anterior de la cartera 50 no tiene documentos.")
        else:
            docs_ant = ant["docs"]
            df.loc[es_50, "NUEVO"] = df.loc[es_50, "Doc_Cartera"].isin(docs_ant).map({True: "NO", False: "SI"})
            n_si = df.loc[es_50 & (df["NUEVO"] == "SI"), "Doc_Cartera"].nunique()
            n_no = df.loc[es_50 & (df["NUEVO"] == "NO"), "Doc_Cartera"].nunique()
            print(f"   Cartera 50: Campaña anterior {ant['id_anterior']} ({len(docs_ant):,} docs). Clientes únicos: {n_si:,} SI / {n_no:,} NO")
            if n_si > 0 and n_no == 0:
                print("   [Aviso] Todos los clientes de la 50 salieron como NUEVO='SI' (100%). Podría haber un problema con el formato del DNI.")

    print(f"\n→ Base final: {len(df)} filas | {df['idObligacion'].nunique()} obligaciones únicas "
          f"(armado: {time.perf_counter()-_t_armado:.1f} s)")
    _t_armado = time.perf_counter()

    # ── Columnas calculadas ──
    df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce", format="mixed", dayfirst=True)
    df["anio_castigo"] = df["fecha_vencimiento"].dt.year

    # ── BASE DE SEGMENTACION (columna paralela, NO reemplaza ningun monto real) ──
    # Cada cartera se segmenta por lo que de verdad se cobra:
    #   · ACTIVA (44): la DEUDA VENCIDA. El capital aqui es el saldo del prestamo
    #     vivo (mediana S/ X) y lo cobrable es la cuota vencida (mediana S/ X):
    #     el 0.72%. Segmentar por capital metia al 94% en el tramo mas alto.
    #   · El resto (castigo): el CAPITAL, como siempre. Ahi el capital SI es lo que
    #     se cobra y los cortes historicos siguen valiendo. (TAREA-034)
    #
    # Se solariza porque los cortes estan en soles y los montos vienen en moneda de
    # origen. `idCartera` se compara numerico: si llegara como texto, un `== 44`
    # fallaria en silencio y toda ACTIVA se segmentaria por capital sin aviso.
    es_activa = pd.to_numeric(df["idCartera"], errors="coerce").eq(44)
    base = np.where(es_activa, df["DeudaVencida"], df["TotalCapital"])
    if "moneda" in df.columns:
        df["MontoSegmentacion"] = solarizar(base, df["moneda"])
    else:
        print("   [Aviso] sin columna `moneda`: la segmentacion no se solariza.")
        df["MontoSegmentacion"] = base
    # Que quede escrito en el CSV de donde salio cada valor: la columna significa
    # cosas distintas segun la cartera y eso no puede quedar implicito.
    df["BaseSegmentacion"] = np.where(es_activa, "DeudaVencida", "TotalCapital")

    # Cortes por cartera. El texto del rango va en la etiqueta a proposito: asi
    # nadie confunde una escala con la otra al ver la pildora en el dashboard.
    CORTES_ACTIVA  = [100, 250, 500, 1000, 2000]     # deuda vencida
    CORTES_CASTIGO = [500, 1000, 3000, 5000, 15000]  # capital (los de siempre)
    # La etiqueta del vacio tambien va por cartera: en castigo se mantiene el texto
    # historico para no cambiarle NADA a las carteras que no son ACTIVA.
    VACIO_ACTIVA, VACIO_CASTIGO = "0.- [Sin Monto]", "0.- [Sin Capital]"

    def _etiquetas(cortes):
        out, previo = [], 0
        for i, c in enumerate(cortes, start=1):
            out.append(f"{i}.- [{previo if previo == 0 else previo + 1} - {c}]")
            previo = c
        out.append(f"{len(cortes) + 1}.- [+{cortes[-1]}]")
        return out

    m = df["MontoSegmentacion"]
    # Sin monto: antes caian al tramo mas alto y encabezaban el orden de prioridad.
    df["RangoCapital"] = VACIO_CASTIGO
    for mascara, cortes, vacio in ((es_activa, CORTES_ACTIVA, VACIO_ACTIVA),
                                   (~es_activa, CORTES_CASTIGO, VACIO_CASTIGO)):
        if not mascara.any():
            continue
        tramos = pd.cut(m[mascara], bins=[-np.inf] + cortes + [np.inf],
                        labels=_etiquetas(cortes))
        df.loc[mascara, "RangoCapital"] = tramos.astype(object).fillna(vacio)

    n_act = int(es_activa.sum())
    n_dol = int(df["moneda"].astype(str).str.strip().str.upper().str.startswith("D").sum()) \
        if "moneda" in df.columns else 0
    print(f"   Segmentacion: {n_act:,} filas de ACTIVA por DeudaVencida | "
          f"{len(df) - n_act:,} por TotalCapital | {n_dol:,} en dolares al TC {TC_USD_SOLES}")

    df = df.sort_values(by=["RangoCapital", "MontoSegmentacion"], ascending=[False, False])
    
    for col in ["MejorCodigo", "UltimoCodigo"]:
        if col in df.columns:
            df[col] = df[col].replace("", pd.NA).fillna(1157)

    print(f"   Columnas calculadas y orden ({time.perf_counter()-_t_armado:.1f} s)")

    # ── Ranking de teléfonos de la noche (TAREA-077: solo RANKING_DESDE_BD, 19 y 50) ──
    # TAREA-079: en Cartera_R (con base de Analista) se lee del archivo que deja la noche junto a la base.
    if set(CARTERAS_ACTIVAS) <= RANKING_DESDE_BD:
        p_rank = ruta_ranking(p_base, sys.argv[2], campanas_activas) if p_base else None
        df = agregar_ranking_noche(df, p_rank, espera_archivo=p_base is not None)

    # ── Orden final de columnas ──
    cols_orden = [
        "idObligacion", "Doc_Cartera","Operador_id","producto","moneda","nrooperacion","operacion","NombreDeudor","Nombre",
        "Cartera", "Mes", "desc_campania", "monto_campania",
        "TotalCapital", "TotalDeuda", "DeudaVencida", "MontoSegmentacion", "BaseSegmentacion", "RangoCapital", "Sueldo",
        "Numero", "Contacto", "tipoCtobusqueda", "idTelefono",
        "MejorEstadoContacto", "MejorCodigoGestion", "MejorResultadoGestion",
        "NroGest_CallTel", "plan_regulador", "fecha_vencimiento", "anio_castigo",
        "MejorCodigo", "UltimoCodigo", "FechaUltimaGestion", "NroGestiones","Tipo_InicioGestion","IdSegmento",
        "FechaCompra",
        "campana_id","idCartera","cosecha",
        # --- NUEVAS VARIABLES PREDICTIVAS ---
        "cargo_trab", "info_patrimonial", "sexo", "Edad",
        "PLAZO", "ORIGEN", "solicitud_credito", "anio_enriquecimiento", "inbound", "prioridad", "Score", "dias_mora",
        "Score_Numero", "Rank",   # TAREA-077: ranking de teléfonos de la noche (solo 19 y 50)
        "NUEVO"
    ]
    cols_finales = [c for c in cols_orden if c in df.columns]
    df = df[cols_finales]

    # --- GUARDADO DEL ARCHIVO EXCEL ---
    nombre_archivo = "telefono_manejo.csv"
    ruta_completa = os.path.join(ruta_destino, nombre_archivo)

    print("  📊 Guardando Dataset en CSV (puede tomar unos segundos)...")
    _t = time.perf_counter()
    df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")

    print(f"✅ Filtrado completado: {len(df):,} registros guardados en {ruta_completa} "
          f"(guardado: {time.perf_counter()-_t:.1f} s)")

    # TAREA-077: en 19 y 50 el ranking ya viene en telefono_manejo.csv. Si en esta carpeta quedó un
    # telefono_manejo_scoring_tel.csv de antes (score_telefono_bd.py o el 03), el dashboard abriría ese archivo viejo:
    # se le cambia el nombre (no se borra).
    if set(CARTERAS_ACTIVAS) <= RANKING_DESDE_BD:
        viejo = os.path.join(ruta_destino, "telefono_manejo_scoring_tel.csv")
        if os.path.isfile(viejo):
            destino = f"{viejo}.viejo_{datetime.now():%H%M%S}"
            try:
                os.replace(viejo, destino)
                print(f"   (telefono_manejo_scoring_tel.csv de antes renombrado a {os.path.basename(destino)}: "
                      f"el dashboard usa telefono_manejo.csv)")
            except OSError as e:
                print(f"   [Aviso] No se pudo renombrar telefono_manejo_scoring_tel.csv ({e}). Ciérralo y sácalo de la "
                      f"carpeta: si no, el dashboard abre ese archivo viejo.")
    print(f"⏱️  telefonos1.py: {time.perf_counter()-_T0:.0f} s en total")


if __name__ == "__main__":
    main()
