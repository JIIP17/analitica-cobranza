# -*- coding: utf-8 -*-
"""
Puntaje de la noche.
- «simple»: el puntaje transparente de la simulación v2 (`simulacion_Equipo`), provisional hasta que el modelo esté
  aprobado. Ordena por nivel (PP del mes, CPP del mes, CPP en M-1, CPP en M-6..M-2, contacto directo del mes, contacto
  directo antes, indirecto, resto) y dentro de cada nivel por capital, que pesa 0.8 veces menos por cada intento sin
  contacto del mes. No es una probabilidad.
- «modelo»: un archivo `.joblib` entrenado con la lista cerrada A2 v1; da probabilidad de pago.
"""
import hashlib
import os

import numpy as np
import pandas as pd

from . import config as C


def azar_estable(campana, deudores):
    """Número en [0, 1) fijo por campaña y deudor: desempata siempre igual todas las noches."""
    return np.array([int(hashlib.sha256(f"{C.SEMILLA}|{campana}|{x}".encode()).hexdigest()[:12], 16) / 16 ** 12 for x in deudores])


def nivel_simple(t):
    n = np.full(len(t), 8)
    for col, valor in [("s_hist_ind", 7), ("s_hist_cd", 6), ("s_mes_cd", 5), ("s_hist_cpp2", 4),
                       ("s_hist_cpp1", 3), ("s_mes_cpp", 2), ("s_mes_pp", 1)]:
        n = np.where(t[col].values == 1, valor, n)
    return n


def puntaje_simple(t, campana):
    niv = nivel_simple(t)
    cap = t.capital_soles.fillna(0).values
    return pd.Series((9 - niv) * 1e12 + azar_estable(campana, t.deudor_id) + cap * C.DECAIMIENTO ** t.s_sin_contacto_mes.values,
                     index=t.index), niv


def sha_archivo(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cargar_modelo(ruta):
    """El archivo es un dict: {'pipeline', 'variables', 'version', 'descripcion'}; las variables deben ser la lista A2 v1."""
    import joblib
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"No existe el archivo del modelo: {ruta}")
    m = joblib.load(ruta)
    if not isinstance(m, dict) or "pipeline" not in m or "variables" not in m:
        raise ValueError("El archivo del modelo no tiene el formato esperado (dict con 'pipeline' y 'variables')")
    if list(m["variables"]) != list(C.VARIABLES_A2_V1):
        raise ValueError("Las variables del modelo no son la lista cerrada A2 v1")
    m["sha256"] = sha_archivo(ruta)
    return m


CATEGORICAS = ["cosecha_principal"]


def preparar_X(X):
    """Tipos fijos para el modelo (se usa al entrenar y al puntuar): tramo como número, cosecha como texto, resto números."""
    X = X.copy()
    for c in X.columns:
        if c == "tramo_capital":
            X[c] = pd.to_numeric(X[c].astype(str).str.extract(r"^(\d+)")[0], errors="coerce")
        elif c in CATEGORICAS:
            X[c] = X[c].fillna("sin_dato").astype(str)
        else:
            X[c] = pd.to_numeric(X[c], errors="coerce").astype(float)
    return X


def puntaje_modelo(m, t):
    """Devuelve (puntaje para ordenar, probabilidad). Si el modelo dice orden «prob_x_capital», ordena por
    probabilidad × capital (recaudo esperado aproximado); si no, por probabilidad."""
    X = t[m["variables"]].copy()
    prob = pd.Series(m["pipeline"].predict_proba(X)[:, 1], index=t.index)
    if m.get("orden") == "prob_x_capital":
        # exponente_capital < 1 suaviza el peso del capital (v2, 22-oct: 0.25; Analista eligió la opción B)
        e = float(m.get("exponente_capital", 1.0))
        return prob * t.capital_soles.fillna(0).astype(float).clip(lower=1) ** e, prob
    return prob, prob
