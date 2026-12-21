# -*- coding: utf-8 -*-
"""Evaluación por rango de monto campaña · COD_AX-CARTERA_A (57): página local con datos en vivo de bd_crm.

Equipo, 2026-11-17, pedido de Analista. Doble clic en «Abrir Evaluacion por Rango.vbs»: se abre http://127.0.0.1:5005/.
El botón «Actualizar desde la BD» corre las mismas consultas del Informe de KPIs (solo SELECT, sesión de solo
lectura) con la conexión del .env de KPI_Gestiones_diaria (no se copia ni se muestra) y guarda los datos dentro de
«Evaluacion por Rango.html», que así también se puede abrir sin conexión con lo último que se trajo.
El programa se apaga solo unos segundos después de cerrar la pestaña (5 minutos si el navegador se cae).
"""
import argparse
import datetime
import json
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

import pandas as pd

CARPETA = Path(__file__).resolve().parent
PAGINA = CARPETA / "Evaluacion por Rango.html"
PLANTILLA = CARPETA / "Evaluacion por Rango.plantilla.html"   # versión sin datos que trae el repo
if not PAGINA.exists() and PLANTILLA.exists():
    import shutil; shutil.copyfile(PLANTILLA, PAGINA)
ENV_RUTAS = [CARPETA / ".env", CARPETA.parents[1] / "05_kpi_reportes" / "kpi_gestiones_diaria" / ".env"]   # el primero que exista
LOG = CARPETA / "evaluacion_rango.log"
PUERTO = 5005
CARTERA = 57                                   # COD_AX-Cartera_A
N_CAMPANAS = 2                                 # la campaña más reciente y la anterior (para comparar)
TIPOS_GESTION = (1, 3, 8, 10, 13, 14, 15)      # los mismos del Informe de KPIs
TIPO_CAMBIO_USD = 3.5                          # obligaciones en dólares (moneda 'D') a soles
CONTACTADO = "Contacto Directo"
MARCA_DATOS = '<script id="datos" type="application/json">'
# Fotos del modelo (las listas P1–P4 de cada día). La ruta sale de Evolucion_Cuadrantes\config_evolucion.json
# (modelo_cartera_a > fotos); si no está, se usa la de siempre.
CONFIG_EVOLUCION = CARPETA.parent / "evolucion_cuadrantes" / "config_evolucion.json"
FOTOS_DEFECTO = Path(r"C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\app_modelo_cartera_a\salidas\oficial\fotos")
NOCHE_DESDE = "2026-11-02"   # desde esta fecha la lista oficial es la de la noche; antes, la de la tarde (16:00)
PRIO_CODIGO = {"P1": 1, "P2": 2, "P3": 3, "P4": 4, "PAGO_EN_EL_MES": 5}   # 6 = no está en la lista; 0 = sin lista ese día


def log(msg: str) -> None:
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


# --------------------------------------------------------------------------- conexión (igual que el Informe de KPIs)
def leer_env() -> dict:
    for ruta in ENV_RUTAS:
        if ruta.exists():
            valores = {}
            for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
                linea = linea.strip()
                if not linea or linea.startswith("#") or "=" not in linea:
                    continue
                clave, _, valor = linea.partition("=")
                valores[clave.strip()] = valor.strip().strip("'\"")
            return valores
    return {}


def conectar():
    import pymysql
    env = leer_env()

    def var(nombre, defecto=""):
        return os.environ.get(nombre) or env.get(nombre, defecto)

    faltan = [k for k in ("DB_HOST", "DB_USER", "DB_PASSWORD") if not var(k)]
    if faltan:
        raise RuntimeError("Faltan datos de conexión (" + ", ".join(faltan) + "). Se buscan en: " +
                           " o ".join(str(r) for r in ENV_RUTAS))
    conn = pymysql.connect(host=var("DB_HOST"), port=int(var("DB_PORT", "3306") or 3306), user=var("DB_USER"),
                           password=var("DB_PASSWORD"), database=var("DB_NAME", "bd_crm") or "bd_crm",
                           charset="utf8mb4", connect_timeout=15)
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
    except Exception:   # si la BD no lo admite, igual solo se corren SELECT
        pass
    return conn


def consultar(conn, sql: str, params: tuple) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columnas = [c[0] for c in cur.description]
        return pd.DataFrame(list(cur.fetchall()), columns=columnas)


def marcas(n: int) -> str:
    return ", ".join(["%s"] * n)


# --------------------------------------------------------------------------- consultas (las del Informe de KPIs)
SQL_CAMPANAS = """
    SELECT ca.idCampana, ca.nombre AS Campana, ca.fecha_inicio, ca.fecha_fin, ca.activo
    FROM campana ca
    WHERE ca.Cartera_id = %s AND ca.eliminado = 0
    ORDER BY ca.fecha_inicio DESC, ca.idCampana DESC
    LIMIT %s
"""


def consultar_bd(conn) -> dict:
    camp = consultar(conn, SQL_CAMPANAS, (CARTERA, N_CAMPANAS))
    if camp.empty:
        raise RuntimeError(f"No hay campañas de la cartera {CARTERA} en Crm_Sistema.")
    ids = [int(x) for x in camp["idCampana"]]
    desde = pd.to_datetime(camp["fecha_inicio"]).min().normalize().strftime("%Y-%m-%d")
    hasta_excl = (pd.Timestamp.now().normalize() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    tipos = marcas(len(TIPOS_GESTION))
    G = consultar(conn, f"""
        SELECT STRAIGHT_JOIN gestion.Deudor_id, gestion.Gestor_id AS Agente_id, gestion.fecha_gestion,
               contactabilidad.descripcion AS estado_contabilidad, gestion.origenCrm_Sistema_id AS origen
        FROM gestion
        INNER JOIN campana ON campana.idCampana = gestion.Campana_id
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        INNER JOIN tipogestion ON tipogestion.idtipogestion = gestion.tipogestion_id
        INNER JOIN resultado ON resultado.idResultado = gestion.Resultado_id
        INNER JOIN contactabilidad ON contactabilidad.idContactabilidad = resultado.Contactabilidad_id
        WHERE gestion.eliminado = 0
          AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
          AND gestion.cartera_id IN (%s) AND gestion.tipogestion_id IN ({tipos})
        """, (desde, hasta_excl, CARTERA, *TIPOS_GESTION))
    K = consultar(conn, """
        SELECT STRAIGHT_JOIN compromiso.Deudor_id, compromiso.Gestor_id AS Agente_id, compromiso.monto,
               gestion.fecha_gestion, gestion.origenCrm_Sistema_id AS origen
        FROM gestion
        INNER JOIN compromiso ON compromiso.Gestion_id = gestion.idGestion
        INNER JOIN campana ON campana.idCampana = compromiso.Campana_id
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        WHERE campana.cartera_id IN (%s) AND compromiso.eliminado = 0
          AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
        """, (CARTERA, desde, hasta_excl))
    P = consultar(conn, """
        SELECT pago.Deudor_id, pago.Gestor_id AS Agente_id, pago.fecha_pago, pago.importe_mn AS importe
        FROM pago
        INNER JOIN campana ON campana.idCampana = pago.Campana_id
        INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
        WHERE pago.eliminado = 0
          AND pago.fecha_pago >= %s AND pago.fecha_pago < %s
          AND cartera.idcartera IN (%s)
        """, (desde, hasta_excl, CARTERA))
    Agente_Ejecutor = consultar(conn, f"""
        SELECT persona.idPersona AS idAgente, MAX(persona.PrimNomyApePat) AS nombre_apellido
        FROM campana_gestor
        INNER JOIN persona ON persona.idPersona = campana_gestor.Persona_id
        WHERE campana_gestor.campana_id IN ({marcas(len(ids))})
        GROUP BY persona.idPersona
        """, tuple(ids))
    OB = consultar(conn, f"""
        SELECT STRAIGHT_JOIN obligacion.Campana_id AS campana_id, obligacion.Deudor_id AS deudor_id,
               obligacion.moneda, obligacion.capital, obligacion.monto_campania, obligacion.cosecha,
               obligacion.Tipo_InicioGestion
        FROM obligacion
        INNER JOIN campana ON campana.idCampana = obligacion.Campana_id
        INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
        WHERE obligacion.eliminado = 0 AND obligacion.Campana_id IN ({marcas(len(ids))})
        """, tuple(ids))
    deudores = sorted(int(x) for x in pd.to_numeric(OB["deudor_id"], errors="coerce").dropna().unique())
    partes = []
    for i in range(0, len(deudores), 2000):   # teléfonos: solo conteos, por lotes (misma consulta de Agente_Ejecutor, ANALISIS-065)
        bloque = deudores[i:i + 2000]
        partes.append(consultar(conn, f"""
            SELECT Deudor_id AS deudor_id, SUM(activo = 1) AS n_tel_activos
            FROM telefono WHERE eliminado = 0 AND Deudor_id IN ({marcas(len(bloque))}) GROUP BY Deudor_id
            """, tuple(bloque)))
    TEL = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["deudor_id", "n_tel_activos"])
    return {"camp": camp, "ob": OB, "G": G, "K": K, "P": P, "Agente_Ejecutor": Agente_Ejecutor, "tel": TEL}


# --------------------------------------------------------------------------- de las consultas a los datos de la página
def _moda(s: pd.Series):
    s = s.dropna()
    if s.empty:
        return -1
    vc = s.value_counts()
    return int(sorted(vc[vc == vc.max()].index.tolist(), key=str)[0])


def _min_texto(s: pd.Series):
    s = s.dropna().astype(str).str.strip()
    s = s[s != ""]
    return s.min() if not s.empty else None


def _rango(x) -> int:
    if pd.isna(x):
        return 0
    for tope, r in ((500, 1), (1000, 2), (3000, 3), (5000, 4), (15000, 5)):
        if x <= tope:
            return r
    return 6


def _limpiar(df: pd.DataFrame, col_fecha: str) -> pd.DataFrame:
    df = df.copy()
    for c in ("Deudor_id", "Agente_id"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["dia"] = pd.to_datetime(df[col_fecha], errors="coerce").dt.normalize()
    df = df.dropna(subset=["Deudor_id", "Agente_id", "dia"])
    df[["Deudor_id", "Agente_id"]] = df[["Deudor_id", "Agente_id"]].astype("int64")
    return df


def carpeta_fotos():
    """Carpeta de las fotos del modelo: la de config_evolucion.json o la de siempre; None si no existe."""
    try:
        if CONFIG_EVOLUCION.exists():
            ruta = json.loads(CONFIG_EVOLUCION.read_text(encoding="utf-8-sig")).get("modelo_cartera_a", {}).get("fotos")
            if ruta and Path(ruta).is_dir():
                return Path(ruta)
    except Exception:
        pass
    return FOTOS_DEFECTO if FOTOS_DEFECTO.is_dir() else None


def listas_oficiales(carpeta, campanas) -> pd.DataFrame:
    """Listas del modelo de las campañas pedidas. Antes de NOCHE_DESDE vale la de la tarde; desde esa fecha, la de la
    noche. La lista del día D rige desde D + 1 (la estrategia del día siguiente). Sin las repeticiones."""
    filas = []
    for ruta in sorted(Path(carpeta).glob("foto_*.csv")):
        partes = ruta.stem.split("_")   # foto, campaña, fecha[, tarde[, repeticion, hora]]
        if len(partes) < 3 or "repeticion" in partes or partes[1] not in campanas:
            continue
        try:
            fecha = pd.Timestamp(partes[2])
        except ValueError:
            continue
        turno = "tarde" if "tarde" in partes else "noche"
        if (turno == "tarde") != (fecha < pd.Timestamp(NOCHE_DESDE)):
            continue
        filas.append({"camp": partes[1], "fecha": fecha, "turno": turno, "vigente": fecha + pd.Timedelta(days=1), "ruta": ruta})
    return pd.DataFrame(filas, columns=["camp", "fecha", "turno", "vigente", "ruta"])


def prioridad_del_dia(filas: pd.DataFrame, periodos: dict, listas: pd.DataFrame) -> pd.Series:
    """Código de prioridad de cada fila (columnas dia, Deudor_id): la del cliente en la lista vigente ese día, de la
    campaña de ese día. 1–4 = P1–P4, 5 = pagó en el mes, 6 = no está en la lista, 0 = no había lista ese día."""
    cod = pd.Series(0, index=filas.index, dtype="int64")
    if listas.empty or filas.empty:
        return cod
    for c, (ini, fin) in periodos.items():
        ls = listas[listas["camp"] == c].sort_values("vigente").reset_index(drop=True)
        for k, L in ls.iterrows():
            hasta = ls["vigente"].iloc[k + 1] if k + 1 < len(ls) else fin + pd.Timedelta(days=1)
            m = (filas["dia"] >= max(L["vigente"], ini)) & (filas["dia"] < hasta) & (filas["dia"] <= fin)
            if not m.any():
                continue
            f = pd.read_csv(L["ruta"], dtype=str, usecols=["deudor_id", "prioridad"], encoding="utf-8-sig")
            mapa = dict(zip(pd.to_numeric(f["deudor_id"], errors="coerce"), f["prioridad"].str.strip().map(PRIO_CODIGO)))
            cod[m] = filas.loc[m, "Deudor_id"].map(lambda d: mapa.get(d, 6)).fillna(6).astype("int64")
    return cod


def armar_datos(camp, ob, G, K, P, Agente_Ejecutor, corte: str, fuente: str, modo: str = "bd", origen_promesas: bool = True,
                fotos=None, tel=None) -> dict:
    camp = camp.copy()
    camp["idCampana"] = pd.to_numeric(camp["idCampana"]).astype(int)
    camp["ini"] = pd.to_datetime(camp["fecha_inicio"]).dt.normalize()
    camp["fin"] = pd.to_datetime(camp["fecha_fin"]).dt.normalize()

    ob = ob.copy()
    ob["campana_id"] = pd.to_numeric(ob["campana_id"]).astype(int)
    ob["deudor_id"] = pd.to_numeric(ob["deudor_id"]).astype("int64")
    dolares = ob["moneda"].astype(str).str.strip().str.upper().eq("D")
    for c in ("capital", "monto_campania"):
        v = pd.to_numeric(ob[c], errors="coerce").fillna(0.0)
        ob[c + "_s"] = v.where(~dolares, v * TIPO_CAMBIO_USD)
    ob["Tipo_InicioGestion"] = pd.to_numeric(ob["Tipo_InicioGestion"], errors="coerce")
    grupos = ob.groupby(["campana_id", "deudor_id"], sort=True)
    cli = grupos.agg(capital=("capital_s", "sum"), mc=("monto_campania_s", "sum")).reset_index()
    cli["cosecha"] = grupos["cosecha"].agg(_min_texto).values
    cli["tipo"] = grupos["Tipo_InicioGestion"].agg(_moda).values

    G = _limpiar(G, "fecha_gestion")
    K = _limpiar(K, "fecha_gestion")
    P = _limpiar(P, "fecha_pago")
    G["cd"] = G["estado_contabilidad"].astype(str).str.strip().eq(CONTACTADO).astype(int)
    G["origen"] = pd.to_numeric(G["origen"], errors="coerce").fillna(0).astype(int)
    K["origen"] = pd.to_numeric(K["origen"], errors="coerce").fillna(0).astype(int)
    K["monto"] = pd.to_numeric(K["monto"], errors="coerce").fillna(0.0)
    P["importe"] = pd.to_numeric(P["importe"], errors="coerce").fillna(0.0)

    fechas = [camp["ini"].min()] + [df["dia"].min() for df in (G, K, P) if not df.empty]
    base = min(fechas)
    ids = sorted(set(cli["deudor_id"]) | set(G["Deudor_id"]) | set(K["Deudor_id"]) | set(P["Deudor_id"]))
    ix = {d: i for i, d in enumerate(ids)}
    cosechas = sorted(cli["cosecha"].dropna().unique().tolist())
    cix = {c: i for i, c in enumerate(cosechas)}

    activos = {}
    if tel is not None and len(tel):
        activos = dict(zip(pd.to_numeric(tel["deudor_id"], errors="coerce"), pd.to_numeric(tel["n_tel_activos"], errors="coerce").fillna(0)))
    datos_camp = {}
    for c, s in cli.groupby("campana_id"):
        datos_camp[str(c)] = {
            "idx": [ix[d] for d in s["deudor_id"]],
            "rmc": [_rango(x) for x in s["mc"]],
            "cos": [cix.get(x, -1) if x is not None else -1 for x in s["cosecha"]],
            "tipo": [int(x) for x in s["tipo"]],
            "mc": [round(float(x), 2) for x in s["mc"]],
            "cap": [round(float(x), 2) for x in s["capital"]],
        }
        if tel is not None:   # 1 = tiene al menos un teléfono activo en Crm_Sistema
            datos_camp[str(c)]["tel"] = [1 if activos.get(d, 0) > 0 else 0 for d in s["deudor_id"]]
    gg = G.groupby(["dia", "Deudor_id", "Agente_id", "cd", "origen"]).size().reset_index(name="n")
    periodos = {str(int(r.idCampana)): (r.ini, r.fin) for r in camp.itertuples()}
    listas = listas_oficiales(fotos, set(periodos)) if fotos else pd.DataFrame(columns=["camp", "vigente"])
    gg["prio"] = prioridad_del_dia(gg, periodos, listas)
    K["prio"] = prioridad_del_dia(K, periodos, listas)
    P["prio"] = prioridad_del_dia(P, periodos, listas)
    dia = lambda serie: ((serie - base).dt.days).astype(int)
    filas_G = [[int(a), ix[b], int(c), int(d), int(o), int(n), int(q)]
               for a, b, c, d, o, n, q in zip(dia(gg["dia"]), gg["Deudor_id"], gg["Agente_id"], gg["cd"], gg["origen"], gg["n"], gg["prio"])]
    filas_K = [[int(a), ix[b], int(c), round(float(m), 2), int(o) if origen_promesas else None, int(q)]
               for a, b, c, m, o, q in zip(dia(K["dia"]), K["Deudor_id"], K["Agente_id"], K["monto"], K["origen"], K["prio"])]
    filas_P = [[int(a), ix[b], int(c), round(float(m), 2), int(q)]
               for a, b, c, m, q in zip(dia(P["dia"]), P["Deudor_id"], P["Agente_id"], P["importe"], P["prio"])]

    nombres = {}
    for i, n in zip(pd.to_numeric(Agente_Ejecutor["idAgente"], errors="coerce"), Agente_Ejecutor["nombre_apellido"]):
        if pd.notna(i) and isinstance(n, str) and n.strip():
            nombres[str(int(i))] = n.strip()
    for a in {r[2] for r in filas_G + filas_K + filas_P}:
        nombres.setdefault(str(a), f"Agente {a}")

    campanas = {str(int(r.idCampana)): {"nombre": str(r.Campana).strip(), "desde": r.ini.strftime("%Y-%m-%d"),
                                         "hasta": r.fin.strftime("%Y-%m-%d")} for r in camp.itertuples()}
    dias_datos = [r[0] for r in filas_G + filas_K + filas_P]
    ultimo = (base + pd.Timedelta(days=max(dias_datos))) if dias_datos else pd.Timestamp(corte[:10])
    return {
        "meta": {"corte": corte, "base": base.strftime("%Y-%m-%d"), "fuente": fuente, "modo": modo,
                 "campanas": campanas, "ultimo_dia": ultimo.strftime("%Y-%m-%d"), "tipos": list(TIPOS_GESTION),
                 "origen_promesas": bool(origen_promesas),
                 "prio": {"ok": not listas.empty, "listas": int(len(listas)), "noche_desde": NOCHE_DESDE,
                          "carpeta": str(fotos) if fotos else None}},
        "cosechas": cosechas, "agentes": nombres, "camp": datos_camp, "G": filas_G, "K": filas_K, "P": filas_P,
    }


def guardar_en_pagina(datos: dict) -> None:
    html = PAGINA.read_text(encoding="utf-8")
    i = html.index(MARCA_DATOS) + len(MARCA_DATOS)
    j = html.index("</script>", i)
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tmp = PAGINA.with_name(PAGINA.name + ".tmp")
    tmp.write_text(html[:i] + texto + html[j:], encoding="utf-8")
    os.replace(tmp, PAGINA)


def traer_de_bd() -> dict:
    t0 = time.time()
    conn = conectar()
    try:
        dfs = consultar_bd(conn)
    finally:
        conn.close()
    corte = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    datos = armar_datos(**dfs, corte=corte, fuente="bd_crm en vivo (solo SELECT; mismas consultas del Informe de KPIs)",
                        fotos=carpeta_fotos())
    guardar_en_pagina(datos)
    log(f"datos de la BD: {len(dfs['G'])} gestiones, {len(dfs['K'])} promesas, {len(dfs['P'])} pagos, "
        f"{len(dfs['ob'])} obligaciones, {len(dfs['tel'])} clientes con teléfono, campañas {list(datos['meta']['campanas'])}, "
        f"{datos['meta']['prio']['listas']} listas del modelo, {time.time() - t0:.1f} s")
    return datos


# --------------------------------------------------------------------------- página local
def crear_app():
    from flask import Flask, Response, jsonify

    app = Flask(__name__)
    inicio = time.time()
    estado = {"latido": inicio, "visto": False, "adios": None, "consultando": False}
    candado = threading.Lock()

    @app.get("/")
    def pagina():
        r = Response(PAGINA.read_text(encoding="utf-8"), mimetype="text/html")
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.post("/datos")
    def datos():
        if not candado.acquire(blocking=False):
            return jsonify(ok=False, error="Ya hay una consulta en curso; espera unos segundos."), 409
        estado["consultando"] = True
        t0 = time.time()
        try:
            d = traer_de_bd()
            return jsonify(ok=True, datos=d, segundos=round(time.time() - t0, 1))
        except Exception as e:
            log("ERROR " + traceback.format_exc())
            return jsonify(ok=False, error=f"{type(e).__name__}: {e}"), 500
        finally:
            estado["consultando"] = False
            estado["latido"] = time.time()
            candado.release()

    @app.post("/latido")
    def latido():
        estado.update(latido=time.time(), visto=True, adios=None)
        return ("", 204)

    @app.post("/adios")
    def adios():
        estado["adios"] = time.time()
        return ("", 204)

    def vigilante():
        while True:
            time.sleep(2)
            ahora = time.time()
            if estado["consultando"]:
                continue
            cerrar = ((estado["adios"] and ahora - estado["adios"] > 15 and ahora - estado["latido"] > 15) or
                      (estado["visto"] and ahora - estado["latido"] > 300) or
                      (not estado["visto"] and ahora - inicio > 600))
            if cerrar:
                log("fin: sin pestañas abiertas")
                os._exit(0)

    threading.Thread(target=vigilante, daemon=True).start()
    return app


def puerto_ocupado() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PUERTO), timeout=1):
            return True
    except OSError:
        return False


def main() -> int:
    if sys.stdout is None or sys.stderr is None:   # pythonw (sin ventana): lo que se imprima va al log
        salida = open(LOG, "a", encoding="utf-8")
        sys.stdout = sys.stdout or salida
        sys.stderr = sys.stderr or salida
    ap = argparse.ArgumentParser(description="Evaluación por rango de monto campaña (página local)")
    ap.add_argument("--abrir", action="store_true", help="abre la página en el navegador")
    args = ap.parse_args()
    url = f"http://127.0.0.1:{PUERTO}/"
    if puerto_ocupado():   # ya está corriendo: solo se abre la página
        if args.abrir:
            webbrowser.open(url)
        return 0
    app = crear_app()
    if args.abrir:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    log("inicio " + url)
    app.run(host="127.0.0.1", port=PUERTO, debug=False, use_reloader=False, threaded=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
