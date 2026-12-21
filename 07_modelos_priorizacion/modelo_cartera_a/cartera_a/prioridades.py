# -*- coding: utf-8 -*-
"""Prioridades P1–P4 de la noche y grupos del piloto (fijos en el mes)."""
import hashlib
import os
import time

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


def en_seguimiento(t):
    """1 si el cliente tiene en el mes, hasta el corte, una gestión de promesa (s_mes_pp) o de CPP (s_mes_cpp)."""
    s = pd.Series(False, index=t.index)
    for c in C.COLS_SEGUIMIENTO:
        s = s | (pd.to_numeric(t[c], errors="coerce").fillna(0).values == 1)
    return s.astype(int)


def orden_con_seguimiento(puntaje, seguimiento):
    """Clave para ordenar: primero los de seguimiento y, dentro de cada grupo, el puntaje (no cambia el puntaje guardado).
    El puntaje del modelo es probabilidad × capital^0,25 (menor que 1e3); el salto de 1e6 separa los dos grupos."""
    return puntaje.astype(float) + 1e6 * seguimiento.reindex(puntaje.index).astype(float)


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
        # ANALISIS-074 (Revision-074-02): primero a un temporal y luego se reemplaza de una vez; así la memoria nunca queda a medias
        # (OneDrive puede tener el archivo tomado unos segundos: hasta 5 intentos; si no, error y no se escribe la base)
        tmp = ruta + ".tmp"
        todo.to_csv(tmp, index=False, encoding="utf-8-sig")
        for intento in range(5):
            try:
                os.replace(tmp, ruta)
                break
            except PermissionError:
                if intento == 4:
                    raise
                time.sleep(3)
    return t.deudor_id.map(todo.set_index("deudor_id").grupo), len(filas)
