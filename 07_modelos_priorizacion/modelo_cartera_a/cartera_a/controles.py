# -*- coding: utf-8 -*-
"""Controles antes de publicar. Un error detiene la corrida (no se publica la lista); una alerta se informa y sigue."""
from . import config as C


def revisar(info, lista):
    errores, alertas = [], []
    if info.get("clientes", 0) == 0:
        errores.append("No hay clientes con obligaciones vivas en la campaña esa noche")
    if info.get("carga_repetida", 0):
        errores.append(f"La carga del mes tiene operaciones repetidas: {info['carga_repetida']}")
    if lista.deudor_id.duplicated().any():
        errores.append("La lista tiene clientes repetidos")
    sin_puntaje = lista[(lista.ya_pago_mes == 0) & lista.puntaje.isna()]
    if len(sin_puntaje):
        errores.append(f"Clientes sin puntaje: {len(sin_puntaje)}")
    faltan = [c for c in C.VARIABLES_A2_V1 if c not in lista.columns]
    if faltan:
        errores.append(f"Faltan variables: {faltan}")
    if (lista.prioridad == "P1").sum() == 0 and info.get("clientes", 0) > info.get("clientes_que_ya_pagaron", 0):
        errores.append("La lista no tiene P1")
    if info.get("dia1_sin_carga", 0):
        alertas.append(f"Obligaciones del día 1 sin carga del mes: {info['dia1_sin_carga']} (su capital sale de obligacion)")
    if info.get("capital_obligacion_distinto_de_carga", 0):
        alertas.append(f"Capital de obligacion distinto de la carga en {info['capital_obligacion_distinto_de_carga']} obligaciones "
                       f"({info.get('capital_obligacion_distinto_de_carga_en_dolares', 0)} en dólares); se usa la carga (regla 8)")
    if info.get("operaciones_con_moneda_no_valida", 0):
        alertas.append(f"Operaciones con un valor no válido en la casilla de moneda: {info['operaciones_con_moneda_no_valida']} "
                       f"(se toma la moneda de las demás campañas; regla 9)")
    if info.get("operaciones_en_cuarentena", 0):
        alertas.append(f"Operaciones en cuarentena (cambio real de moneda): {info['operaciones_en_cuarentena']}")
    if info.get("gestiones_sin_codigo", 0):
        alertas.append(f"Gestiones sin código de resultado (no se usan): {info['gestiones_sin_codigo']}")
    if info.get("pagos_sin_fecha", 0):
        alertas.append(f"Pagos sin fecha de pago: {info['pagos_sin_fecha']}")
    return errores, alertas
