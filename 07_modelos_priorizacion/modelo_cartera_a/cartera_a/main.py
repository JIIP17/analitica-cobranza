# -*- coding: utf-8 -*-
"""
Corrida de una noche: campaña vigente de la 57 → variables al corte → puntaje → P1–P4 y grupos → controles → archivos.
No escribe en ninguna base salvo `--escribir-mysql` autorizado (apagado). Códigos de salida en `config.py`.

Uso:  python -m cartera_a.main --modo prueba|oficial [--fuente bd|csv] [--corte AAAA-MM-DD[ HH:MM]] [--puntaje simple|modelo]
      [--turno noche|tarde] [--escribir-obligacion]
Turno «noche» (23:00): corte a las 23:59:59; es el registro para evaluar el modelo. Turno «tarde» (16:15, ANALISIS-012):
corte a las 16:00 del mismo día; es la lista operativa que se escribe en obligacion para la estrategia de las 17:00.
"""
import argparse
import hashlib
import os
import sys
import time
import traceback

import pandas as pd

from . import VERSION
from . import config as C
from .controles import revisar
from .extraer import campanas_candidatas, desde_bd, desde_csv
from .prioridades import en_seguimiento, grupos, orden_con_seguimiento, prioridades
from .puntaje import cargar_modelo, puntaje_modelo, puntaje_simple
from .salida import carpetas, escribir, resultado
from .variables import variables_noche


def version_codigo():
    """SHA-256 corto del código del paquete: la imagen y el script de Windows lo comparan."""
    base = os.path.dirname(os.path.abspath(__file__))
    h = hashlib.sha256()
    for nombre in sorted(os.listdir(base)):
        if nombre.endswith(".py"):
            with open(os.path.join(base, nombre), "rb") as fh:
                h.update(nombre.encode() + fh.read().replace(b"\r\n", b"\n"))
    return f"{VERSION}+{h.hexdigest()[:12]}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Modelo de recaudo de Cartera_A: corrida de una noche")
    ap.add_argument("--modo", choices=["prueba", "oficial"], default="prueba")
    ap.add_argument("--fuente", choices=["bd", "csv"], default="bd")
    ap.add_argument("--datos-csv", default="/datos_Agente_Ejecutor", help="carpeta datos_Agente_Ejecutor (solo con --fuente csv)")
    ap.add_argument("--corte", default=None, help="AAAA-MM-DD de la noche a puntuar (corte 23:59:59). Por defecto: hoy si corre "
                    "desde las 20:00 (corrida de las 23:00); ayer si corre antes")
    ap.add_argument("--salidas", default="/salidas")
    ap.add_argument("--estructura", choices=["antigua", "mensual"], default="antigua",
                    help="mensual: AAAA-MM/Estrategia DD-MM (57-Cartera_A)/ y _control/estado (oficial en OneDrive; TAREA-085)")
    ap.add_argument("--puntaje", choices=["simple", "modelo"], default="simple")
    ap.add_argument("--modelo", default="/modelo/modelo_cartera_a.joblib")
    ap.add_argument("--escribir-mysql", action="store_true")
    ap.add_argument("--turno", choices=["noche", "tarde"], default="noche")
    ap.add_argument("--escribir-obligacion", action="store_true",
                    help="escribe prioridad y Score en obligacion (cartera 57, campaña vigente; ANALISIS-012)")
    a = ap.parse_args(argv)

    inicio = time.perf_counter()
    ahora = pd.Timestamp.now()
    if a.turno == "tarde":
        sufijo = "_tarde"
        if a.corte and len(a.corte.strip()) > 10:
            corte = pd.Timestamp(a.corte)
        else:
            dia = pd.Timestamp(a.corte) if a.corte else ahora
            corte = dia.normalize() + pd.Timedelta(hours=C.HORA_TARDE)
    else:
        sufijo = ""
        dia = pd.Timestamp(a.corte) if a.corte else (ahora.normalize() if ahora.hour >= 20 else ahora.normalize() - pd.Timedelta(days=1))
        corte = dia.normalize() + pd.Timedelta(hours=23, minutes=59, seconds=59)
    version = version_codigo()
    lineas = []

    def log(*p):
        txt = f"[{pd.Timestamp.now():%Y-%m-%d %H:%M:%S}] " + " ".join(str(x) for x in p)
        print(txt, flush=True)
        lineas.append(txt)

    datos = {"estado": "ERROR", "codigo_salida": C.SALIDA_ERROR, "modo": a.modo, "turno": a.turno, "fuente": a.fuente, "corte": str(corte),
             "version_codigo": version, "tipo_puntaje": a.puntaje, "errores": [], "alertas": []}
    dir_noche, dir_fotos, dir_estado = carpetas(a.salidas, a.modo, corte, sufijo, a.estructura)
    try:
        log(f"Modelo Cartera_A {version} · modo {a.modo} · turno {a.turno} · fuente {a.fuente} · corte {corte}")
        if a.escribir_obligacion and a.fuente != "bd":
            datos.update(codigo_salida=C.SALIDA_ESCRITURA, errores=["--escribir-obligacion solo funciona con --fuente bd"])
            return C.SALIDA_ESCRITURA
        modelo, sombra = None, None
        if a.puntaje == "simple" and os.path.exists(a.modelo):
            try:  # modelo «en sombra»: da la probabilidad, pero el orden sigue siendo el del puntaje simple
                sombra = cargar_modelo(a.modelo)
                datos["modelo_sha"] = sombra["sha256"]
                log(f"Modelo en sombra: {sombra.get('version', 'sin versión')} · SHA-256 {sombra['sha256'][:12]}")
            except Exception as e:
                datos["alertas"].append(f"Modelo en sombra no válido, se sigue sin él: {e}")
        if a.puntaje == "modelo":
            try:
                modelo = cargar_modelo(a.modelo)
                datos["modelo_sha"] = modelo["sha256"]
                log(f"Modelo cargado: {modelo.get('version', 'sin versión')} · SHA-256 {modelo['sha256'][:12]}")
            except Exception as e:
                datos.update(codigo_salida=C.SALIDA_MODELO, errores=[f"Modelo no válido: {e}"])
                return C.SALIDA_MODELO
        try:
            if a.fuente == "bd":
                from .bd import motor_lectura
                motor = motor_lectura()
                f = desde_bd(motor, corte)
            else:
                f = desde_csv(a.datos_csv, corte)
        except Exception as e:
            datos.update(codigo_salida=C.SALIDA_BD, errores=[f"No se pudo leer la fuente: {type(e).__name__}: {str(e)[:300]}"])
            return C.SALIDA_BD
        if f is None:
            datos.update(codigo_salida=C.SALIDA_SIN_CAMPANA, errores=["No hay campaña vigente de la cartera 57 en esa fecha"])
            return C.SALIDA_SIN_CAMPANA
        campana = f["campana"][0]
        log(f"Campaña {campana} (inicio {f['campana'][1]:%Y-%m-%d}) · obligaciones {len(f['oblig'])} · gestiones {len(f['gest'])} · pagos {len(f['pagos'])}")
        if a.escribir_obligacion or a.escribir_mysql:
            # Regla de Analista (26-oct-2026): con el cambio de mes no se sobrescribe la campaña anterior. Solo se escribe si hay UNA
            # campaña vigente y empezó en el mes del corte; si no, no se calcula ni se escribe nada y las prioridades quedan como estaban.
            cand = campanas_candidatas(f["campanas"], corte)
            ini = pd.Timestamp(f["campana"][1])
            if len(cand) != 1 or (ini.year, ini.month) != (corte.year, corte.month):
                motivo = (f"hay {len(cand)} campañas vigentes ({', '.join(sorted(cand.idCampana.astype(str)))})" if len(cand) != 1 else
                          f"la única campaña vigente ({campana}) empezó el {ini:%Y-%m-%d}, antes del mes del corte ({corte:%Y-%m})")
                datos.update(estado="SIN_ESCRITURA_CAMPANA", codigo_salida=C.SALIDA_CAMPANA_NO_NUEVA, campana=str(campana),
                             errores=[f"No se escribió nada en la base: {motivo}. Regla de Analista (26-oct-2026): solo se escribe con una sola "
                                      "campaña vigente que haya empezado en el mes del corte; las prioridades anteriores quedan como estaban."])
                log("ALTO:", datos["errores"][0])
                return C.SALIDA_CAMPANA_NO_NUEVA

        t, info = variables_noche(f, corte)
        lista = t.copy()
        activos = lista[lista.ya_pago_mes == 0]
        pts, niv = puntaje_simple(activos, campana)
        lista["nivel_simple"] = pd.Series(niv, index=activos.index)
        pr_reglas, _ = prioridades(pts)  # comparativo: P1–P4 que daría el puntaje simple (no se escribe en la base)
        lista.loc[activos.index, "prioridad_reglas"] = pr_reglas
        lista["probabilidad_pago"] = float("nan")
        if modelo is not None:
            pts, prob = puntaje_modelo(modelo, activos)
            lista.loc[activos.index, "probabilidad_pago"] = prob
        if sombra is not None:
            _, prob_s = puntaje_modelo(sombra, activos)
            lista.loc[activos.index, "probabilidad_pago"] = prob_s
        lista.loc[activos.index, "puntaje"] = pts
        clave = pts
        if modelo is not None and C.SEGUIMIENTO_A_P1:
            seg = en_seguimiento(activos)
            clave = orden_con_seguimiento(pts, seg)
            datos["en_seguimiento"] = int(seg.sum())
            log(f"Seguimiento a P1: {int(seg.sum())} clientes con promesa o CPP del mes van primero (v1.3.0)")
        pr, pos = prioridades(clave)
        lista.loc[activos.index, "prioridad"] = pr
        lista.loc[activos.index, "posicion"] = pos
        lista.loc[lista.ya_pago_mes == 1, "prioridad"] = "PAGO_EN_EL_MES"
        lista["grupo"], nuevos = grupos(lista, campana, f["campana"][1], corte, dir_estado, guardar=(a.modo == "oficial"))
        lista["fecha_corte"] = corte.strftime("%Y-%m-%d %H:%M:%S")
        lista["campana_id"] = campana
        lista["tipo_puntaje"] = "modelo" if modelo is not None else ("simple_con_modelo_en_sombra" if sombra is not None else "simple_provisional")
        lista["version_codigo"] = version
        lista["modelo_sha"] = datos.get("modelo_sha", "")
        lista = lista.sort_values(["posicion", "deudor_id"], na_position="last").reset_index(drop=True)

        errores, alertas = revisar(info, lista)
        alertas = datos["alertas"] + alertas
        datos.update(campana=campana, info=info, alertas=alertas, errores=errores, grupos_asignados_esta_noche=nuevos,
                     prioridades=lista.prioridad.value_counts().to_dict(), grupos=lista.grupo.value_counts().to_dict())
        if errores:
            datos["codigo_salida"] = C.SALIDA_CONTROL
            log("ERROR de control: no se publica la lista:", " | ".join(errores))
            return C.SALIDA_CONTROL

        ob = f["oblig"].copy()
        ob["freg"] = pd.to_datetime(ob.fecha_registro)
        ob["fret"] = pd.to_datetime(ob.fecha_retiro, errors="coerce").where(ob.retirado.astype(str) == "1")
        viv = ob[(ob.freg <= corte) & ~(ob.fret <= corte)][["idObligacion", "deudor_id"]]
        detalle = viv.merge(lista[["deudor_id", "grupo", "prioridad", "posicion"]], on="deudor_id", how="left")
        detalle.insert(0, "campana_id", campana)
        detalle.insert(0, "fecha_corte", corte.strftime("%Y-%m-%d %H:%M:%S"))
        foto = lista.drop(columns=["version_codigo"]).copy()
        ruta_foto = escribir(dir_noche, dir_fotos, campana, corte, lista, detalle, foto, alertas, sufijo)
        log(f"Lista publicada: {len(lista)} clientes · {lista.prioridad.value_counts().to_dict()} · foto {os.path.basename(ruta_foto)}")
        try:  # lista comparativa de Ilocalizados (Analista, 22-oct): solo un archivo, nunca detiene la corrida
            from .ilocalizados import lista_ilocalizados
            log(lista_ilocalizados(lista, f["oblig"], dir_noche, campana, corte, sufijo))
        except Exception as e:
            datos["alertas"].append(f"Lista de Ilocalizados no generada: {type(e).__name__}: {str(e)[:200]}")
        if a.escribir_mysql:
            from .escritura import escribir_mysql
            log(escribir_mysql(lista, campana, corte))
        if a.escribir_obligacion:
            from .escritura import escribir_obligacion
            try:
                res = escribir_obligacion(lista, campana, dir_noche, motor)
                datos["escritura_obligacion"] = res
                log(f"obligacion actualizada (campaña {res['campana']}): {res['clientes_por_prioridad']} · "
                    f"{res['filas_actualizadas']} filas · sin prioridad {res['clientes_sin_prioridad']} · respaldo {res['respaldo']}")
            except Exception as e:
                for x in alertas:
                    log("ALERTA:", x)
                datos.update(estado="ERROR_ESCRITURA", codigo_salida=C.SALIDA_ESCRITURA,
                             errores=[f"Lista publicada en archivos, pero NO se escribió en obligacion: {type(e).__name__}: {str(e)[:300]}"])
                log("ERROR:", datos["errores"][0])
                return C.SALIDA_ESCRITURA
        for x in alertas:
            log("ALERTA:", x)
        datos.update(estado="OK" if not alertas else "OK_CON_ALERTAS", codigo_salida=C.SALIDA_OK)
        return C.SALIDA_OK
    except Exception as e:
        datos["errores"].append(f"{type(e).__name__}: {str(e)[:300]}")
        datos["traza"] = traceback.format_exc()[-2000:]
        return C.SALIDA_ERROR
    finally:
        datos["duracion_s"] = round(time.perf_counter() - inicio, 1)
        resultado(dir_noche, datos, lineas)
        print(f"Resultado: {datos['estado']} (código {datos['codigo_salida']}) · {dir_noche}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
