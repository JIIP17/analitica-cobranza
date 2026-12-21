# -*- coding: utf-8 -*-
"""Parámetros fijos del proceso. Cambiar algo aquí cambia el código: hay que reconstruir la imagen."""
CARTERA = 57
# Linaje de la 57 (mismo filtro que las extracciones de Agente_Ejecutor en ANALISIS-009)
FILTRO_LINAJE = "(c.Cartera_id = 57 OR (c.Cartera_id IN (40, 41, 47, 48, 49, 52, 53, 55, 56) AND c.idCampana >= 578))"
TC = 3.5                                       # convención de EMPRESA: siempre 3.5
CORTES_CAPITAL = [500, 1000, 3000, 5000, 15000]  # telefonos1.py (castigo)
CD, CPP = (1113, 1124), (1113, 1119)
CODIGOS_AUTOMATICOS = {"1111", "1112"}        # nunca entran en las variables
SIN_GESTION = 1157
MONEDAS_VALIDAS = {"S", "D"}
PAGOS_CUARENTENA = {"360622"}                  # pago a nombre de un deudor distinto del dueño (ANALISIS-009)
MESES_HISTORIA = 7                             # gestiones desde M-6
# Prioridades (Analista): P1 = 500 primeros, P2 = siguiente 20 %, P3 = siguiente 30 %, P4 = resto
P1_FIJO, PCT_P2, PCT_P3 = 500, 0.20, 0.30
# Seguimiento a P1 (v1.3.0, Analista 2-nov-2026; ANALISIS-038): con el puntaje «modelo», quien tiene en el mes, hasta el corte, una
# gestión de promesa de pago (s_mes_pp, 1114–1117) o de CPP (s_mes_cpp, 1118–1119) va primero; dentro de ese grupo y en el
# resto ordena el modelo. Es la capa de seguimiento de Cartera_C y CARTERA_B (00_motor_priorizacion.py, SEGUIMIENTO_A_P1).
# Simulación con 31 cortes (analisis_Equipo\2026-11-02_simulacion_R): octubre 52,0 % del monto en P1 contra 33,2 % del modelo solo.
# Para volver al orden anterior: False (cambia el código: la imagen se reconstruye en la siguiente corrida).
SEGUIMIENTO_A_P1 = True
COLS_SEGUIMIENTO = ("s_mes_pp", "s_mes_cpp")
DECAIMIENTO = 0.8                              # puntaje simple: el capital pesa menos con cada intento sin contacto del mes
# Grupos del piloto (se fijan el día 1, o al llegar hasta el día 5). Hasta que Analista apruebe el diseño (cronograma, 23-oct):
PROP_CONTROL, PROP_AZAR = 0.0, 0.0
SEMILLA = 42
# Variables de la lista cerrada A2 v1 (panel_Equipo\lista_variables_A2_v1.txt, SHA-256 922755f82efc…)
VARIABLES_A2_V1 = [
    "n_obligaciones", "capital_soles", "tramo_capital", "cosecha_principal", "antiguedad_meses",
    "deuda_total_carga", "deuda_vencida_carga", "oferta_carga", "oferta_min_carga", "mora_max_carga",
    "mejor_cod_m1", "mejor_cod_m2_m6", "mejor_cod_hist", "fue_cpp_m1", "fue_cpp_m2_m6", "cd_m1", "meses_con_cd_6m",
    "dias_desde_ultimo_cd", "intentos_m1", "contactos_cd_m1", "tasa_contacto_m1", "intentos_3m", "ultimo_cod_m1",
    "gestiones_mes_hasta_corte", "mejor_cod_mes_hasta_corte",
    "pago_alguna_vez", "n_pagos_hist", "dias_desde_ultimo_registro_pago", "pago_registrado_m1", "pago_registrado_mes_hasta_corte",
    "n_compromisos_hist", "n_compromisos_m1", "dias_desde_ultimo_compromiso",
    "n_negociaciones_hist", "n_negociaciones_m1", "dias_desde_ultima_negociacion"]
# Turno de la tarde (ANALISIS-012, Analista): corte a las 16:00 del mismo día; a las 17:00 Supervisor arma la estrategia del día siguiente
HORA_TARDE = 16
# Valores que se escriben en obligacion.prioridad (ANALISIS-012). Solo en la campaña vigente de la cartera 57
ETIQUETAS_OBLIGACION = ("P1", "P2", "P3", "P4", "PAGO_EN_EL_MES")
# Códigos de salida (los lee correr_modelo_cartera_a.ps1)
SALIDA_OK, SALIDA_ERROR, SALIDA_SIN_CAMPANA, SALIDA_CONTROL, SALIDA_BD, SALIDA_MODELO = 0, 1, 3, 4, 5, 7
SALIDA_ESCRITURA = 6   # la lista se publicó en archivos, pero no se pudo escribir en obligacion
SALIDA_CAMPANA_NO_NUEVA = 8   # se pidió escribir, pero no hay UNA campaña vigente que empezó en el mes del corte: no se escribe nada (Analista, 26-oct-2026)
