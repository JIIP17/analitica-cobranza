# -*- coding: utf-8 -*-
"""
Uso (dentro del contenedor; lo llama cargar_ivr.ps1):
  python -m cargador ivr --carpeta /datos/ivr        copia la 57 desde Crm_Sistema (solo SELECT) y carga los IVR de la carpeta
  python -m cargador ivr --carpeta /datos/ivr --sin-copia-crm
  python -m cargador copiar-crm                       solo la copia de Crm_Sistema
  python -m cargador resumen                          conteos de la base (sin datos personales)
  python -m cargador retipificar --canal IVR          calcula la reclasificación con las reglas vigentes (no escribe)
  python -m cargador retipificar --canal IVR --aplicar --esperado-cambios N    la escribe (ANALISIS-022)
Salida: /salidas/carga_ivr_<fecha_hora>.json y .csv (un renglón por archivo). Códigos: 0 ok · 1 error · 2 hubo archivos con error.
"""
import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime

from sqlalchemy import text

from . import VERSION
from .bd import motor_ht, motor_crm_sistema
from .crm import copiar_crm
from .ivr import cargar_carpeta
from .retipificar import retipificar


def log(*p):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}]", *p, flush=True)


def resumen(motor):
    with motor.connect() as con:
        q = lambda s: con.execute(text(s)).all()
        r = {
            "archivos": dict(q("SELECT estado, COUNT(*) FROM ht_archivo GROUP BY estado")),
            "crudas_ivr": q("SELECT COUNT(*) FROM raw_ivr")[0][0],
            "eventos_ivr": q("SELECT COUNT(*) FROM ht_evento WHERE canal = 'IVR'")[0][0],
            "eventos_por_mes": {k: v for k, v in q("SELECT DATE_FORMAT(fecha, '%Y-%m'), COUNT(*) FROM ht_evento WHERE canal = 'IVR' GROUP BY 1 ORDER BY 1")},
            "atribucion": dict(q("SELECT metodo_atribucion, COUNT(*) FROM ht_evento WHERE canal = 'IVR' GROUP BY 1")),
            "codigos_ht": {str(k): v for k, v in q("SELECT codigo_ht, COUNT(*) FROM ht_evento WHERE canal = 'IVR' GROUP BY 1 ORDER BY 1")},
            "rechazos": dict(q("SELECT motivo, COUNT(*) FROM ht_archivo_rechazo GROUP BY 1")),
            "copia_crm": {t: {"filas": n, "estado": e, "cuando": str(c)} for t, n, e, c in
                          q("SELECT tabla_origen, filas_ultima, estado, ejecutado_en FROM ht_copia_crm")},
        }
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cargador de la base HT (bd_historico) · Cartera_A")
    sub = ap.add_subparsers(dest="orden", required=True)
    a_ivr = sub.add_parser("ivr")
    a_ivr.add_argument("--carpeta", default="/datos/ivr")
    a_ivr.add_argument("--sin-copia-crm", action="store_true")
    sub.add_parser("copiar-crm")
    sub.add_parser("resumen")
    a_ret = sub.add_parser("retipificar")
    a_ret.add_argument("--canal", default="IVR", choices=["IVR"])
    a_ret.add_argument("--aplicar", action="store_true")
    a_ret.add_argument("--esperado-cambios", type=int, default=None)
    ap.add_argument("--salidas", default=os.environ.get("HT_SALIDAS", "/salidas"))
    a = ap.parse_args(argv)

    inicio = time.time()
    os.makedirs(a.salidas, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    log(f"Cargador HT {VERSION} · orden {a.orden}")
    ht = motor_ht()
    salida = {"version": VERSION, "orden": a.orden, "inicio": datetime.now().isoformat(timespec="seconds")}
    codigo = 0
    try:
        if a.orden in ("ivr", "copiar-crm") and not getattr(a, "sin_copia_crm", False):
            salida["copia_crm"] = copiar_crm(motor_crm_sistema(), ht, log)
        if a.orden == "ivr":
            if not os.path.isdir(a.carpeta):
                raise RuntimeError(f"No existe la carpeta {a.carpeta}")
            cargado_por = os.environ.get("HT_CARGADO_POR", "cargador")
            res = cargar_carpeta(ht, a.carpeta, cargado_por, log)
            salida["archivos"] = res
            salida["totales"] = {
                "archivos_vistos": len(res),
                "por_estado": {e: sum(1 for r in res if r.get("estado") == e) for e in sorted({r.get("estado") for r in res})},
                "filas_crudas": sum(r.get("crudas", 0) for r in res), "eventos": sum(r.get("eventos", 0) for r in res),
                "rechazos": sum(sum(r.get("rechazos", {}).values()) for r in res)}
            if any(r.get("estado") in ("ERROR", "ERROR_LECTURA") for r in res):
                codigo = 2
            with open(os.path.join(a.salidas, f"carga_ivr_{marca}.csv"), "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(["archivo", "estado", "formato", "filas_leidas", "crudas", "eventos", "rechazos", "atribucion",
                            "codigos_ht", "anomalias", "fecha_min", "fecha_max", "observacion"])
                for r in res:
                    w.writerow([r.get("archivo"), r.get("estado"), r.get("formato"), r.get("filas_leidas"), r.get("crudas"),
                                r.get("eventos"), json.dumps(r.get("rechazos", {}), ensure_ascii=False),
                                json.dumps(r.get("atribucion", {}), ensure_ascii=False),
                                json.dumps(r.get("codigos_ht", {}), ensure_ascii=False),
                                json.dumps(r.get("anomalias", {}), ensure_ascii=False), r.get("fecha_min"), r.get("fecha_max"),
                                r.get("observacion")])
        if a.orden == "retipificar":
            salida["retipificar"] = retipificar(ht, a.canal, a.aplicar, a.esperado_cambios, log)
        salida["base"] = resumen(ht)
    except Exception as e:
        salida["error"] = f"{type(e).__name__}: {str(e)[:500]}"
        log(f"❌ {salida['error']}")
        codigo = 1
    salida["segundos"] = round(time.time() - inicio, 1)
    salida["codigo_salida"] = codigo
    with open(os.path.join(a.salidas, f"{'carga_ivr' if a.orden == 'ivr' else a.orden.replace('-', '_')}_{marca}.json"), "w", encoding="utf-8") as fh:
        json.dump(salida, fh, ensure_ascii=False, indent=2, default=str)
    if "totales" in salida:
        log(f"Totales: {salida['totales']}")
    if "base" in salida:
        log(f"Base: eventos IVR {salida['base']['eventos_ivr']} · atribución {salida['base']['atribucion']}")
    log(f"⏱️ {salida['segundos']} s · código {codigo}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
