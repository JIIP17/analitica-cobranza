# -*- coding: utf-8 -*-
"""Prioridades P1–P4 de la noche y grupos del piloto (fijos en el mes)."""
import hashlib
import os

import numpy as np
import pandas as pd

from . import config as C


def prioridades(puntaje):
    """P1 = 500 primeros; P2 = siguiente 20 %; P3 = siguiente 30 %; P4 = resto (Analista). Devuelve (prioridad, posición)."""
    orden = puntaje.sort_values(ascending=False, kind="mergesort").index
    n = len(orden)
    r = np.arange(n)
    c1 = C.P1_FIJO
    c2 = c1 + round(C.PCT_P2 * n)
    c3 = c2 + round(C.PCT_P3 * n)
    pr = pd.Series(np.where(r < c1, "P1", np.where(r < c2, "P2", np.where(r < c3, "P3", "P4"))), index=orden)
    pos = pd.Series(r + 1, index=orden)
    return pr.reindex(puntaje.index), pos.reindex(puntaje.index)


def _sorteo(campana, deudor):
    return int(hashlib.sha256(f"grupo|{C.SEMILLA}|{campana}|{deudor}".encode()).hexdigest()[:12], 16) / 16 ** 12


def grupos(t, campana, inicio, corte, carpeta_estado, guardar):
    """El grupo se sortea la primera noche que el cliente aparece, hasta el día 5; después no cambia en el mes.
    Los que llegan después del día 5 quedan como «alta_tardia» (se evalúan aparte)."""
    ruta = os.path.join(carpeta_estado, f"grupos_{campana}.csv")
    previo = pd.read_csv(ruta, dtype=str, encoding="utf-8-sig") if os.path.exists(ruta) else \
        pd.DataFrame(columns=["deudor_id", "grupo", "noche_asignado"])
    nuevos = sorted(set(t.deudor_id) - set(previo.deudor_id))
    dia = (pd.Timestamp(corte).normalize() - pd.Timestamp(inicio).normalize()).days + 1
    filas = []
    for x in nuevos:
        if dia > 5:
            g = "alta_tardia"
        else:
            u = _sorteo(campana, x)
            g = "CONTROL" if u < C.PROP_CONTROL else ("AZAR" if u < C.PROP_CONTROL + C.PROP_AZAR else "MODELO")
        filas.append({"deudor_id": x, "grupo": g, "noche_asignado": pd.Timestamp(corte).strftime("%Y-%m-%d")})
    todo = pd.concat([previo, pd.DataFrame(filas)], ignore_index=True)
    if guardar and filas:
        os.makedirs(carpeta_estado, exist_ok=True)
        todo.to_csv(ruta, index=False, encoding="utf-8-sig")
    return t.deudor_id.map(todo.set_index("deudor_id").grupo), len(filas)
