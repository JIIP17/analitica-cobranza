"""Equipo · TAREA-086 ampliación · Fase B: escribe obligacion.cosecha (cartera 19, campañas abril–octubre 2026)
según cambios_cosecha_abr_oct.csv (Fase A).

Modos:
  (sin flags)        SIMULACIÓN, solo lectura (usuario_lectura): compara la BD con la lista y dice qué haría.
  --ejecutar         ESCRIBE con DB_WRITE_URL (solo con el «sí» de Analista).
  --max-lotes N      corta tras N lotes escritos (lote de prueba).
  --campanas 797,789 limita campañas.
  --pausa S          segundos entre lotes (por defecto 2 de noche, 5 de día).

Seguridad:
  - Solo cambia la columna cosecha. Cada UPDATE lleva Campana_id + cosecha actual (seguro) + idObligacion IN (≤500).
  - Antes de cada lote relee esas filas: las que ya tienen el valor nuevo se saltan (reanudable); las que tienen
    otro valor distinto al esperado se anotan en excluidas_faseB.csv y no se tocan.
  - Se DETIENE ante: cualquier error, filas cambiadas ≠ esperadas, candado de «Prioridades noche»,
    archivo DETENER.txt en esta carpeta.
  - El registro guarda solo conteos (sin operaciones ni documentos).
"""
import argparse
import datetime
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CARPETA = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct")
LISTA = CARPETA / "cambios_cosecha_abr_oct.csv"
EXCLUIDAS = CARPETA / "excluidas_faseB.csv"
DETENER = CARPETA / "DETENER.txt"
ENV_LECTURA = Path(r"C:\Users\usuario\Desktop\EMPRESA\Analista\Scripts\.env")
ENV_ESCRITURA = Path(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")
CANDADO = Path(os.environ.get("LOCALAPPDATA", "")) / "EMPRESA" / "prioridades_noche" / "prioridades_noche.lock"
ORDEN = [797, 789, 785, 776, 768, 757, 746]
TAM_LOTE = 500

LOG = None


def log(msg: str):
    linea = f"{datetime.datetime.now(ZoneInfo('America/Lima')).strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(linea, flush=True)
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(linea + "\n")


def conectar(escritura: bool):
    if escritura:
        u = make_url(dotenv_values(ENV_ESCRITURA)["DB_WRITE_URL"])
        con = pymysql.connect(host=u.host, user=u.username, password=u.password,
                              database=u.database or "bd_crm", port=int(u.port or 3306),
                              connect_timeout=20, read_timeout=300, write_timeout=300, autocommit=True)
    else:
        e = dotenv_values(ENV_LECTURA)
        con = pymysql.connect(host=e["DB_HOST"], user=e["DB_USER"], password=e["DB_PASSWORD"],
                              database=e.get("DB_NAME", "bd_crm"), port=int(e.get("DB_PORT", "3306")),
                              connect_timeout=20, read_timeout=600, autocommit=True)
        with con.cursor() as c:
            c.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def motivo_para_parar(escritura: bool) -> str | None:
    if DETENER.exists():
        return "existe DETENER.txt"
    if escritura and CANDADO.exists():
        return "candado de «Prioridades noche» activo"
    return None


def es_de_dia() -> bool:
    return 6 <= datetime.datetime.now(ZoneInfo("America/Lima")).hour < 20


def simular(lista: pd.DataFrame):
    con = conectar(False)
    try:
        tot = {"pendiente": 0, "ya_hecha": 0, "otro_valor": 0, "no_existe": 0}
        for cid in ORDEN:
            x = lista[lista["Campana_id"] == cid]
            if x.empty:
                continue
            with con.cursor() as c:
                c.execute("SELECT idObligacion, IFNULL(cosecha,'') FROM obligacion WHERE Campana_id = %s", (cid,))
                bd = dict(c.fetchall())
            act = x["idObligacion"].map(bd)
            pend = (act == x["cosecha_actual"]).sum()
            hecha = (act == x["cosecha_nueva"]).sum()
            noex = act.isna().sum()
            otro = len(x) - pend - hecha - noex
            lotes = sum(-(-n // TAM_LOTE) for n in x.groupby(["cosecha_actual", "cosecha_nueva"]).size())
            log(f"SIMULACIÓN campaña {cid}: lista {len(x):,} · pendientes {pend:,} · ya hechas {hecha:,} · "
                f"otro valor {otro:,} · no existen {noex:,} · lotes ≈{lotes:,}")
            tot["pendiente"] += pend; tot["ya_hecha"] += hecha; tot["otro_valor"] += otro; tot["no_existe"] += noex
        log(f"SIMULACIÓN total: {tot}")
    finally:
        con.close()


def ejecutar(lista: pd.DataFrame, pausa: float, max_lotes: int | None):
    con = conectar(True)
    lotes_escritos = filas_escritas = 0
    t0 = time.time()
    try:
        for cid in ORDEN:
            x = lista[lista["Campana_id"] == cid]
            if x.empty:
                continue
            log(f"Campaña {cid}: {len(x):,} filas en la lista")
            grupos = sorted(x.groupby(["cosecha_actual", "cosecha_nueva"]), key=lambda kv: -len(kv[1]))
            for (actual, nueva), g in grupos:  # grupos grandes primero (lotes de 500 llenos)
                ids = g["idObligacion"].tolist()
                for i in range(0, len(ids), TAM_LOTE):
                    m = motivo_para_parar(True)
                    if m:
                        log(f"DETENIDO antes del lote: {m}. Escritos {lotes_escritos} lotes / {filas_escritas:,} filas. Reanudable.")
                        return 3
                    trozo = ids[i:i + TAM_LOTE]
                    ph = ",".join(["%s"] * len(trozo))
                    with con.cursor() as c:
                        c.execute(f"SELECT idObligacion, IFNULL(cosecha,'') FROM obligacion "
                                  f"WHERE Campana_id = %s AND idObligacion IN ({ph})", [cid, *trozo])
                        bd = dict(c.fetchall())
                    pend = [k for k in trozo if bd.get(k) == actual]
                    raras = [k for k in trozo if k in bd and bd[k] not in (actual, nueva)] + [k for k in trozo if k not in bd]
                    if raras:
                        pd.DataFrame({"idObligacion": raras, "Campana_id": cid, "cosecha_esperada": actual,
                                      "cosecha_bd": [bd.get(k, "<no existe>") for k in raras]}) \
                            .to_csv(EXCLUIDAS, mode="a", header=not EXCLUIDAS.exists(), index=False)
                        log(f"  aviso: {len(raras)} filas con otro valor o inexistentes → excluidas_faseB.csv (no se tocan)")
                    if not pend:
                        continue
                    ph2 = ",".join(["%s"] * len(pend))
                    t = time.time()
                    with con.cursor() as c:
                        n = c.execute(f"UPDATE obligacion SET cosecha = %s WHERE Campana_id = %s "
                                      f"AND IFNULL(cosecha,'') = %s AND idObligacion IN ({ph2})",
                                      [nueva, cid, actual, *pend])
                    lotes_escritos += 1
                    filas_escritas += n
                    log(f"  lote {lotes_escritos}: camp {cid} [{actual or '(vacía)'} → {nueva}] {n}/{len(pend)} filas "
                        f"en {time.time()-t:.1f} s · acumulado {filas_escritas:,}")
                    if n != len(pend):
                        log(f"DETENIDO: el lote cambió {n} filas y se esperaban {len(pend)}. Revisar antes de seguir.")
                        return 2
                    if max_lotes and lotes_escritos >= max_lotes:
                        log(f"FIN del lote de prueba ({max_lotes} lotes, {filas_escritas:,} filas).")
                        return 0
                    time.sleep(pausa)
        log(f"TERMINADO: {lotes_escritos} lotes, {filas_escritas:,} filas en {(time.time()-t0)/60:.0f} min.")
        return 0
    except Exception as exc:  # cualquier falla → parar
        log(f"DETENIDO por error: {type(exc).__name__}: {exc}. Escritos {lotes_escritos} lotes / {filas_escritas:,} filas. Reanudable.")
        return 1
    finally:
        try:
            con.close()
        except Exception:
            pass


def main():
    global LOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--ejecutar", action="store_true")
    ap.add_argument("--max-lotes", type=int)
    ap.add_argument("--campanas")
    ap.add_argument("--pausa", type=float)
    a = ap.parse_args()

    LOG = CARPETA / f"registro_faseB_{'ejecucion' if a.ejecutar else 'simulacion'}_{time.strftime('%Y%m%d_%H%M%S')}.log"
    lista = pd.read_csv(LISTA, dtype={"idObligacion": "int64", "Campana_id": "int64"}, keep_default_na=False,
                        converters={"cosecha_actual": str, "cosecha_nueva": str})
    if a.campanas:
        lista = lista[lista["Campana_id"].isin([int(c) for c in a.campanas.split(",")])]
    pausa = a.pausa if a.pausa is not None else (5.0 if es_de_dia() else 2.0)
    log(f"Inicio {'EJECUCIÓN' if a.ejecutar else 'SIMULACIÓN'} · {len(lista):,} filas · pausa {pausa}s · "
        f"{'día' if es_de_dia() else 'noche'} · max_lotes={a.max_lotes}")
    if a.ejecutar:
        m = motivo_para_parar(True)
        if m:
            log(f"NO ARRANCA: {m}")
            sys.exit(3)
        sys.exit(ejecutar(lista, pausa, a.max_lotes))
    simular(lista)


if __name__ == "__main__":
    main()
