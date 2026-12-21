import pandas as pd
import numpy as np
from db_config import get_engine
import sys
import os
import time
import pickle
from datetime import datetime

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
    """Ruta de la base: carpeta del mes (ESTRATEGIA_DIARIA, AAAA-MM) / _base_telefonos / base_<cartera>_<campañas>.pkl."""
    carpeta = os.path.join(os.path.dirname(os.path.abspath(ruta_destino)), "_base_telefonos")
    otra = (os.environ.get("EMPRESA_DIR_BASE_TELEFONOS") or "").strip()   # opcional: guardar la base fuera de OneDrive
    if otra:
        carpeta = os.path.join(otra, os.path.basename(os.path.dirname(os.path.abspath(ruta_destino))))
    camp = "-".join(str(int(c)) for c in sorted(campanas))
    return os.path.join(carpeta, f"base_{cartera.replace(',', '-')}_{camp}.pkl")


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


def guardar_base(ruta: str, base: dict) -> None:
    """Base completa (una vez por campaña). Deja vacío el archivo de altas de esa campaña."""
    principal = {k: v for k, v in base.items() if k != "altas"}
    _escribir_pkl(ruta, principal)
    _escribir_pkl(ruta_altas(ruta), {"version": VERSION_BASE, "campanas": base["campanas"], "tel": None, "cli": None,
                                     "demo": None})
    print(f"   Base guardada: {ruta} ({len(base['tel']):,} filas de teléfonos, {len(base['cli']):,} obligaciones)")


def guardar_altas(ruta: str, base: dict) -> None:
    """Solo las obligaciones nuevas de la campaña (archivo chico); la base grande no se vuelve a escribir."""
    altas = base["altas"]
    _escribir_pkl(ruta_altas(ruta), {"version": VERSION_BASE, "campanas": base["campanas"], **altas,
                                     "actualizada": datetime.now().isoformat(timespec="seconds")})
    print(f"   Altas guardadas: {ruta_altas(ruta)} ({len(altas['cli']):,} obligaciones nuevas en la campaña)")


def cargar_base(ruta: str, campanas: tuple):
    """La base guardada de esas campañas más sus altas, o None si no existe o no sirve (versión o campañas
    distintas)."""
    if not os.path.isfile(ruta):
        return None
    try:
        base = _leer_pkl(ruta)
    except Exception as e:
        print(f"   [Aviso] No se pudo leer la base {ruta}: {e}")
        return None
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
    df_tel = get_telefonos(campanas).drop(columns=["inbound"], errors="ignore")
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
        tel.append(get_telefonos(campanas, lote).drop(columns=["inbound"], errors="ignore"))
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
        nuevos = pd.concat([get_telefonos(campanas, obl[i:i + 1000]).drop(columns=["inbound"], errors="ignore")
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


def get_telefonos(campanas: tuple, ids=None) -> pd.DataFrame:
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
    df = df[df["Numero"].str.match(r"^9\d{8}$", na=False)]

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

# ─────────────────────────────────────────────
# PIPELINE PRINCIPAL (Orquestación)
# ─────────────────────────────────────────────
def main():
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
    modo = (sys.argv[3] if len(sys.argv) > 3 else "diario").strip().lower()
    if modo not in ("diario", "completo"):
        print(f"❌ Modo no válido: {modo!r}. Usa 'diario' o 'completo'.")
        sys.exit(1)
    p_base = ruta_base(ruta_destino, sys.argv[2], campanas_activas)
    base = cargar_base(p_base, campanas_activas) if modo == "diario" else None
    if modo == "diario" and base is None:
        print(f"\n→ No hay base de teléfonos de las campañas {campanas_activas}: se hace la descarga completa (una vez por campaña).")
    if base is None:
        base = descargar_base(campanas_activas, df_cam)
        guardar_base(p_base, base)
        modo_real = "completo"
    else:
        modo_real = "diario"
        print(f"\n→ Base de teléfonos del {base['creada'][:16].replace('T', ' ')}: {len(base['tel']):,} filas "
              f"(sin descargar teléfonos ni clientes)")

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
    df_tel, df_cli = con_estado(base, df_est)
    df_demo = base["demo"].copy()

    # 2. Inbound (se recalcula cada día: cambia con los entrantes)
    _t = time.perf_counter()
    inb = get_inbound(campanas_activas)
    df_tel["inbound"] = df_tel["Numero"].isin(inb).astype("int8")
    print(f"→ Inbound: {int(df_tel['inbound'].sum()):,} de {len(df_tel):,} filas ({time.perf_counter()-_t:.1f} s)")

    # 3. Gestiones
    print("→ Cargando gestiones...")
    df_ges = get_gestiones(campanas_activas)
    print(f"   {len(df_ges)} clientes con gestiones")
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

    print(f"\n→ Base final: {len(df)} filas | {df['idObligacion'].nunique()} obligaciones únicas")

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
        "NUEVO"
    ]
    cols_finales = [c for c in cols_orden if c in df.columns]
    df = df[cols_finales]

    # --- GUARDADO DEL ARCHIVO EXCEL ---
    nombre_archivo = "telefono_manejo.csv"
    ruta_completa = os.path.join(ruta_destino, nombre_archivo)

    print("  📊 Guardando Dataset en CSV (puede tomar unos segundos)...")
    df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")

    print(f"✅ Filtrado completado: {len(df):,} registros guardados en {ruta_completa}")


if __name__ == "__main__":
    main()
