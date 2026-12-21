import os
import io
import math
import numpy as np
import pandas as pd
from flask import Flask, render_template, request, jsonify, send_file
import re
import json
import random
import hashlib
import heapq
import unicodedata
import threading
import time
import shutil
import tempfile
import traceback
from contextlib import contextmanager
from datetime import datetime, date

import sys
from pathlib import Path

# Permitir importar db_config desde la carpeta superior (Scripts)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# get_data_root() no toca la BD: va fuera del try/except de abajo,
# que se traga cualquier fallo de conexion.
from db_config import get_data_root

# TAREA-078 ronda 2: textos de los cuadrantes del motor y carpeta de Cartera_R (cartera_config de C:\EMPRESA_DATA).
try:
    from cartera_config import CUADRANTES, carpeta_cartera
except Exception:   # sin cartera_config (o sin carpeta de datos): los mismos textos del motor
    CUADRANTES = {"P1": "P1", "P2": "P2", "P3": "P3", "P4": "P4"}   # TAREA-083
    carpeta_cartera = None

try:
    from sqlalchemy import text
    from db_config import get_engine
    _crm_sistema_engine = get_engine(pool_pre_ping=True, connect_args={'connect_timeout': 10})
    CRM_SISTEMA_AVAILABLE = True
except Exception:
    _crm_sistema_engine = None
    CRM_SISTEMA_AVAILABLE = False

DEBUG_EXPORT = False   # True para ver el diagnostico de Gestor_id

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 2000 * 1024 * 1024  # 2 GB max
# Sin esto, Jinja guarda index.html en memoria al primer render y F5 NO trae los
# cambios del HTML: hay que matar y relanzar app.py. Costó una tarde el 2026-08-10.
app.config['TEMPLATES_AUTO_RELOAD'] = True

@app.errorhandler(413)
def request_entity_too_large(error):
    return jsonify({'error': 'El archivo supera el límite de subida (2GB). Por favor, usa la Carga Masiva Rápida pegando la ruta.'}), 413

# Global state to hold the data
global_data = {
    'df_base': None,
    'exclude_docs': set(),
    'exclude_pagos': set(),   # TAREA-095: solo los DNI de Pagos.csv (para «Quitar alarmas» apagado)
    'files_loaded': {'base': False, 'correos': False, 'alarmas': False, 'pagos': False},
    'last_global_hash': None,
    'cached_uniq': None,
    'persona_map': None,  # cache: (campana_id, operador_id) -> Persona_id
    'persona_nombres': None,  # cache: Persona_id (str) -> primer nombre
    'persona_dni': None,      # cache: Persona_id (str) -> persona.dni (agentUsername de Manual_Crm_Sistema)
    'bd_error': None,  # TAREA-073: ultimo error al leer la BD Crm_Sistema (None = sin error)
    'arr': None,              # arrays numpy precalculados (metricas rapidas)
    'base_version': 0,
    'excl_version': 0,
    'exclude_mask': None,
    'exclude_mask_key': None,
    'correos_state': None,    # base de correos (TAREA-039), ver usar_base()
}

# ── Base de correos (TAREA-039) ──────────────────────────────────────────────
# La pestaña 'Correos' usa los MISMOS filtros que las de teléfonos sobre otra base
# (correos.csv, una fila por obligación y correo). En vez de duplicar build_mask,
# unique_values, etc., se guarda el estado de cada base por separado y, mientras
# dura una petición de correos, se pone el de correos en global_data y luego se
# devuelve el de teléfonos. Las exclusiones (Alarmas/Pagos) son las mismas.
# Flask corre con threaded=True: el candado evita que dos peticiones se crucen.
BASE_KEYS = ('df_base', 'arr', 'cached_uniq', 'last_global_hash',
             'exclude_mask', 'exclude_mask_key', 'exclude_match', 'dsg_dia', 'sms_claves',
             'exclude_mask_p', 'exclude_mask_p_key')
_base_lock = threading.RLock()


@contextmanager
def usar_base(nombre):
    with _base_lock:
        if nombre != 'correos':
            yield
            return
        estado = global_data.get('correos_state') or {}
        guardado = {k: global_data.get(k) for k in BASE_KEYS}
        for k in BASE_KEYS:
            global_data[k] = estado.get(k)
        try:
            yield
        finally:
            global_data['correos_state'] = {k: global_data.get(k) for k in BASE_KEYS}
            for k, v in guardado.items():
                global_data[k] = v


def _cuadrante_por_doc():
    """{DNI: cuadrante} de la base de TELEFONOS cargada, o None. Se llama fuera de
    usar_base('correos'), cuando global_data tiene la base de telefonos."""
    if not global_data['files_loaded'].get('base'):
        return None
    df = global_data.get('df_base')
    if df is None or 'cuadrante_cobranza' not in df.columns:
        return None
    t = pd.DataFrame({'d': _dim_txt(df['doc_cartera']).to_numpy(dtype=object),
                      'q': _dim_txt(df['cuadrante_cobranza']).to_numpy(dtype=object)})
    t = t[(t['d'] != '') & (t['q'] != '')].drop_duplicates('d')
    return t.set_index('d')['q'] if len(t) else None


def registrar_correos(df):
    """Prepara y registra correos.csv como segunda base, sin tocar la de teléfonos.

    correos.py no calcula cuadrantes: si correos.csv no los trae, se toman de la
    base de telefonos cargada (mismo DNI), asi la pestaña Correos filtra con los
    mismos cuadrantes que las demas. Si los telefonos se cargan DESPUES (en /upload
    pueden venir en cualquier orden), /upload vuelve a llamar a esta funcion."""
    global_data['correos_raw'] = df
    mapa = _cuadrante_por_doc()
    with usar_base('correos'):
        base_cargada = global_data['files_loaded'].get('base', False)
        df = prepare_base_df(df.copy())
        if mapa is not None:
            q = _dim_txt(df['cuadrante_cobranza'])
            vacio = q == ''
            if vacio.any():
                q = q.where(~vacio, _dim_txt(df['doc_cartera']).map(mapa).fillna(''))
                df['cuadrante_cobranza'] = q.astype('category') if 'cuadrante_cobranza' in CAT_COLS else q
                df['cuad_num'] = pd.to_numeric(q.str.extract(r'(?i)^\s*(?:PRIORIDAD\s*|P)(\d)', expand=False),
                                               errors='coerce').fillna(0).astype('int8')
        # En esta base la unidad es el correo: va en 'numero' para que los conteos
        # ('únicos') y la deduplicación del export cuenten correos (en minúscula).
        df['numero'] = _txt(df['correo']).str.strip().str.lower()
        register_base_df(df)
        global_data['files_loaded']['base'] = base_cargada
        global_data['files_loaded']['correos'] = True

COL_MAPPING = {
    'idsegmento': ['idsegmento', 'ID_SEGMENTO', 'segmento'],
    'rangocapital': ['rangocapital', 'RANGO_CAPITAL', 'rango_capital'],
    'fechaultimagestion': ['fechaultima gestion', 'fechaultimagestion', 'FechaUltimaGestion', 'FECHA_ULTIMA_GESTION', 'fecha_ultima_gestion', 'FechaUltima'],
    'doc_cartera': ['Doc_Cartera', 'doc_cartera', 'DOC_CARTERA', 'Documento', 'documento'],
    'idobligacion': ['idObligacion', 'IdObligacion', 'ID_OBLIGACION', 'idobligacion'],
    'numero': ['Numero', 'numero', 'NUMERO', 'Telefono', 'telefono', 'TELEFONO', 'nro_telefono', 'NroTelefono'],
    'anio_castigo': ['anio_castigo', 'ANIO_CASTIGO', 'anioCastigo', 'anio'],
    'mejorcodigo': ['MejorCodigo', 'mejorcodigo', 'codigogestion'],
    'nrogestiones': ['NroGestiones', 'NROGESTIONES', 'nro_gestiones', 'nrogestiones'],
    'tipo_iniciogestion': ['Tipo_InicioGestion', 'tipo_iniciogestion', 'TIPO_INICIOGESTION', 'TipoInicioGestion'],
    'plan_regulador': ['plan_regulador', 'PLAN_REGULADOR', 'planregulador', 'PlanRegulador'],
    'cartera': ['Cartera', 'cartera', 'CARTERA'],
    'cosecha': ['cosecha', 'Cosecha', 'COSECHA'],
    'tipoctobusqueda': ['tipoCtobusqueda', 'tipoctobusqueda', 'TIPOCTOBUSQUEDA', 'tipoCto'],
    'operador_id': ['Operador_id', 'operador_id', 'OPERADOR_ID', 'Operador', 'operador', 'OPERADOR'],
    'mejorestadocontacto': ['MejorEstadoContacto', 'mejorestadocontacto', 'MEJOR_ESTADO_CONTACTO', 'MEJORESTADOCONTACTO'],
    'cuadrante_cobranza': ['Cuadrante_Cobranza', 'cuadrante_cobranza', 'Cuadrante'],
    'nombredeudor': ['NombreDeudor', 'nombredeudor', 'NOMBREDEUDOR'],
    'nombre_pila': ['Nombre', 'nombre', 'NOMBRE', 'PrimerNombre'],
    'desc_campania': ['desc_campania', 'DESC_CAMPANIA'],
    'campana_id': ['campana_id', 'CAMPANA_ID', 'idCampana'],
    'plazo': ['plazo', 'PLAZO'],
    'origen': ['origen', 'ORIGEN'],
    'fechacompra': ['fechacompra', 'FechaCompra', 'FECHACOMPRA', 'FechComp', 'fechcomp', 'fecha_compra'],
    'sueldo': ['Sueldo', 'sueldo', 'SUELDO'],
    # Orden_Correo (correos.csv, TAREA-039): 1 = correo mas reciente del cliente; usa el mismo filtro que Rank.
    'rank': ['rank', 'Rank', 'clasificacion_numero', 'rank_telefono', 'Orden_Correo'],
    'producto': ['producto', 'PRODUCTO'],
    'inbound': ['inbound', 'INBOUND'],
    'solicitud_credito': ['solicitud_credito', 'SOLICITUD_CREDITO'],
    # = YEAR(telefono.FechaUltimaAct) en telefonos1.py: año de actualizacion del telefono.
    # 'Anio_telf' es el nombre que usa el HTML de la otra version para el mismo dato.
    'anio_enriquecimiento': ['anio_enriquecimiento', 'anio enriquecimiento', 'año enriquecimiento',
                             'Anio_telf', 'anio_telf', 'ANIO_TELF', 'AnioTelf', 'anio_telefono', 'ANIO_TELEFONO'],
    # Ultimo codigo de gestion del cliente (telefonos1.py) -> filtro 'Último Código'.
    'ultimocodigo': ['UltimoCodigo', 'ultimocodigo', 'ULTIMO_CODIGO', 'Ultimo_Codigo'],
    # Edad del deudor (telefonos1.py, get_demograficos) -> filtro de rango 'Edad'.
    'edad': ['Edad', 'edad', 'EDAD', 'edad_cliente', 'EdadCliente'],
    # Top N (TAREA-058): se ordena por el Score de Crm_Sistema ('score', aqui debajo; TAREA-078) si la base
    # lo trae; si no, por score_modelo (modelo Cartera_A, cartera 57); si no, por valor_negociacion
    # (00_motor_priorizacion.py: p_negociacion x monto, la misma columna con la que el motor arma los cuadrantes).
    'score_modelo': ['score_modelo', 'Score_Modelo', 'SCORE_MODELO'],
    'valor_negociacion': ['valor_negociacion', 'Valor_Negociacion', 'VALOR_NEGOCIACION'],
    # Score de Crm_Sistema (obligacion.Score, telefonos1.py desde 2026-11): lo escriben de noche el modelo
    # Cartera_A y 04_escribir_prioridades.py. NO es el score del motor (score_modelo / valor_negociacion).
    # Sale en el export 'General (Todo)' y, desde TAREA-078, es el primero que usa el Top N.
    'score': ['Score', 'SCORE', 'score'],
    # Score del TELEFONO (0-100, mayor = mejor; telefonos1.py / 03_scoring_telefonos.py). Solo ordena los
    # telefono, telefono2, ... de Manual_Crm_Sistema y Predictivo; no es filtro ni sale en 'General (Todo)'.
    'score_numero': ['Score_Numero', 'score_numero', 'SCORE_NUMERO', 'score_telefono'],
    'prioridad': ['prioridad', 'PRIORIDAD'],
    'dias_mora': ['dias_mora', 'DIAS_MORA', 'dias mora'],
    'nuevo': ['NUEVO', 'nuevo', 'Nuevo'],
    # Solo existe en correos.csv (TAREA-039). En las bases de teléfonos queda vacía y
    # NO sale en el export 'General (Todo)' (ver format_export_df).
    'correo': ['Correo', 'correo', 'CORREO', 'direccion_correo'],
    # Usadas por los tenores de CARTERA_B Activa. Sin registrarlas aqui NO se leen del
    # CSV (la carga filtra por usecols=is_needed_col) y el mensaje sale con el
    # hueco vacio: "debe abonar S/" sin monto.
    'moneda': ['moneda', 'MONEDA', 'Moneda'],
    'fecha_vencimiento': ['fecha_vencimiento', 'FECHA_VENCIMIENTO', 'FechaVencimiento'],
    'deuda_vencida': ['deuda_vencida', 'DEUDA_VENCIDA', 'DeudaVencida'],
    'totaldeuda': ['TotalDeuda', 'totaldeuda', 'TOTALDEUDA', 'deuda_total'],
    # Campo {total_capital} del tenor propio (CARTERA_B Activa). Moneda de origen, igual
    # que TotalDeuda. NO sale en el export 'General (Todo)' (ver format_export_df).
    'total_capital': ['TotalCapital', 'totalcapital', 'TOTALCAPITAL', 'total_capital'],
    # Campo {monto_campania} del tenor propio. Tampoco sale en 'General (Todo)'.
    'monto_campania': ['monto_campania', 'Monto_Campania', 'MONTO_CAMPANIA', 'monto_campana'],
    # Resultado del IVR por numero que escribe 03_scoring_telefonos.py v2
    # ("IVR contesto 29-09", "IVR invalido 22-09 (3 dias)", ...). Alimenta el
    # filtro 'Resultado IVR'. NO sale en el export 'General (Todo)' (ver format_export_df).
    'estado_ht': ['Estado_HT', 'estado_ht', 'ESTADO_HT']
}

NEEDED_COLS = set(['nrooperacion', 'operacion', 'idtelefono', 'idcartera'])
for candidates in COL_MAPPING.values():
    NEEDED_COLS.update([c.lower().strip() for c in candidates])

def is_needed_col(col_name):
    return str(col_name).lower().strip() in NEEDED_COLS


# ── Avance REAL de la carga en el servidor (TAREA-073 ronda 3, Analista 4-11 12:20: «no tiene sentido una
# barra que no me dé todo el tiempo real»). La pagina pregunta /avance cada segundo.
# Etapas: recibir (Flask recibe el archivo) -> leer (% = bytes leidos del CSV) -> preparar -> filtros.
_avance = {'activo': False, 'etapa': '', 'pct': None, 'filas': 0, 't0': 0.0, 't_etapa': 0.0}
_avance_lock = threading.Lock()


def _av(etapa=None, pct=None, filas=None, activo=None):
    with _avance_lock:
        ahora = time.time()
        if activo is not None:
            _avance['activo'] = activo
            if activo:
                _avance.update(t0=ahora, filas=0, pct=None)
        if etapa is not None and etapa != _avance['etapa']:
            if _avance['etapa'] and _avance['t_etapa']:
                print(f"[carga] {_avance['etapa']}: {ahora - _avance['t_etapa']:.1f} s")
            _avance.update(etapa=etapa, t_etapa=ahora, pct=None)
        if pct is not None:
            _avance['pct'] = pct
        if filas is not None:
            _avance['filas'] = filas


class _CuentaBytes(io.RawIOBase):
    """Envuelve el archivo y cuenta los bytes que pandas va leyendo: eso es el % real de la lectura."""
    def __init__(self, fh, total):
        self.fh, self.total, self.leidos = fh, max(int(total or 0), 1), 0

    def readable(self):
        return True

    def readinto(self, b):
        data = self.fh.read(len(b))
        n = len(data)
        b[:n] = data
        self.leidos += n
        _av(pct=min(self.leidos / self.total, 1.0))
        return n


def leer_base_con_avance(fh, total):
    """Mismo lector que ya se usaba (motor C de pandas, dtype=str, solo columnas necesarias), pero por
    partes de 200 mil filas para informar el avance. El motor pyarrow nunca se usaba: fallaba siempre
    («usecols callable», registro del servidor de Analista) y caia aqui. Resultado identico al de antes."""
    _av(etapa='leer', pct=0.0, filas=0)
    lector = io.BufferedReader(_CuentaBytes(fh, total), buffer_size=1 << 20)
    partes, filas = [], 0
    for ch in pd.read_csv(lector, usecols=is_needed_col, low_memory=False, dtype=str, chunksize=200_000):
        partes.append(ch)
        filas += len(ch)
        _av(filas=filas)
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def preparar_y_registrar(df):
    _av(etapa='preparar')
    df = prepare_base_df(df)
    _av(etapa='filtros')
    with usar_base('telefonos'):
        register_base_df(df)


TENORES_CARTERA_B = {
    "1": "{banco}: {nombre_deudor}, aún puedes regularizar tu deuda. Hazlo hoy y evita recargos. WhatsApp {nro_operador}.",
    "2": "Empieza la semana al día. {nombre_deudor}, pago {banco} pendiente. Regulariza ahora o comunícate al {nro_operador}.",
    "3": "{banco}: ¡Ultima oportunidad! A cierre de mes tenemos un descuento especial. Escríbenos al {nro_operador}.",
    "4": "{banco}: {nombre_deudor}, cancela tu deuda ahora mismo y aprovecha el descuento, valido solo hasta hoy. Escríbenos al {nro_operador}.",
    "5": "{banco}: {nombre_deudor}, RECORDATORIO para regularizar tu deuda pendiente esta quincena. Escríbenos hoy al {nro_operador}.",
    "6": "{banco}: ULTIMA OPORTUNIDAD. {nombre_deudor}, regulariza tu deuda ahora para mayores facilidades de pago. Escríbenos al {nro_operador}.",
    "7": "{nombre_deudor}, usa tu CTS y liquida tu deuda en {banco} con descuento especial. Escríbenos hoy al {nro_operador}.",
    "8": "{nombre_deudor}, aprovecha el abono de tu CTS para regularizar tu deuda en {banco} con un descuento especial. Escríbenos: {nro_operador}.",
    "9": "{banco}: {nombre_deudor}, tu deuda tiene un descuento de hasta {descuento}%, valido solo este mes. Escríbenos al {nro_operador}.",
    "10": "Últimos días {banco}: {nombre_deudor}, tienes saldo pendiente. Regulariza hoy y evita gestión adicional. Comunicate al {nro_operador}",
    "11": "{banco}: {nombre_deudor}, regulariza hoy y ahorra un {descuento}%. Escribenos al {nro_operador}.",
    "12": "{nombre_deudor}, liquida tu cuenta en {banco}, ahorrate un {descuento}% sin recargos. Info al {nro_operador}.",
    "13": "{banco}: {nombre_deudor}, ahorra un {descuento}% pagando tu deuda hoy. Promocion valida en: {nro_operador}.",
    "14": "Hoy cierre {banco}. {nombre_deudor}, regulariza con un descuento ÚNICO válido solo por este fin de mes. Evita recargos. WhatsApp: {nro_operador}",
    "15": "Última oportunidad, {nombre_deudor}. Aprovecha tu descuento ÚNICO por cierre en {banco}. Esta oferta expira terminando el día. Escríbenos: {nro_operador}",
    "16": "{banco}: {nombre_deudor}, estás a un paso de ponerte al día. Paga hoy y evita gestiones adicionales. Más info al {nro_operador}"
}

TENORES_CARTERA_B_ACTIVA = {
    "1": "{banco}: Consulte el saldo pendiente de su {producto} y medios de pago de forma inmediata escribiendo por WhatsApp al {nro_operador}",
    "2": "{banco}: Descuento por PLANILLA no cubrio el monto de tu cuota, debe abonar {moneda}{deuda_vencida}, su calificacion crediticia podria verse afectada. Escribenos al {nro_operador}",
    "3": "{banco}: tiene saldo pendiente {moneda}{deuda_vencida} en su {producto}. Si tiene cuenta CARTERA_B, puede pagar por DEBITO AUTOMATICO. Escribenos al WhatsApp {nro_operador}",
    "4": "Ahora puede regularizar su saldo pendiente en AGENCIA, agente KasNet con tu DNI. Tambien puede transferir a su cuenta {banco} y solicitar el DEBITO al {nro_operador}",
    "5": "{banco}: Su {producto} presenta {dias_mora} dias de atraso. Saldo Pendiente: {moneda}{deuda_vencida}. Evite cargos adicionales efectuando su pago en nuestras AGENCIAS",
    "6": "{banco}: Mantiene saldo pendiente de {moneda}{deuda_vencida} en su {producto}. Evite intereses y proteja su historial crediticio pagando HOY. WhatsApp {nro_operador}",
    "7": "{banco}: No registramos el pago de su {producto}. Saldo pendiente: {moneda}{deuda_vencida}. Evite recargos efectuando su pago en nuestras AGENCIAS. WhatsApp {nro_operador}",
    "8": "{banco}: {nombre_deudor}, ya esta por vencer el pago de su {producto}. Cancele hoy {moneda}{deuda_vencida} o reciba ayuda de un asesor comunicandote al {nro_operador}"
}

TENORES_OTROS = {
    "1": "{banco}: {nombre_deudor}, aún puedes regularizar tu deuda. Hazlo hoy y evita recargos. Escribenos al {nro_operador}.",
    "2": "Empieza la semana al día. {nombre_deudor}, pago {banco} pendiente. Regulariza ahora o comunícate al {nro_operador}.",
    "3": "{banco}: ¡Ultima oportunidad! A cierre de mes tenemos un descuento especial. Escribenos al {nro_operador}.",
    "4": "{banco}: {nombre_deudor}, cancela tu deuda ahora mismo y aprovecha el descuento, valido solo hasta hoy. Escribenos al {nro_operador}.",
    "5": "{banco}: {nombre_deudor}, RECORDATORIO para regularizar tu deuda pendiente esta quincena. Escribenos hoy al {nro_operador}.",
    "6": "{banco}: ULTIMA OPORTUNIDAD. {nombre_deudor}, regulariza tu deuda ahora para mayores facilidades de pago. Escribenos al {nro_operador}.",
    "7": "{nombre_deudor}, usa tu CTS y liquida tu deuda en {banco} con descuento especial. Escribenos hoy al {nro_operador}.",
    "8": "{nombre_deudor}, aprovecha el abono de tu CTS para regularizar tu deuda en {banco} con un descuento especial. Escribenos al {nro_operador}.",
    "9": "{banco}: {nombre_deudor}, tu deuda tiene un descuento especial, valido solo este mes. Escribenos al {nro_operador}.",
    "10": "Últimos días {banco}: {nombre_deudor}, tienes saldo pendiente. Regulariza hoy y evita gestión adicional. Comunicate al {nro_operador}",
    "11": "{banco}: {nombre_deudor}, regulariza hoy y ahorra un {descuento}%. Escribenos al {nro_operador}.",
    "12": "{nombre_deudor}, liquida tu cuenta en {banco}, ahorrate un {descuento}% sin recargos. Info al {nro_operador}.",
    "13": "{banco}: {nombre_deudor}, ahorra un {descuento}% pagando tu deuda hoy. Promocion valida en: {nro_operador}.",
    "14": "Hoy cierre {banco}. {nombre_deudor}, regulariza con un descuento ÚNICO válido solo por este fin de mes. Evita recargos. WhatsApp: {nro_operador}",
    "15": "Última oportunidad, {nombre_deudor}. Aprovecha tu descuento ÚNICO por cierre en {banco}. Esta oferta expira terminando el día. Escríbenos: {nro_operador}",
    "16": "{banco}: {nombre_deudor}, estás a un paso de ponerte al día. Paga hoy y evita gestiones adicionales. Más info al {nro_operador}"
}

# --- Tenor propio (SMS corto / largo) ----------------------------------------
# Los campos que se pueden usar en un tenor escrito por el usuario salen de los
# tenores de arriba: si un campo aparece en alguno, _armar_mensaje() ya sabe
# llenarlo. Si agregas un tenor con un campo nuevo (y lo resuelves en
# _armar_mensaje), aparece solo en el editor del dashboard.
_RX_CAMPO = re.compile(r'\{([a-zA-Z_]+)\}')


def _campos_de(*tenores):
    return sorted({c for t in tenores for pl in t.values() for c in _RX_CAMPO.findall(pl)})


# Campos que ningun tenor fijo usa todavia pero que el tenor propio de CARTERA_B Activa
# puede llevar. Cada uno se resuelve en _armar_mensaje().
CAMPOS_EXTRA_ACTIVA = ['total_capital']
# Igual, pero para TODAS las carteras (CARTERA_B, Activa, Cartera_A, Cartera_H, Cartera_R...).
CAMPOS_EXTRA_TODAS = ['monto_campania', 'total_deuda']

CAMPOS_TENOR = sorted(set(_campos_de(TENORES_CARTERA_B, TENORES_CARTERA_B_ACTIVA, TENORES_OTROS))
                      | set(CAMPOS_EXTRA_ACTIVA) | set(CAMPOS_EXTRA_TODAS))
# Campos que solo se ofrecen con CARTERA_B Activa (producto, moneda, deuda, mora, capital).
CAMPOS_SOLO_ACTIVA = sorted((set(_campos_de(TENORES_CARTERA_B_ACTIVA)) - set(_campos_de(TENORES_CARTERA_B, TENORES_OTROS)))
                            | set(CAMPOS_EXTRA_ACTIVA))
TENOR_CUSTOM_MAX = 480   # tope de seguridad del texto escrito (antes de reemplazar campos)


def validar_tenor_custom(texto):
    """(texto_limpio, error). Error si esta vacio o usa un campo que no existe."""
    t = re.sub(r'\s+', ' ', str(texto or '')).strip()
    if not t:
        return None, 'Escribe el tenor propio (o elige uno de la lista).'
    if len(t) > TENOR_CUSTOM_MAX:
        return None, f'El tenor propio es muy largo ({len(t)} caracteres; máximo {TENOR_CUSTOM_MAX}).'
    malos = sorted({c for c in _RX_CAMPO.findall(t) if c not in CAMPOS_TENOR})
    if malos:
        return None, ('El tenor propio usa campos que no existen: ' + ', '.join('{' + c + '}' for c in malos) +
                      '. Usa solo: ' + ', '.join('{' + c + '}' for c in CAMPOS_TENOR) + '.')
    return t, None


# --- Tenores guardados (TAREA-088, Analista 2026-11-24) ---------------------------
# Analista: «falta un boton q guarde algun tenor propio q me guste ... o q elimine», «la eliminacion
# con doble confirmacion». El tenor propio que se guarda con «💾 Guardar este tenor» queda en
# tenores_guardados.json, junto a este app.py (cada PC tiene los suyos; no se toca el codigo).
# Borrar no lo pierde: pasa a 'papelera' en el mismo archivo (se recupera a mano si hace falta).
TENORES_GUARDADOS_PATH = Path(__file__).resolve().parent / 'tenores_guardados.json'
TENORES_GUARDADOS_MAX = 50
_tg_lock = threading.Lock()


def _tg_leer(estricto=False):
    """{'guardados': [...], 'papelera': [...]}. Si el archivo esta danado: estricto -> error
    (para no pisarlo al guardar); si no, lista vacia (el dashboard sigue funcionando)."""
    try:
        with open(TENORES_GUARDADOS_PATH, encoding='utf-8') as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError('formato inesperado')
        return {'guardados': [t for t in (d.get('guardados') or []) if isinstance(t, dict) and t.get('texto')],
                'papelera': list(d.get('papelera') or [])}
    except FileNotFoundError:
        return {'guardados': [], 'papelera': []}
    except Exception as e:
        if estricto:
            raise
        print(f'[tenores_guardados] no se pudo leer {TENORES_GUARDADOS_PATH}: {e}')
        return {'guardados': [], 'papelera': []}


def _tg_escribir(d):
    tmp = TENORES_GUARDADOS_PATH.with_name(TENORES_GUARDADOS_PATH.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, TENORES_GUARDADOS_PATH)


def _tg_id(t):
    try:
        return int(t.get('id'))
    except (TypeError, ValueError):
        return 0


def clean_doc(val):
    if pd.isna(val): return ''
    s = str(val).strip()
    if s.endswith('.0'): s = s[:-2]
    return s

def clean_str(v):
    if pd.isna(v): return ''
    return str(v).strip().upper()

def assign_sueldo_range(val):
    try:
        v = float(str(val).replace(',', '.'))
    except:
        return '0.- [Sin dato / 0]'
    
    if v <= 0: return '0.- [Sin dato / 0]'
    elif v <= 1000: return '1.- [1 - 1000]'
    elif v <= 2000: return '2.- [1001 - 2000]'
    elif v <= 3000: return '3.- [2001 - 3000]'
    elif v <= 5000: return '4.- [3001 - 5000]'
    elif v <= 8000: return '5.- [5001 - 8000]'
    else: return '6.- [+8000]'

def cap_rank(val):
    s = str(val).strip()
    m = re.match(r'^(\d)', s)
    return int(m.group(1)) if m else 0

def clean_date(val):
    if pd.isna(val) or val == '': return None
    try:
        return pd.to_datetime(val).strftime('%Y-%m-%d')
    except:
        return None

def normalize_columns(df):
    new_cols = {}
    used_targets = set()
    # Remove any identically named columns first (keep first)
    df = df.loc[:, ~df.columns.duplicated()]
    
    for col in df.columns:
        c_lower = str(col).strip().lower()
        for k, candidates in COL_MAPPING.items():
            if any(c.lower() == c_lower for c in candidates):
                if k not in used_targets:
                    new_cols[col] = k
                    used_targets.add(k)
                break
    df.rename(columns=new_cols, inplace=True)
    
    # Fill missing essential columns
    for k in COL_MAPPING.keys():
        if k not in df.columns:
            df[k] = ''
    return df

def _fmt_monto(v):
    """Monto listo para un SMS: 1553.0 -> '1,553.00'. Devuelve '' si no es un
    numero valido o si es cero, para que la red de seguridad de abajo descarte
    el mensaje en vez de mandar 'debe abonar S/ X'."""
    try:
        n = float(str(v).replace(',', '').strip())
    except (TypeError, ValueError):
        return ''
    if not np.isfinite(n) or n <= 0:
        return ''
    return f"{n:,.2f}"


# --- CONFIGURACIÓN DE TELÉFONOS POR CARTERA (TAREA-089 v2) ---
# Los números de las asesoras NO están en el código: se leen de asesoras_sms.json, junto a este app.py
# Desde el 2026-11-26 asesoras_sms.json SÍ va en el repo con los números reales (son corporativos, Analista).
# Para cambiar un número, edita ese archivo y reinicia el dashboard. asesoras_sms.ejemplo.json muestra
# la forma con números falsos.
# Sin asesoras_sms.json el dashboard abre igual, pero NO exporta SMS (para no mandar números falsos).
#
# Formato v2 (Analista_C, 2026-11-26), compatible con el v1 de TAREA-089. Por cartera, en "carteras":
#   "default"    : número de la bolsa ('' = el de Asesora_Principal).
#   "personas"   : {idPersona: numero} (v2). El idPersona es el «ID» que sale en el checklist de
#                  «Asesoras para el SMS» con la BD Crm_Sistema conectada; el dashboard reconoce solo sus
#                  operador_id en campana_gestor. Es lo más seguro: el número sigue a la persona aunque
#                  cambie de operador_id. Sin conexión a la BD no se usa.
#   "operadores" : {operador_id: numero}, como en v1 (el checklist muestra «op ...» de cada una).
#   "por_nombre" : {primer nombre: numero} (v2, opcional).
# Con la BD conectada, «Asesoras para el SMS» muestra SOLO las asesoras activas en campana_gestor para
# las campañas de cada cartera, y el número de cada una sale de "personas", luego "operadores" y luego
# "por_nombre". Una asesora activa sin número va con el de Asesora_Principal ("nro_asesora_principal").
# Además: "nombres" = {numero: nombre} para el Resumen de estrategia, y "cartera_g_asesoras" =
# {Gestor_id: {nombre, nro}} para el dashboard de Cartera_G (cartera_g.js, vía /config_sms).
# Un asesoras_sms.json v1 (solo "operadores") sigue funcionando igual que antes.
ASESORAS_SMS_PATH = Path(__file__).resolve().parent / 'asesoras_sms.json'


def _ids_nro(d, como_int=False):
    """{id: numero} con el id limpio ('123', '123.0' -> 123 o '123') y el número como texto."""
    out = {}
    for k, n in (d or {}).items():
        kk = re.sub(r'\.0$', '', str(k).strip())
        if not kk or not n:
            continue
        out[int(kk) if como_int and kk.lstrip('-').isdigit() else kk] = str(n).strip()
    return out


def _cargar_asesoras_sms():
    """(CONFIG_TELEFONOS, DEFAULT_GENERAL, NOMBRE_OPERADOR, cartera_g, error). error = None si se leyó bien."""
    try:
        # utf-8-sig: acepta el archivo guardado con BOM (Bloc de notas / PowerShell) o sin él
        with open(ASESORAS_SMS_PATH, encoding='utf-8-sig') as fh:
            d = json.load(fh)
        cfg = {}
        for g, v in (d.get('carteras') or {}).items():
            v = v or {}
            cfg[g] = {'default': str(v.get('default') or ''),
                      'operadores': _ids_nro(v.get('operadores'), como_int=True)}
            if v.get('personas'):                                 # v2
                cfg[g]['personas'] = _ids_nro(v.get('personas'))
            por_nombre = v.get('por_nombre') or v.get('nombres')  # v2
            if por_nombre:
                cfg[g]['nombres'] = {str(k): str(n) for k, n in por_nombre.items() if n}
        nro = str(d.get('nro_asesora_principal') or '')
        if not nro or not cfg:
            raise ValueError('le falta "nro_asesora_principal" o "carteras"')
        cartera_g = {str(k): {'nombre': str((a or {}).get('nombre') or ''), 'nro': str((a or {}).get('nro') or '')}
                  for k, a in (d.get('cartera_g_asesoras') or {}).items()}
        return cfg, nro, {str(k): str(v) for k, v in (d.get('nombres') or {}).items()}, cartera_g, None
    except FileNotFoundError:
        err = (f'Falta {ASESORAS_SMS_PATH.name} (números de las asesoras) en {ASESORAS_SMS_PATH.parent}. '
               f'Copia asesoras_sms.ejemplo.json como asesoras_sms.json y pon los números reales.')
    except Exception as e:
        err = f'No se pudo leer {ASESORAS_SMS_PATH.name}: {e}'
    print(f'[asesoras_sms] {err}')
    return {}, '', {}, {}, err


CONFIG_TELEFONOS, DEFAULT_GENERAL, NOMBRE_OPERADOR, CARTERA_G_ASESORAS, ASESORAS_SMS_ERROR = _cargar_asesoras_sms()


def _es_activa(row):
    cartera_str = str(row.get('cartera', '')).upper()
    return ('ACTIVA' in cartera_str or str(row.get('idcartera', '')) == '44' or str(row.get('cartera', '')) == '44')


def _grupo_de(row):
    """Grupo de CONFIG_TELEFONOS al que pertenece la fila."""
    cartera_str = str(row.get('cartera', '')).upper()
    if _es_activa(row):
        return 'CARTERA_B_ACTIVA'
    if 'CARTERA_H' in cartera_str:
        return 'CARTERA_H'
    if 'CARTERA_R' in cartera_str or 'CARTERA_C' in cartera_str:
        return 'Cartera_R'
    if 'CARTERA_B' in cartera_str:
        return 'CARTERA_B_CASTIGO'
    if 'CARTERA_A' in cartera_str:
        return 'CARTERA_A'
    if 'CARTERA_G' in cartera_str:
        return 'CARTERA_G'
    return 'OTROS'


def _op_id(row):
    try:
        return int(float(row.get('operador_id', 0)))
    except (TypeError, ValueError):
        return 0


def _doc_key(row):
    d = str(row.get('doc_cartera', '')).strip()
    return '' if d.lower() == 'nan' else d


def _nro_propio(row):
    """Numero de la asesora propia del cliente (CONFIG_TELEFONOS), o None si es de la bolsa."""
    cfg = CONFIG_TELEFONOS.get(_grupo_de(row))
    if not cfg:
        return None
    nro = (cfg.get('operadores') or {}).get(_op_id(row))   # una cartera puede tener solo 'personas'
    return str(nro) if nro else None


def _sin_tildes(t):
    return unicodedata.normalize('NFD', str(t or '')).encode('ascii', 'ignore').decode('ascii')


def _primer_nombre(nombre):
    """'Asesor_17' -> 'ASESOR_17' (primera palabra, sin tildes, en mayusculas)."""
    t = re.sub(r'\s+', ' ', _sin_tildes(nombre)).strip().upper()
    return t.split(' ')[0] if t else ''


def _nid(v):
    """Id como texto limpio: 123, 123.0, ' 123 ' -> '123'; nulos/'nan' -> ''."""
    if v is None:
        return ''
    try:
        if pd.isna(v):
            return ''
    except (TypeError, ValueError):
        pass
    s = re.sub(r'\.0$', '', str(v).strip())
    return '' if s.lower() in ('', 'nan', 'none', 'null') else s


def _por_combinacion(df, cols, fn):
    """fn(fila como dict con esas columnas) UNA vez por combinacion distinta de valores; devuelve un
    array (object) con el resultado de cada fila. Con cientos de miles de filas y pocas combinaciones
    (carteras, campaña x operador) es mucho mas rapido que llamar fn fila por fila."""
    n = len(df)
    cols = [c for c in cols if c in df.columns]
    if not cols:
        res = np.empty(n, dtype=object)
        res[:] = [fn({})] * n
        return res
    codigo = np.zeros(n, dtype=np.int64)
    for c in cols:
        s = df[c]
        if isinstance(s.dtype, pd.CategoricalDtype):
            cc, k = s.cat.codes.to_numpy().astype(np.int64) + 1, len(s.cat.categories) + 1
        else:
            cc, u = pd.factorize(s)
            cc, k = cc.astype(np.int64) + 1, len(u) + 1
        codigo = codigo * k + cc
    _u, primera, inv = np.unique(codigo, return_index=True, return_inverse=True)
    reps = df[cols].iloc[primera].to_dict('records')
    vals = np.empty(len(reps), dtype=object)
    vals[:] = [fn(r) for r in reps]
    return vals[np.asarray(inv).ravel()]


def _sms_claves(df, pmap=None):
    """(grupos, docs, propia) de cada fila para el SMS. propia = Persona_id de su asesora activa en
    campana_gestor por (campana_id, operador_id) si hay BD (pmap), o el numero de su asesora en
    CONFIG_TELEFONOS si no hay; '' = cliente de la bolsa."""
    grupos = _por_combinacion(df, ['cartera', 'idcartera'], _grupo_de)
    docs = _dim_txt(df['doc_cartera']).to_numpy(dtype=object) if 'doc_cartera' in df.columns \
        else np.full(len(df), '', dtype=object)
    return grupos, docs, _sms_propia(df, pmap)


def _persona_activa(df, pmap):
    """Persona_id ('' si no hay) de cada fila: la asesora activa en campana_gestor para su
    (campana_id, operador_id). La usan Manual_Crm_Sistema (gestor_series) y SMS (_sms_propia)."""
    if not pmap:
        return np.full(len(df), '', dtype=object)
    look = {(c, o): str(p) for (c, o), p in pmap.items()}
    return _por_combinacion(df, ['campana_id', 'operador_id'],
                            lambda r: look.get((_nid(r.get('campana_id')), _nid(r.get('operador_id'))), ''))


def _sms_propia(df, pmap=None):
    """Asesora propia de cada fila (ver _sms_claves): Persona_id con BD, numero de CONFIG sin BD, o ''."""
    if pmap:
        return _persona_activa(df, pmap)
    return _por_combinacion(df, ['cartera', 'idcartera', 'operador_id'], lambda r: _nro_propio(r) or '')


def _mascara_sms_off(grupos, docs, propia, off, con_doc=None, dentro=None):
    """True en las filas que NO reciben SMS por tener desmarcada a su asesora: las suyas y, del mismo
    cliente en la misma cartera, las de la bolsa. La usan el export (plan_sms) y los contadores de
    arriba de la pestaña (_fuera_por_asesor), asi los dos quitan exactamente lo mismo."""
    n = len(docs)
    if not off or not n:
        return np.zeros(n, dtype=bool)
    if con_doc is None:
        con_doc = docs != ''
    tiene = propia != ''
    es_off = tiene & pd.Series(propia, dtype=object).isin(off).to_numpy()
    if dentro is not None:      # solo las filas que pasan los filtros (como en el export)
        es_off &= dentro
    if not es_off.any():
        return es_off
    con = es_off & con_doc
    pares = set(zip(grupos[con].tolist(), docs[con].tolist()))
    cand = np.flatnonzero(~tiene & con_doc & pd.Series(docs).isin({d for _g, d in pares}).to_numpy())
    if len(cand):
        g_c, d_c = grupos[cand].tolist(), docs[cand].tolist()
        sel = np.fromiter(((g, d) in pares for g, d in zip(g_c, d_c)), dtype=bool, count=len(cand))
        es_off = es_off.copy()
        es_off[cand[sel]] = True
    return es_off


def _fuera_por_asesor(data, mask=None):
    """Mascara (sobre la base cargada) de las filas que NO salen por los asesores desmarcados, o None.
    Asi «Teléfonos únicos», «Clientes únicos» y los cuadrantes bajan al desmarcar, con la misma regla
    del export de cada pestaña:
      SMS corto / largo (smsOff, Analista 2026-11-19): _mascara_sms_off.
      Manual_Crm_Sistema (gestoresOff): el cliente sale si su asesor (el de su primera fila, como en el
        export, que deduplica por documento) esta desmarcado. El reparto es siempre parejo
        (2026-11-24): los clientes sin asesor se reparten, asi que se quedan. Necesita la BD.
    Las claves de cada fila se calculan una vez por base y por conexion a la BD."""
    ch = data.get('channel_filters') or {}
    key = data.get('key')
    if key in ('smsc', 'smsl'):
        off = {str(x) for x in (ch.get('smsOff') or [])}
    elif key == 'mans':
        off = {str(x) for x in (ch.get('gestoresOff') or [])}
    else:
        return None
    if not off:
        return None
    df, arr = global_data.get('df_base'), global_data.get('arr')
    if df is None or df.empty or arr is None:
        return None
    pmap = get_persona_map() if {'campana_id', 'operador_id'} <= set(df.columns) else {}
    if key == 'mans' and not pmap:
        return None                     # sin BD Manual_Crm_Sistema no elige asesores
    firma = (global_data.get('base_version', 0), id(df), id(pmap) if pmap else None)
    cache = global_data.get('sms_claves')
    if not cache or cache[0] != firma:
        cache = (firma, _por_combinacion(df, ['cartera', 'idcartera'], _grupo_de), _sms_propia(df, pmap))
        global_data['sms_claves'] = cache
    # Documentos como codigos enteros (ya calculados en arr): no se guardan millones de textos
    codes = arr['doc_codes']
    con_doc = (codes >= 0) & (codes != arr['doc_empty'])
    if key == 'mans':
        return _mascara_mans_off(codes, arr['doc_ncat'], con_doc, cache[2], off, mask)
    return _mascara_sms_off(cache[1], codes, cache[2], off, con_doc, mask)


def _mascara_mans_off(codes, ncat, con_doc, persona, off, mask=None):
    """Manual_Crm_Sistema: True en todas las filas de los clientes cuyo asesor esta desmarcado. Como el
    export deduplica por documento quedandose con la PRIMERA fila, manda el asesor de esa fila."""
    n = len(codes)
    dentro = con_doc if mask is None else (mask & con_doc)
    idx = np.flatnonzero(dentro)
    if not len(idx):
        return np.zeros(n, dtype=bool)
    _u, prim = np.unique(codes[idx], return_index=True)
    filas = idx[prim]                                      # primera fila de cada cliente
    es_off = pd.Series(persona[filas], dtype=object).isin(off).to_numpy()
    if not es_off.any():
        return np.zeros(n, dtype=bool)
    sale = np.zeros(ncat + 1, dtype=bool)
    sale[codes[filas[es_off]]] = True
    return dentro & sale[codes]


def _nro_de_asesora(grupo, pid, ops, nombre):
    """Numero de una asesora ACTIVA en una cartera (CONFIG_TELEFONOS[grupo]), en este orden: el de su
    idPersona en 'personas'; el de alguno de sus operador_id en 'operadores'; el de su primer nombre en
    'nombres'. '' = no tiene numero: su SMS va con el de Asesora_Principal (DEFAULT_GENERAL)."""
    cfg = CONFIG_TELEFONOS.get(grupo) or {}
    por_persona = {_nid(k): v for k, v in (cfg.get('personas') or {}).items()}
    nro = por_persona.get(_nid(pid))
    if nro:
        return str(nro)
    por_op = cfg.get('operadores') or {}
    for o in sorted(ops):
        nro = por_op.get(o)
        if nro:
            return str(nro)
    pn = _primer_nombre(nombre)
    if pn:
        for clave, nro in (cfg.get('nombres') or {}).items():
            if nro and _primer_nombre(clave) == pn:
                return str(nro)
    return ''


def _id_orden(x):
    return int(x) if str(x).isdigit() else 0


def plan_sms(df, ch=None):
    """
    Asesoras para SMS corto/largo (checklist de la pestaña).

      ch['smsOff']  : asesoras desmarcadas (ej. no vino). Sus clientes NO reciben SMS:
                      se quitan del export. Con la BD Crm_Sistema son Persona_id; sin BD, numeros.
      ch['nroModo'] : 'asesoras' (por defecto) = cada cliente lleva el numero de su
                      asesora; los de la bolsa (sin asesora propia) se reparten por DNI
                      entre las asesoras MARCADAS de su cartera, de forma EQUITATIVA:
                      cada cliente de la bolsa va a la marcada que lleva menos clientes
                      (contando sus propios), hasta emparejarlas. Vale para todas las
                      carteras. Empates y orden de la bolsa: al azar del dia (con los
                      mismos filtros el mismo dia da el mismo reparto). Si en la
                      cartera no queda ninguna marcada: su 'default' o Asesora_Principal.
                      'asesora_principal' = todos los mensajes con el numero de Asesora_Principal.

    Con la BD Crm_Sistema (Analista 2026-11-19), igual que Manual_Crm_Sistema: las asesoras son SOLO las activas
    en campana_gestor para las campañas de cada cartera, y la asesora propia de un cliente es la de
    su (campana_id, operador_id). El numero de cada una sale de CONFIG_TELEFONOS (_nro_de_asesora);
    una asesora activa sin numero va con el de Asesora_Principal. Sin BD: las asesoras de CONFIG_TELEFONOS,
    como antes (_plan_sms_config).

    Devuelve (df_sin_desmarcadas, asign {DNI: nro} para la bolsa, nro_fijo|None, info). Con la BD el
    numero de cada fila va en la columna '_sms_nro' (con '_sms_nom' y '_sms_propio') y asign queda vacio.
    """
    ch = ch or {}
    off = {str(x) for x in (ch.get('smsOff') or [])}
    modo = 'asesora_principal' if ch.get('nroModo') == 'asesora_principal' else 'asesoras'
    if df is None or df.empty:
        return df, {}, (DEFAULT_GENERAL if modo == 'asesora_principal' else None), \
               {'modo': modo, 'asesoras': [], 'bolsa': 0, 'quitados': 0, 'clientes': 0,
                'nro_asesora_principal': DEFAULT_GENERAL, 'db': bool(CRM_SISTEMA_AVAILABLE and get_persona_map()),
                'sin_activas': []}
    pmap = get_persona_map() if {'campana_id', 'operador_id'} <= set(df.columns) else {}
    if pmap:
        return _plan_sms_bd(df, off, modo, pmap)
    return _plan_sms_config(df, off, modo)


def _plan_sms_bd(df, off, modo, pmap):
    """plan_sms() con la BD Crm_Sistema: asesoras activas de campana_gestor (Analista 2026-11-19)."""
    n = len(df)
    # Cartera, documento y asesora propia activa (Persona_id de campana_gestor, '' = bolsa) de cada fila
    grupos, docs, ase = _sms_claves(df, pmap)
    cam = _por_combinacion(df, ['campana_id'], lambda r: _nid(r.get('campana_id')))

    # Candidatas: activas en campana_gestor para las campañas de cada cartera (como Manual_Crm_Sistema)
    cams_g = {}
    t = pd.DataFrame({'g': grupos, 'c': cam})
    for g, c in t[t['c'] != ''].drop_duplicates().itertuples(index=False):
        cams_g.setdefault(g, set()).add(c)
    ops_de = {}                                            # (grupo, Persona_id) -> {operador_id}
    for (c, o), pid in pmap.items():
        for g, cs in cams_g.items():
            if c in cs:
                ops_de.setdefault((g, str(pid)), set()).add(int(o))
    nombres = get_persona_nombres()
    nro_gp = {gp: _nro_de_asesora(gp[0], gp[1], ops, nombres.get(gp[1], '')) for gp, ops in ops_de.items()}

    propio = ase != ''
    con_doc = docs != ''
    gd = (pd.Series(grupos, dtype=object) + '\x1f' + pd.Series(docs, dtype=object)).to_numpy(dtype=object)
    # Los clientes de una asesora desmarcada no reciben SMS (tampoco por otra fila suya de la bolsa)
    fuera = _mascara_sms_off(grupos, docs, ase, off)
    keep = ~fuera
    quitados = len({d for d in docs[fuera & propio] if d})

    t_own = pd.DataFrame({'d': docs, 'p': ase})[propio & con_doc].drop_duplicates()
    asignados = t_own.groupby('p').size().to_dict()        # clientes propios de cada asesora
    # Un cliente de la bolsa que en otra fila (misma cartera) ya tiene asesora marcada, se queda con ella
    own_k = pd.DataFrame({'gd': gd, 'p': ase})[propio & keep & con_doc].drop_duplicates('gd')
    asign_gd = dict(zip(own_k['gd'], own_k['p']))
    bol = pd.DataFrame({'g': grupos, 'd': docs, 'gd': gd})[~propio & keep & con_doc]
    bol = bol[~bol['gd'].isin(set(asign_gd))].drop_duplicates('gd')
    n_bolsa = int(len(bol))

    if modo == 'asesoras' and n_bolsa:
        fecha = str(hoy_local())
        carga = {p: int(v) for p, v in asignados.items() if p not in off}
        for g, sub in bol.groupby('g', sort=True):
            cand = sorted({p for (gg, p) in ops_de if gg == g} - off, key=_id_orden)
            if not cand:
                continue                                   # -> 'default' de la cartera o Asesora_Principal
            ds = sorted(sub['d'])
            semilla = hashlib.md5(f"{g}|{fecha}|{'|'.join(ds)}".encode('utf-8')).hexdigest()
            rnd = random.Random(semilla)
            rnd.shuffle(ds)
            desempate = {p: rnd.random() for p in cand}    # a igual carga, al azar del dia
            heap = [(carga.get(p, 0), desempate[p], p) for p in cand]
            heapq.heapify(heap)
            for d in ds:                                   # siempre a la que lleva menos clientes
                c, r, p = heapq.heappop(heap)
                asign_gd[f"{g}\x1f{d}"] = p
                heapq.heappush(heap, (c + 1, r, p))
            for c, r, p in heap:
                carga[p] = c

    # Numero y nombre de cada fila (se calculan una vez por cartera y asesora)
    pa = np.where(propio, ase, pd.Series(gd, dtype=object).map(asign_gd).fillna('').to_numpy(dtype=object))
    gp = pd.Series(grupos, dtype=object) + '\x1f' + pd.Series(pa, dtype=object).astype(str)
    tabla_nro, tabla_nom = {}, {}
    for k in pd.unique(gp):
        g, p = k.split('\x1f', 1)
        if modo == 'asesora_principal':
            nro, nom = DEFAULT_GENERAL, NOMBRE_OPERADOR.get(DEFAULT_GENERAL, 'Asesora_Principal')
        elif p:
            nro = nro_gp.get((g, p), '')
            nom = nombres.get(p) or f'ID {p}'
            if not nro:                                    # activa sin numero -> el de Asesora_Principal
                nro = DEFAULT_GENERAL
                if _primer_nombre(nom) != 'ASESORA_PRINCIPAL':
                    nom = f'{nom} (n.º de Asesora_Principal)'
        else:                                              # bolsa sin asesora marcada en su cartera
            dflt = str((CONFIG_TELEFONOS.get(g) or {}).get('default') or '')
            nro = dflt or DEFAULT_GENERAL
            nom = NOMBRE_OPERADOR.get(nro, '')
        tabla_nro[k], tabla_nom[k] = nro, nom
    nro_row = gp.map(tabla_nro).to_numpy(dtype=object)
    nom_row = gp.map(tabla_nom).to_numpy(dtype=object)

    lista = []
    for p in sorted({p for (_g, p) in ops_de}, key=_id_orden):
        nros = [nro_gp[(g, pp)] for (g, pp) in ops_de if pp == p]
        reales = sorted({x for x in nros if x})
        txt = ' / '.join(reales)
        if any(not x for x in nros):
            txt = (txt + ' / ' if txt else '') + 'sin número → Asesora_Principal'
        ops_p = sorted({o for (g, pp), os_ in ops_de.items() if pp == p for o in os_})
        lista.append({'id': p, 'nombre': nombres.get(p) or f'ID {p}', 'ops': ops_p,
                      'nro': reales[0] if reales else DEFAULT_GENERAL, 'nro_txt': txt,
                      'asignados': int(asignados.get(p, 0)), 'on': p not in off})
    lista.sort(key=lambda x: (x['nombre'].lower(), _id_orden(x['id'])))
    # Carteras con clientes pero sin ninguna asesora activa: van con su 'default' o con Asesora_Principal
    con_cand = {g for (g, _p) in ops_de}
    sin = ~pd.Series(grupos, dtype=object).isin(con_cand).to_numpy() & keep
    sin_activas = sorted({c for c in _dim_txt(df['cartera'])[sin].unique() if c}) \
        if 'cartera' in df.columns and sin.any() else []
    info = {
        'modo': modo,
        'db': True,
        'asesoras': lista,
        'bolsa': n_bolsa,
        'quitados': quitados,
        'clientes': len({d for d in docs[keep] if d}),
        'nro_asesora_principal': DEFAULT_GENERAL,
        'sin_activas': sin_activas,
    }
    out = df.loc[keep].copy(deep=False)
    out['_sms_nro'] = nro_row[keep]
    out['_sms_nom'] = nom_row[keep]
    out['_sms_propio'] = propio[keep]
    return out, {}, (DEFAULT_GENERAL if modo == 'asesora_principal' else None), info


def _plan_sms_config(df, off, modo):
    """plan_sms() SIN la BD Crm_Sistema: asesoras y numeros de CONFIG_TELEFONOS (como antes del 19-nov)."""
    cols = [c for c in ('cartera', 'idcartera', 'operador_id', 'doc_cartera') if c in df.columns]
    recs = df[cols].to_dict('records')
    grupos = [_grupo_de(r) for r in recs]
    propios = [_nro_propio(r) for r in recs]
    docs = [_doc_key(r) for r in recs]

    candidatas = {}           # nro -> nombre, de las carteras presentes
    for g in set(grupos):
        for nro in (CONFIG_TELEFONOS.get(g) or {}).get('operadores', {}).values():
            candidatas[str(nro)] = NOMBRE_OPERADOR.get(str(nro), '')
    # Misma regla que con la BD: tampoco salen las filas de la bolsa de un cliente de una desmarcada
    keep = ~_mascara_sms_off(np.array(grupos, dtype=object), np.array(docs, dtype=object),
                             np.array([p or '' for p in propios], dtype=object), off)
    asignados, bolsa = {}, {}
    for p, g, d, k in zip(propios, grupos, docs, keep):
        if not d:
            continue
        if p is None:
            if k:
                bolsa.setdefault(g, set()).add(d)
        else:
            asignados.setdefault(p, set()).add(d)
            candidatas.setdefault(p, NOMBRE_OPERADOR.get(p, ''))
    quitados = set().union(*[asignados.get(n, set()) for n in off]) if off else set()

    asign = {}
    if modo == 'asesoras':
        fecha = str(hoy_local())
        # Carga de cada asesora = clientes propios que se le envian. La bolsa se usa
        # para emparejar: antes se repartia 1 y 1 sin mirar los propios, y una
        # asesora con 6 propios recibia lo mismo que una con 0.
        carga = {n: len(ds) for n, ds in asignados.items() if n not in off}
        for g in sorted(bolsa):
            cfg = CONFIG_TELEFONOS.get(g) or {}
            nums = sorted({str(n) for n in cfg.get('operadores', {}).values()} - off)
            ds = sorted(bolsa[g])
            if nums:
                semilla = hashlib.md5(f"{g}|{fecha}|{'|'.join(ds)}".encode('utf-8')).hexdigest()
                rnd = random.Random(semilla)
                rnd.shuffle(ds)
                desempate = {n: rnd.random() for n in nums}     # a igual carga, al azar del dia
                for d in ds:
                    if d in asign:                              # mismo DNI en otro grupo
                        continue
                    n = min(nums, key=lambda x: (carga.get(x, 0), desempate[x]))
                    asign[d] = n
                    carga[n] = carga.get(n, 0) + 1
            else:
                dflt = str(cfg.get('default') or '')
                nro = dflt if dflt and dflt not in off else DEFAULT_GENERAL
                for d in ds:
                    asign[d] = nro

    lista = [{'id': n, 'nro': n, 'nro_txt': n, 'nombre': nom or n,
              'asignados': len(asignados.get(n, ())), 'on': n not in off}
             for n, nom in candidatas.items()]
    lista.sort(key=lambda x: (x['nombre'].lower(), x['nro']))
    info = {
        'modo': modo,
        'asesoras': lista,
        'bolsa': sum(len(v) for v in bolsa.values()),
        'quitados': len(quitados),
        'clientes': len({d for d, k in zip(docs, keep) if d and k}),
        'nro_asesora_principal': DEFAULT_GENERAL,
        'db': False,
        'sin_activas': [],
    }
    return df.loc[keep], asign, (DEFAULT_GENERAL if modo == 'asesora_principal' else None), info


def _armar_mensaje(row, tenor_id, asignacion=None, nro_fijo=None, plantilla_custom=None):
    """Devuelve (mensaje, nro_operador). Mensaje '' = la fila no sale.
    plantilla_custom: texto del tenor propio (tenor_id == 'custom'), ya validado.
    asignacion: {DNI: nro} de plan_sms() para los DNI de la bolsa.
    nro_fijo: si viene (Asesora_Principal para todos), reemplaza al numero de la asesora."""
    cartera_str = str(row.get('cartera', '')).upper()
    cosecha_str = str(row.get('cosecha', '')).upper()
    banco = ''
    if 'CARTERA_H' in cartera_str: banco = 'Cartera_H'
    elif 'CARTERA_R' in cartera_str or 'CARTERA_C' in cartera_str: banco = 'Cartera_R'
    elif 'CARTERA_B' in cartera_str: banco = 'CARTERA_B'
    elif 'CARTERA_E' in cosecha_str: banco = 'CARTERA_E'
    elif any(x in cosecha_str for x in ['CARTERA_F', 'COD_FY', 'COD_FP']): banco = 'Cartera_F'
    elif any(x in cosecha_str for x in ['COD_DQ', 'CARTERA_D']): banco = 'Cartera_D'
    else: banco = str(row.get('cosecha', ''))

    nombreCompleto = str(row.get('nombredeudor', '')).strip()
    nombre_pila = str(row.get('nombre_pila', '')).strip()
    if nombre_pila and nombre_pila.lower() != 'nan':
        nombre = nombre_pila
    else:
        nombre = nombreCompleto.split(' ')[0] if nombreCompleto else 'Cliente'

    desc_campania = str(row.get('desc_campania', '')).strip()
    descuento = None
    if desc_campania and desc_campania.lower() != 'nan':
        match = re.search(r'(\d+)\s*%', desc_campania)
        if match:
            descuento = match.group(1)


    op_id = _op_id(row)

    is_activa = _es_activa(row)
    if is_activa:
        banco = 'CARTERA_B'

    # 1. Determinar a qué cartera/grupo pertenece el registro
    grupo = _grupo_de(row)

    # 2. Numero del mensaje. Con la BD Crm_Sistema lo deja plan_sms() en '_sms_nro' (asesora activa de
    #    campana_gestor; sin numero, el de Asesora_Principal). Sin BD: por grupo y operador_id, como antes.
    sms_nro = str(row.get('_sms_nro') or '').strip()
    if sms_nro and sms_nro.lower() not in ('nan', 'none'):
        nro_operador = sms_nro
    elif grupo in CONFIG_TELEFONOS:
        cfg = CONFIG_TELEFONOS[grupo]
        # Si el op_id está en 'operadores', usa ese número. Si no (bolsa): el reparto
        # de plan_sms() entre las asesoras marcadas, y si no el 'default' de la cartera.
        nro_operador = (cfg.get('operadores') or {}).get(op_id)   # puede tener solo 'personas'
        if nro_operador is None:
            nro_operador = (asignacion or {}).get(_doc_key(row)) or cfg['default'] or DEFAULT_GENERAL
    else:
        nro_operador = DEFAULT_GENERAL
    if nro_fijo:
        nro_operador = nro_fijo

    if str(tenor_id) == 'custom':
        plantilla = plantilla_custom or ''
    elif is_activa:
        plantilla = TENORES_CARTERA_B_ACTIVA.get(str(tenor_id), TENORES_CARTERA_B.get(str(tenor_id)))
    else:
        plantilla = TENORES_CARTERA_B.get(str(tenor_id)) if banco == 'CARTERA_B' else TENORES_OTROS.get(str(tenor_id))

    if not plantilla: return '', nro_operador
    
    if '{descuento}' in plantilla and descuento is None:
        return '', nro_operador
        
    descuento_str = descuento if descuento else ''
    msg = plantilla.replace('{banco}', banco).replace('{nombre_deudor}', nombre).replace('{descuento}', descuento_str).replace('{nro_operador}', nro_operador)
    
    # Nuevas variables para ACTIVA 44.
    # Si la plantilla pide una y el dato viene vacio, el mensaje NO sale: es
    # preferible descartar la fila a mandarle al cliente "el  vencio el pago de
    # su MIVIVIENDA" o "presenta  dias de atraso".
    if '{producto}' in msg:
        v = str(row.get('producto', '')).strip()
        if not v:
            return '', nro_operador
        msg = msg.replace('{producto}', v)
    if '{moneda}' in msg:
        m = str(row.get('moneda', '')).strip().upper()
        simbolo = 'S/' if m == 'S' else ('$' if m == 'D' else '')
        if not simbolo:
            return '', nro_operador
        msg = msg.replace('{moneda}', simbolo)
    if '{deuda_vencida}' in msg:
        # ⚠️ Los nombres van EN MINUSCULA: normalize_columns() renombra cada
        #    columna al nombre canonico de COL_MAPPING antes de llegar aqui.
        #    'DeudaVencida' del CSV se convierte en 'deuda_vencida', y
        #    'TotalDeuda' en 'totaldeuda'. Buscarlas con el nombre original
        #    devuelve siempre None y ningun mensaje de ACTIVA llega a salir.
        val = row.get('deuda_vencida')
        if val is None or pd.isna(val) or str(val).strip() == '':
            val = row.get('totaldeuda', '')
        monto = _fmt_monto(val)
        if not monto:
            return '', nro_operador
        msg = msg.replace('{deuda_vencida}', monto)
    # Montos: si el cliente no tiene el dato (vacio o 0) su mensaje no sale.
    for campo, col in (('{monto_campania}', 'monto_campania'), ('{total_deuda}', 'totaldeuda')):
        if campo in msg:
            monto = _fmt_monto(row.get(col, ''))
            if not monto:
                return '', nro_operador
            msg = msg.replace(campo, monto)
    if '{total_capital}' in msg:
        monto = _fmt_monto(row.get('total_capital', ''))
        if not monto:
            return '', nro_operador
        msg = msg.replace('{total_capital}', monto)
    if '{dias_mora}' in msg:
        v = str(row.get('dias_mora', '')).strip()
        if not v or v in ('nan', 'None'):
            return '', nro_operador
        msg = msg.replace('{dias_mora}', v)
    if '{fecha_vencimiento}' in msg:
        # ⚠️ En la cartera 44 este campo viene 100% vacio desde Crm_Sistema
        #    (verificado el 2026-08-10, y tambien se ve vacio en la pantalla del
        #    deudor). Mientras siga asi, el Tenor 8 no va a emitir ninguna fila.
        v = str(row.get('fecha_vencimiento', '')).strip()
        if not v or v in ('nan', 'None', 'NaT'):
            return '', nro_operador
        msg = msg.replace('{fecha_vencimiento}', v)

    # ── RED DE SEGURIDAD FINAL ────────────────────────────────────────────
    # Por si alguien agrega una plantilla con una variable que nadie resolvio.
    # Mismo criterio que ya existia arriba con {descuento}: antes de mandar un
    # mensaje incompleto a un cliente, no se manda.
    if re.search(r'\{[a-zA-Z_]+\}', msg):
        return '', nro_operador

    return msg, nro_operador

def generate_message(row, tenor_id):
    return _armar_mensaje(row, tenor_id)[0]


def _resumen_operadores(nros, docs, propios, nombres=None):
    """Resumen del SMS por numero de operador, para el Resumen de estrategia.

    nros / docs / propios: una entrada por MENSAJE que sale (fila del export).
      propios[i] = True si el cliente tiene asesora propia (CONFIG_TELEFONOS),
                   False si es de la bolsa (sin asesora: se le asigno una).
    Devuelve (lista, total_clientes). Por operador: mensajes (filas), clientes
    (DNI unicos), asignados (DNI con asesora propia), bolsa (DNI de la bolsa) y
    porcentaje de clientes sobre el total. Antes solo contaba mensajes ('n') y el
    resumen salia con 0 clientes.
    nombres (opcional, Analista 2026-11-19): nombre de la asesora de cada mensaje (plan_sms con la BD).
      Varias asesoras sin numero llevan el de Asesora_Principal: asi salen por separado y no todas como «Asesora_Principal».
    """
    noms = list(nombres) if nombres is not None else [''] * len(list(nros))
    t = pd.DataFrame({'nro': pd.Series(list(nros), dtype=object).astype(str).str.strip(),
                      'doc': pd.Series(list(docs), dtype=object).astype(str).str.strip(),
                      'propio': pd.Series(list(propios), dtype=bool),
                      'nom': pd.Series(noms, dtype=object).fillna('').astype(str).str.strip()})
    t['nom'] = t['nom'].where(t['nom'] != '', t['nro'].map(NOMBRE_OPERADOR).fillna(''))
    t = t[t['nro'] != '']
    if t.empty:
        return [], 0
    con_doc = t[t['doc'] != '']
    total = int(con_doc['doc'].nunique())
    # Un DNI de la bolsa que ademas aparezca como propio cuenta como asignado.
    cli = con_doc.groupby(['nro', 'nom', 'doc'])['propio'].any().reset_index()
    lista = []
    for (nro, nom), g in t.groupby(['nro', 'nom']):
        c = cli[(cli['nro'] == nro) & (cli['nom'] == nom)]
        n_cli = int(len(c))
        pct = round(100.0 * n_cli / total, 1) if total else 0
        lista.append({
            'nro': nro,
            'nombre': nom,
            'n': int(len(g)),                 # compatibilidad: mensajes
            'mensajes': int(len(g)),
            'clientes': n_cli,
            'asignados': int(c['propio'].sum()),
            'bolsa': int((~c['propio']).sum()),
            'porcentaje': int(pct) if float(pct).is_integer() else pct,
        })
    lista.sort(key=lambda x: (-x['clientes'], -x['mensajes'], x['nombre']))
    return lista, total


def get_id_cartera_fallback(row):
    id_cart = row.get('idCartera')
    if pd.notna(id_cart) and str(id_cart).strip() != '': return id_cart
    cart = str(row.get('cartera', '')).upper()
    if 'CARTERA_B' in cart:
        if 'ACTIVA' in cart: return 44
        return 50
    if 'CARTERA_E' in cart: return 52
    if 'CARTERA_F' in cart: return 48
    if 'CARTERA_D' in cart or 'COD_DQ' in cart: return 41
    return ''

# ================================================================== #
#  BLOQUE OPTIMIZADO: preparacion vectorizada + filtros por mascara
# ================================================================== #

UPPER_COLS = ['cartera', 'cosecha', 'tipo_iniciogestion', 'plan_regulador', 'rangocapital',
              'idsegmento', 'tipoctobusqueda', 'operador_id', 'mejorestadocontacto',
              'cuadrante_cobranza', 'plazo', 'origen', 'producto', 'inbound', 'solicitud_credito', 'anio_enriquecimiento', 'prioridad', 'dias_mora', 'dias_sin_gestion']

CAT_COLS = ['cartera', 'cosecha', 'tipo_iniciogestion', 'plan_regulador', 'mejorcodigo',
            'rangocapital', 'anio_castigo', 'idsegmento', 'tipoctobusqueda', 'operador_id',
            'mejorestadocontacto', 'cuadrante_cobranza', 'plazo', 'origen', 'fechacompra',
            'sueldo', 'rank', 'producto', 'inbound', 'solicitud_credito', 'anio_enriquecimiento', 'prioridad', 'dias_mora', 'dias_sin_gestion',
            'rango_mora', 'rango_monto_camp',
            'ivr_estado', 'nuevo', 'cant_telefonos', 'ultimocodigo']

# Dias sin gestion: tramos, etiquetas y orden de las pildoras. UNA sola fuente de verdad:
# si se editan los tramos aqui, las pildoras del front se reordenan solas y no se desincronizan.
# Pildora para los registros SIN dato en un filtro. Mismo criterio que 'Sueldo', que ya
# muestra el vacio como '0.- [Sin dato / 0]'. Sin esto el vacio se botaba en unique_values()
# y NINGUN filtro tenia forma de seleccionarlo: en Cartera_C 25-08 eso dejaba N
# filas de 'Año de Castigo' (94.6%) imposibles de pedir.
VACIO_LABEL = 'Sin dato'

# Dia exacto en los primeros 4 dias, que es donde Analista decide si vuelve a tocar al cliente
# ("hoy no, pero los de ayer si"). De ahi en adelante el dia exacto ya no cambia la decision,
# asi que van por tramos: eso mantiene los 8 botones SIEMPRE en el mismo sitio, en vez de
# moverse cada dia segun donde caigan los domingos.
# -np.inf en vez de -1 en el primer tramo: una gestion con fecha FUTURA (pasa cuando
# el CSV se genera con hora del servidor adelantada) daba diff negativo, pd.cut la
# mandaba a NaN y terminaba de pildora 'Sin dato', separada de 'Sin Gestión' y sin
# forma obvia de pedirla. Ahora cae en '0', que es lo que significa: ya gestionado.
# Rango de dias de mora (columna dias_mora de telefono_manejo) para TODAS las carteras (2026-11-23).
# Antes solo CARTERA_B Activa tenia el filtro 'Dias de Mora' (dia exacto, 1 al 14); este va por tramos.
# 0 o negativo = al dia. OJO: telefonos1.py trae IFNULL(dias_mora, 0), asi que un NULL de la BD tambien cae en '0'.
MORA_BINS   = [-np.inf, 0, 15, 29, 59, 89, 119, 179, 360, np.inf]
MORA_LABELS = ['0', '1 a 15', '16 a 29', '30 a 59', '60 a 89', '90 a 119', '120 a 179', '180 a 360', '361 a más']


def rango_mora_series(dias_mora):
    """Tramo de mora (texto) de cada fila; '' si dias_mora no es numerico."""
    num = pd.to_numeric(_txt(dias_mora).str.replace(',', '.', regex=False), errors='coerce')
    tramos = pd.cut(num, bins=MORA_BINS, labels=MORA_LABELS, right=True).astype(object)
    return pd.Series(tramos, index=dias_mora.index).fillna('').astype(object)


# Rango de monto_campania (obligacion.monto_campania) para TODAS las carteras (2026-11-23):
# de 500 en 500 hasta 2,000 (ahi esta la mayoria: 73% de Cartera_A), luego de 2,000 en 2,000
# hasta 20,000 y al final '20,001 a más'. Sin dato, 0 o no numerico -> '' (pildora 'Sin dato').
# El monto va tal cual viene (no se convierte de dolares a soles). CARTERA_B Activa no lo trae en la BD.
MONTO_CAMP_BINS = [0, 500, 1000, 1500, 2000] + list(range(4000, 20001, 2000)) + [np.inf]
MONTO_CAMP_LABELS = [f"{a + 1:,} a {b:,}" for a, b in zip(MONTO_CAMP_BINS[:-2], MONTO_CAMP_BINS[1:-1])] \
                    + [f"{MONTO_CAMP_BINS[-2] + 1:,} a más"]


def rango_monto_camp_series(monto):
    """Tramo de monto de campana (texto) de cada fila; '' si no hay monto valido (> 0)."""
    num = pd.to_numeric(_txt(monto).str.replace(',', '', regex=False).str.strip(), errors='coerce')
    num = num.where(num > 0)
    tramos = pd.cut(num, bins=MONTO_CAMP_BINS, labels=MONTO_CAMP_LABELS, right=True).astype(object)
    return pd.Series(tramos, index=monto.index).fillna('').astype(object)


DSG_BINS   = [-np.inf, 0, 1, 2, 3, 7, 14, np.inf]
DSG_LABELS = ['0', '1', '2', '3', '4-7', '8-14', '15+']
DSG_SIN    = 'Sin Gestión'
DSG_ORDEN  = DSG_LABELS + [DSG_SIN]

# Resultado IVR por numero (columna Estado_HT del 03 v2), en el orden de las pildoras.
# Medido en Cartera_C (ago-set 2026): de los numeros que el IVR dio por invalidos, al
# remarcarlos el IVR volvio a fallar 96% de las veces. Para SMS e IVR conviene pedir
# solo IVR CONTESTO + SIN RESULTADO IVR.
IVR_CONTESTO = 'IVR CONTESTO'
IVR_SIN      = 'SIN RESULTADO IVR'
IVR_INV_CONT = 'IVR INVALIDO (TUVO CONTACTO)'
IVR_INVALIDO = 'IVR INVALIDO'
IVR_ORDEN    = [IVR_CONTESTO, IVR_SIN, IVR_INV_CONT, IVR_INVALIDO]


def _ivr_estado(serie):
    """Estado_HT -> una de las 4 pildoras. Se clasifica cada texto distinto UNA vez
    (son unos cientos por las fechas) y se reparte con los codigos de factorize.
    Base sin Estado_HT (bases viejas): todo vacio -> el filtro dice 'Sin datos en base'."""
    codes, uniques = pd.factorize(_txt(serie))
    if not len(uniques) or (len(uniques) == 1 and uniques[0] == ''):
        return np.full(len(serie), '', dtype=object)

    def cat(v):
        v = str(v).lower()
        if v.startswith('ivr contesto'):
            return IVR_CONTESTO
        if v.startswith('ivr invalido'):
            return IVR_INV_CONT if 'tuvo contacto' in v else IVR_INVALIDO
        return IVR_SIN
    etiquetas = np.array([cat(v) for v in uniques], dtype=object)
    return etiquetas[codes]


SUELDO_BINS = [-np.inf, 0, 1000, 2000, 3000, 5000, 8000, np.inf]
SUELDO_LABELS = ['0.- [Sin dato / 0]', '1.- [1 - 1000]', '2.- [1001 - 2000]',
                 '3.- [2001 - 3000]', '4.- [3001 - 5000]', '5.- [5001 - 8000]', '6.- [+8000]']


def _txt(s):
    """Serie de texto limpia, sin apply por fila."""
    return s.fillna('').astype(str).str.strip()


def norm_doc(s):
    """Documento para CRUZAR la base con Alarmas/Pagos: sin '.0' final y sin ceros a la
    izquierda, asi '0000000001' y '12345678' hacen match. Solo se usa para el cruce: el
    Documento que se exporta sigue tal cual viene en la base."""
    s = s if isinstance(s, pd.Series) else pd.Series(s, dtype=object)
    return _txt(s).str.replace(r'\.0$', '', regex=True).str.replace(r'^0+(?=\d)', '', regex=True)


# Formatos reales de las fuentes, en orden de probabilidad. TODOS dia-primero:
# los CSV del motor traen FechaUltimaGestion como '7/09/2026' (d/m/Y, sin cero a la
# izquierda). Ver el bug que arreglo esto mas abajo.
_FECHA_FORMATOS = ('%d/%m/%Y', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M',
                   '%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%d-%m-%Y')


def _to_datetime_fast(s):
    """UNA sola conversion vectorizada (antes: pd.to_datetime por cada fila).

    OJO — esto NO puede volver a ser un pd.to_datetime(s) pelado. Ese parseo es
    MES-primero: con la base real ('7/09/2026', '25/09/2026') convertia el 7 de
    setiembre en 7 de julio y mandaba a NaT todo dia > 12. Resultado medido en
    CARTERA_B 10-09: 'Dias Sin Gestion' mostraba solo las pildoras 1 / 15+ / Sin Gestion
    (N filas en '15+' que en realidad eran de esta semana) en vez de
    1 / 2 / 3 / 4-7 / 8-14. El try/except de antes nunca llegaba al fallback
    dayfirst porque errors='coerce' no lanza excepcion: se traga el error y
    devuelve NaT. Por eso ahora se prueba formato por formato y se mide cuanto
    parseo cada uno.
    """
    s = s.replace('', None)
    esperados = int(s.notna().sum())
    if esperados == 0:
        return pd.to_datetime(s, errors='coerce', format=_FECHA_FORMATOS[0])

    mejor, mejor_ok = None, -1
    for fmt in _FECHA_FORMATOS:
        try:
            out = pd.to_datetime(s, errors='coerce', format=fmt)
        except Exception:
            continue
        ok = int(out.notna().sum())
        if ok >= esperados * 0.98:      # formato unico y limpio: cortamos aqui
            return out
        if ok > mejor_ok:
            mejor, mejor_ok = out, ok

    # Mezcla real de formatos en la misma columna: parseo flexible, SIEMPRE dayfirst.
    try:
        flex = pd.to_datetime(s, errors='coerce', format='mixed', dayfirst=True)
    except Exception:
        try:
            flex = pd.to_datetime(s, errors='coerce', dayfirst=True)
        except Exception:
            flex = None
    if flex is not None and int(flex.notna().sum()) >= mejor_ok:
        return flex
    return mejor


def hoy_local():
    """Fecha de HOY en la zona horaria de la maquina.

    np.datetime64('today') NO sirve aca: numpy la calcula en UTC. En Lima (UTC-5)
    a partir de las 19:00 devolvia el dia SIGUIENTE, asi que toda la base se corria
    un dia y una gestion de hoy aparecia como '1 dia sin gestion'.
    """
    return np.datetime64(date.today(), 'D')


def recompute_dias_sin_gestion(df):
    """(Re)calcula la columna de tramos contra el dia de HOY.

    Se saco de prepare_base_df porque ahi solo corria al cargar la base: si el
    dashboard quedaba abierto de un dia para otro, la etiqueta seguia diciendo
    'Desde HOY' pero los tramos eran los de ayer. Ahora /filter la refresca sola
    cuando cambia el dia (ver refrescar_dsg_si_cambio_el_dia)."""
    today_dt = hoy_local()
    dates_d = df['fecha_dia'].to_numpy().astype('datetime64[D]')
    is_nat = np.isnat(dates_d)
    diff = np.where(is_nat, np.nan,
                    (today_dt - dates_d).astype('timedelta64[D]').astype(float))

    tramos = pd.cut(diff, bins=DSG_BINS, labels=DSG_LABELS, right=True).astype(object)
    tramos = pd.Series(tramos, index=df.index)
    tramos[is_nat] = DSG_SIN
    df['dias_sin_gestion'] = tramos.astype('category')
    global_data['dsg_dia'] = str(today_dt)
    return df


def _cuadrante_desde_prioridad(df):
    """TAREA-078 ronda 2 (Analista 2026-11-06: «no se notan las prioridades, no lo esta tomando adecuadamente, todo sale vacio»).
    La base del equipo no trae el Cuadrante_Cobranza del motor (solo viene en el archivo de la noche de Analista); trae la
    'prioridad' de Crm_Sistema, que la noche escribe con ese mismo cuadrante (P1-P4, 04_escribir_prioridades.py). Si el
    cuadrante viene vacio, se arma desde ella con los textos del motor (cartera_config.CUADRANTES): asi se llenan las
    tarjetas P1-P4 y el filtro «Cuadrante Predictivo». PAGO_EN_EL_MES y vacio quedan sin cuadrante."""
    pr = _txt(df['prioridad']).str.upper()
    usar = bool((_txt(df['cuadrante_cobranza']) == '').all() and pr.isin(list(CUADRANTES)).any())
    if usar:
        df['cuadrante_cobranza'] = pr.map(CUADRANTES).fillna('')
    df.attrs['cuadrante_desde_prioridad'] = usar


def _cuadrante_desde_prioridad_activo():
    """True si la base activa armo el cuadrante desde la prioridad: entonces el filtro «Prioridad» repetiria lo mismo."""
    return bool(getattr(global_data.get('df_base'), 'attrs', {}).get('cuadrante_desde_prioridad', False))


def prepare_base_df(df):
    """Limpieza 100% vectorizada de la base. Reemplaza las ~N llamadas .apply()."""
    df = normalize_columns(df)
    _cuadrante_desde_prioridad(df)   # TAREA-078 ronda 2

    # Documento / telefono: strip + quitar '.0' final
    for c in ('doc_cartera', 'numero'):
        df[c] = _txt(df[c]).str.replace(r'\.0$', '', regex=True)

    _av(pct=1/8)   # TAREA-073: paso 1 de 8 de preparar (avance por pasos, no por tiempo)
    # Cantidad de telefonos DISTINTOS por cliente (doc_cartera). Antes se contaban FILAS
    # (transform('count')): como la base trae una fila por obligacion x telefono, un
    # cliente con 2 obligaciones y 2 numeros salia con 4. Mismo valor en todas sus filas.
    validos = df.loc[df['numero'] != '', ['doc_cartera', 'numero']].drop_duplicates()
    por_doc = validos.groupby('doc_cartera', sort=False).size()
    conteo = df['doc_cartera'].map(por_doc).fillna(0).astype('int32')
    df['_cant_num'] = conteo
    df['cant_telefonos'] = pd.cut(conteo, bins=[-np.inf, 1, 2, 3, np.inf], labels=['1', '2', '3', '4+']).astype(object)

    _av(pct=2/8)   # TAREA-073: paso 2 de 8 de preparar (avance por pasos, no por tiempo)
    # Edad para el filtro de rango: entero valido (1-129) o NaN
    edad = np.floor(pd.to_numeric(_txt(df['edad']).str.replace(',', '.', regex=False), errors='coerce'))
    df['_edad_num'] = edad.where((edad > 0) & (edad < 130)).astype('float32')

    _av(pct=3/8)   # TAREA-073: paso 3 de 8 de preparar (avance por pasos, no por tiempo)
    # Score del Top N (TAREA-078, Analista 2026-11-05: «Top N clientes por ... por score»): el Score de Crm_Sistema
    # (obligacion.Score, columna 'score'), que la noche escribe en Cartera_A, Cartera_C y CARTERA_B Castigo (100 = el primero;
    # sin Score si ya pagó). Si la base no lo trae, como antes: score_modelo y si no valor_negociacion (del motor).
    df['_score'] = np.nan
    df.attrs['score_col'] = ''
    for c in ('score', 'score_modelo', 'valor_negociacion'):
        v = pd.to_numeric(_txt(df[c]).str.replace(',', '.', regex=False), errors='coerce')
        if v.notna().any():
            df['_score'] = v.astype('float64')
            df.attrs['score_col'] = c
            break

    # Score del telefono como numero (float32) y sin la columna de texto: ahorra memoria en las bases grandes
    df['_score_tel'] = pd.to_numeric(_txt(df['score_numero']).str.replace(',', '.', regex=False),
                                     errors='coerce').astype('float32')
    df.drop(columns=['score_numero'], inplace=True)

    _av(pct=4/8)   # TAREA-073: paso 4 de 8 de preparar (avance por pasos, no por tiempo)
    # Texto en mayusculas
    for c in UPPER_COLS:
        if c in df.columns:
            df[c] = _txt(df[c]).str.upper()

    # Numericos que la UI maneja como texto ('' cuando es 0 o vacio)
    for c in ('mejorcodigo', 'anio_castigo', 'ultimocodigo'):
        num = pd.to_numeric(df[c], errors='coerce').fillna(0).astype('int64')
        df[c] = np.where(num.to_numpy() == 0, '', num.astype(str).to_numpy())

    # Enteros que llegan como '4.0': pasa cuando la columna trae algun vacio en el CSV
    # (telefonos1.py arma la base con merges 'left' y pandas la vuelve float). Se dejan
    # como '4' para que las pildoras, el resumen y el tenor {dias_mora} salgan bien.
    # Solo toca valores tipo 'N.0'; el resto (vacios, textos) queda igual.
    for c in ('dias_mora', 'anio_enriquecimiento', 'solicitud_credito', 'prioridad'):
        df[c] = _txt(df[c]).str.replace(r'^(-?\d+)\.0+$', r'\1', regex=True)
    # Rango de dias de mora para el filtro de todas las carteras (ver MORA_BINS)
    df['rango_mora'] = rango_mora_series(df['dias_mora'])
    # Rango de monto de campana (de 2,000 en 2,000) para el filtro de todas las carteras
    df['rango_monto_camp'] = rango_monto_camp_series(df['monto_campania'])

    # Rank (texto para las pills + numerico precalculado para el filtro)
    df['rank'] = _txt(df['rank']).str.upper().str.replace('.0', '', regex=False)
    df['rank_num'] = pd.to_numeric(df['rank'], errors='coerce').astype('float32')

    _av(pct=5/8)   # TAREA-073: paso 5 de 8 de preparar (avance por pasos, no por tiempo)
    # Resultado IVR (Estado_HT del 03 v2) para el filtro 'Resultado IVR'
    df['ivr_estado'] = _ivr_estado(df['estado_ht'])

    _av(pct=6/8)   # TAREA-073: paso 6 de 8 de preparar (avance por pasos, no por tiempo)
    # Año de compra
    fc = _txt(df['fechacompra']).str.upper()
    year4 = fc.str.slice(0, 4)
    df['fechacompra'] = np.where(
        fc.str.contains('-', regex=False).to_numpy(),
        fc.str.replace(r'-.*$', '', regex=True).str.slice(0, 4).to_numpy(),
        np.where(year4.str.fullmatch(r'\d{4}').fillna(False).to_numpy(),
                 year4.to_numpy(), fc.to_numpy()))

    # Sueldo por rangos con pd.cut
    sueldo_num = pd.to_numeric(_txt(df['sueldo']).str.replace(',', '.', regex=False),
                               errors='coerce')
    # Numerico para el filtro de rango 'Sueldo' (sin dato = 0, igual que la pildora '0.-')
    df['_sueldo_num'] = sueldo_num.fillna(0).astype('float32')
    df['sueldo'] = pd.cut(sueldo_num, bins=SUELDO_BINS, labels=SUELDO_LABELS,
                          right=True).astype(object).fillna(SUELDO_LABELS[0])

    # sin cast a float32: preserva int64 y por tanto el formato exacto del export 'gen'
    df['nrogestiones'] = pd.to_numeric(df['nrogestiones'], errors='coerce').fillna(0)

    _av(pct=7/8)   # TAREA-073: paso 7 de 8 de preparar (avance por pasos, no por tiempo)
    # Fecha ultima gestion: una sola pasada vectorizada
    df['fechaultimagestion_dt'] = _to_datetime_fast(df['fechaultimagestion'])

    # Calculo vectorizado de dias sin gestion (ver recompute_dias_sin_gestion)
    df['fecha_dia'] = df['fechaultimagestion_dt'].to_numpy().astype('datetime64[D]')
    recompute_dias_sin_gestion(df)

    for c in CAT_COLS:
        if c in df.columns:
            df[c] = df[c].astype('category')

    _av(pct=8/8)   # TAREA-073: paso 8 de 8 de preparar (avance por pasos, no por tiempo)
    # --- Precalculos que antes se repetian en CADA click de filtro ---
    df['cuad_num'] = pd.to_numeric(
        df['cuadrante_cobranza'].astype(str).str.extract(r'(?i)^\s*(?:PRIORIDAD\s*|P)(\d)', expand=False),   # TAREA-083: "P1" o "PRIORIDAD 1: ..." 
        errors='coerce').fillna(0).astype('int8')
    df['is_cartera_b'] = df['cartera'].astype(str).str.contains('CARTERA_B', na=False)
    df['has_desc'] = _txt(df['desc_campania']).str.contains(r'\d+\s*%', regex=True, na=False)

    for c in ('nrooperacion', 'operacion', 'idTelefono', 'idCartera'):
        if c not in df.columns:
            df[c] = ''
    return df


def _factorize_col(series):
    """Codifica strings a int32 para poder contar unicos en O(n) sin hashear texto."""
    codes, uniques = pd.factorize(series)
    codes = np.asarray(codes, dtype='int32')
    empty = -1
    try:
        hits = np.flatnonzero(np.asarray(uniques, dtype=object) == '')
        if hits.size:
            empty = int(hits[0])
    except Exception:
        empty = -1
    return codes, int(len(uniques)), empty


def _codigos_cuentas(df, arr):
    """Cuentas (2026-11-24): pares unicos Doc_Cartera + idObligacion (un DNI puede tener una o mas
    obligaciones). Devuelve (codigo int32 por fila, -1 si falta el documento o la obligacion; cuantos
    pares hay; si la base trae idObligacion). El '.0' final no cuenta: '123' y '123.0' son la misma."""
    n = arr['n']
    ocod, ouniq = pd.factorize(df['idobligacion'])
    limpio = _dim_txt(pd.Series(np.asarray(ouniq, dtype=object))).str.replace(r'\.0$', '', regex=True)
    lcod, lun = pd.factorize(limpio)
    lcod = np.asarray(lcod, dtype=np.int64)
    vacio = np.flatnonzero(np.asarray(lun, dtype=object) == '')
    if vacio.size:
        lcod[lcod == vacio[0]] = -1
    obl = np.append(lcod, -1)[np.asarray(ocod)]            # codigo -1 (nulo) -> -1
    doc = arr['doc_codes'].astype(np.int64)
    ok = (obl >= 0) & (doc >= 0) & (doc != arr['doc_empty'])
    cod = np.full(n, -1, dtype='int32')
    if not ok.any():
        return cod, 0, False
    c, u = pd.factorize(doc[ok] * np.int64(len(lun) + 1) + obl[ok])
    cod[ok] = c
    return cod, int(len(u)), True


def register_base_df(df):
    """Registra la base y precalcula los arrays numpy usados por las metricas."""
    global_data['df_base'] = df
    global_data['files_loaded']['base'] = True
    global_data['base_version'] = global_data.get('base_version', 0) + 1
    global_data['cached_uniq'] = None
    global_data['last_global_hash'] = None
    global_data['exclude_mask'] = None
    global_data['exclude_mask_key'] = None
    global_data['exclude_mask_p'] = None
    global_data['exclude_mask_p_key'] = None

    arr = {'n': len(df)}
    arr['num_codes'], arr['num_ncat'], arr['num_empty'] = _factorize_col(df['numero'])
    arr['doc_codes'], arr['doc_ncat'], arr['doc_empty'] = _factorize_col(df['doc_cartera'])
    # Documento normalizado de cada codigo (para el cruce con Alarmas/Pagos)
    arr['doc_norm'] = norm_doc(pd.Series(pd.unique(df['doc_cartera']), dtype=object)).to_numpy(dtype=object)
    arr['cta_codes'], arr['cta_ncat'], arr['hay_cta'] = _codigos_cuentas(df, arr)
    arr['cant_num'] = df['_cant_num'].to_numpy(dtype='float32')
    arr['edad'] = df['_edad_num'].to_numpy(dtype='float32')
    arr['hay_edad'] = bool(np.isfinite(arr['edad']).any())
    arr['sueldo_num'] = df['_sueldo_num'].to_numpy(dtype='float32')
    arr['score'] = df['_score'].to_numpy(dtype='float64')
    arr['score_col'] = df.attrs.get('score_col', '') if np.isfinite(arr['score']).any() else ''
    arr['cuad'] = df['cuad_num'].to_numpy()
    arr['is_cartera_b'] = df['is_cartera_b'].to_numpy(dtype=bool)
    arr['has_desc'] = df['has_desc'].to_numpy(dtype=bool)
    arr['rank_num'] = df['rank_num'].to_numpy(dtype='float32')
    arr['hay_ivr'] = bool((df['ivr_estado'].astype(str) != '').any())
    arr['hay_nuevo'] = bool(df.get('nuevo', pd.Series(dtype=str)).isin(['SI', 'NO']).any())
    arr['nrogestiones'] = df['nrogestiones'].to_numpy(dtype='float32')
    arr['fecha_dt'] = df['fechaultimagestion_dt'].to_numpy()
    # Version truncada a DIA: el filtro de exclusion compara contra un <input type="date">,
    # que no tiene hora. Comparando ns contra ns, un registro gestionado el 10-09 a las
    # 15:30 NO caia dentro de '... a 10/09' (que vale 10-09 00:00:00) y se colaba igual.
    arr['fecha_d'] = df['fecha_dia'].to_numpy().astype('datetime64[D]')
    global_data['arr'] = arr
    print(f"[base] {len(df):,} filas | {arr['num_ncat']:,} telefonos unicos | "
          f"{arr['doc_ncat']:,} documentos unicos | {arr['cta_ncat']:,} cuentas")


def fast_nunique(codes, ncat, empty_code, mask=None):
    """nunique sobre codigos int32 (evita hashear millones de strings)."""
    c = codes if mask is None else codes[mask]
    if c.size == 0:
        return 0
    seen = np.zeros(ncat + 1, dtype=bool)
    seen[c] = True
    seen[ncat] = False            # slot de -1 (nulos)
    if empty_code >= 0:
        seen[empty_code] = False  # cadena vacia no cuenta
    return int(seen.sum())


def _solo_pagos(data):
    """TAREA-095 (Analista 2026-11-26): la pestaña puede apagar «Quitar alarmas» (quitarAlarmas = false)
    para que salgan los clientes con alarma y solo se quiten los que pagaron. Por defecto se
    quitan las dos, como siempre."""
    ch = (data or {}).get('channel_filters') or {}
    return ch.get('quitarAlarmas', True) is False


def get_exclude_mask(solo_pagos=False):
    """Mascara de exclusion (Alarmas/Pagos) cacheada: antes se recalculaba en cada filtro.
    solo_pagos=True (TAREA-095): solo los DNI de Pagos.csv; las alarmas no se quitan."""
    df = global_data['df_base']
    if df is None:
        return None
    if solo_pagos:
        return _exclude_mask_pagos()
    docs = global_data['exclude_docs']
    key = (global_data.get('base_version', 0), global_data.get('excl_version', 0), len(docs))
    if global_data.get('exclude_mask_key') == key:
        return global_data.get('exclude_mask')
    arr = global_data['arr']
    if not docs:
        m, match = None, 0
    else:
        # isin sobre los documentos UNICOS (pocos) y se expande por codigo: rapido
        hit = pd.Series(arr['doc_norm']).isin(docs).to_numpy()
        m = ~hit[arr['doc_codes']]
        match = len(docs & set(arr['doc_norm'][hit]))
    global_data['exclude_mask'] = m
    global_data['exclude_mask_key'] = key
    global_data['exclude_match'] = match
    return m


def _exclude_mask_pagos():
    """Mascara solo con los DNI de Pagos (TAREA-095), cacheada aparte de la de Alarmas+Pagos."""
    docs = global_data.get('exclude_pagos') or set()
    key = (global_data.get('base_version', 0), global_data.get('excl_version', 0), len(docs))
    if global_data.get('exclude_mask_p_key') == key:
        return global_data.get('exclude_mask_p')
    arr = global_data['arr']
    if not docs:
        m = None
    else:
        hit = pd.Series(arr['doc_norm']).isin(docs).to_numpy()
        m = ~hit[arr['doc_codes']]
    global_data['exclude_mask_p'] = m
    global_data['exclude_mask_p_key'] = key
    return m


def _anotar_exclusion(fname, docs):
    """Suma los DNI de un Alarmas/Pagos a las exclusiones; los de Pagos, también a su propio
    conjunto para poder quitar solo pagos (TAREA-095)."""
    nuevos = [d for d in docs.tolist() if d]
    global_data['exclude_docs'].update(nuevos)
    if 'pago' in fname.lower():
        global_data.setdefault('exclude_pagos', set()).update(nuevos)
    global_data['excl_version'] += 1


def exclude_stats():
    """Cuantos DNI de Alarmas/Pagos hicieron match con la base cargada."""
    get_exclude_mask()
    total = len(global_data['exclude_docs'])
    match = int(global_data.get('exclude_match') or 0) if total else 0
    return {'excl_total': total, 'excl_match': match, 'excl_sin_match': total - match}


def unique_values(col, mask=None):
    """Valores unicos usando codigos de categoria (sin materializar sub-DataFrames).

    El vacio ya NO se descarta: sale como la pildora VACIO_LABEL, igual que hace 'Sueldo'.
    Solo se agrega si la columna tiene ademas algun valor real; si esta 100% vacia se
    devuelve la lista vacia y el front sigue mostrando 'Sin datos en base' como antes.
    build_mask() traduce la etiqueta de vuelta al vacio real."""
    s = global_data['df_base'][col]
    hay_vacio = False
    if isinstance(s.dtype, pd.CategoricalDtype):
        codes = s.cat.codes.to_numpy()
        if mask is not None:
            codes = codes[mask]
        cats = s.cat.categories
        presentes = np.unique(codes)
        vals = [cats[i] for i in presentes if i >= 0]
        hay_vacio = bool(presentes.size) and int(presentes[0]) < 0   # codigo -1 = nulo
    else:
        v = s.to_numpy()
        if mask is not None:
            v = v[mask]
        vals = pd.unique(v)
    out = []
    for x in vals:
        sx = str(x)
        if sx == '' or sx == 'nan':
            hay_vacio = True
        else:
            out.append(sx)
    if hay_vacio and out:
        out.append(VACIO_LABEL)
    return out


def _fecha_dia(v):
    """'2026-09-10' del <input type="date"> -> np.datetime64 en dias. None si viene vacio.

    Antes se usaba pd.to_datetime() directo sobre el string: si el input llegaba
    vacio o a medio escribir reventaba o devolvia NaT, y NaT en la comparacion
    hace que el filtro no excluya nada (parecia 'no funciona')."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        ts = pd.to_datetime(s, errors='coerce')
    except Exception:
        return None
    if ts is None or pd.isna(ts):
        return None
    return np.datetime64(ts.date(), 'D')


def refrescar_dsg_si_cambio_el_dia():
    """Si el dashboard quedo abierto de un dia para otro, recalcula los tramos."""
    df = global_data.get('df_base')
    if df is None:
        return
    if global_data.get('dsg_dia') == str(hoy_local()):
        return
    recompute_dias_sin_gestion(df)
    global_data['cached_uniq'] = None
    global_data['last_global_hash'] = None


def build_mask(data):
    """Construye las mascaras booleanas de los filtros SIN copiar el DataFrame.
    Antes cada filtro hacia df = df[mask], es decir ~15 copias completas de la base."""
    df = global_data['df_base']
    if df is None:
        return None
    arr = global_data['arr']
    n = arr['n']

    def col_isin(col, values):
        """isin de las pildoras. VACIO_LABEL se traduce al vacio real de la columna
        (nulo, cadena vacia o el literal 'nan'), que es lo que unique_values etiqueto."""
        reales = [v for v in values if v != VACIO_LABEL]
        m = df[col].isin(reales).to_numpy() if reales else np.zeros(n, dtype=bool)
        if len(reales) != len(values):
            c = df[col]
            m = m | (c.isna().to_numpy() | (c == '').to_numpy() | (c == 'nan').to_numpy())   # pandas 3: to_numpy puede ser de solo lectura
        return m

    excl = get_exclude_mask(solo_pagos=_solo_pagos(data))
    mask = np.ones(n, dtype=bool) if excl is None else excl.copy()

    g_carteras = data.get('g_carteras', [])
    g_cosechas = data.get('g_cosechas', [])
    if g_carteras:
        mask &= col_isin('cartera', g_carteras)
    if g_cosechas:
        mask &= col_isin('cosecha', g_cosechas)

    mask_global = mask
    mask = mask.copy()

    ch = data.get('channel_filters', {}) or {}
    for key, col in (('tipos', 'tipo_iniciogestion'), ('planes', 'plan_regulador'),
                     ('cods', 'mejorcodigo'), ('mecs', 'mejorestadocontacto'),
                     ('caps', 'rangocapital'), ('anios', 'anio_castigo'),
                     ('segs', 'idsegmento'), ('tipoCtos', 'tipoctobusqueda'),
                     ('operadores', 'operador_id'),
                     ('fechascompra', 'fechacompra'), ('sueldos', 'sueldo'),
                     ('productos', 'producto'), ('inbounds', 'inbound'),
                     ('solicitudes', 'solicitud_credito'), ('anios_enriq', 'anio_enriquecimiento'),
                     ('prioridades', 'prioridad'), ('moras', 'dias_mora'),
                     ('rangosMora', 'rango_mora'), ('rangosMontoCamp', 'rango_monto_camp'),
                     ('dias_sin_gestion', 'dias_sin_gestion'),
                     ('cant_telefonos', 'cant_telefonos'), ('ultCods', 'ultimocodigo')):
        if ch.get(key):
            mask &= col_isin(col, ch[key])

    if ch.get('cuadrantes'):
        wanted, raw = [], []
        for p_id in ch['cuadrantes']:
            s = str(p_id).strip()
            if s in ('P1', 'P2', 'P3', 'P4'):
                wanted.append(int(s[1]))
            else:
                raw.append(s)
        cond = np.isin(arr['cuad'], wanted) if wanted else np.zeros(n, dtype=bool)
        if raw:
            cond |= col_isin('cuadrante_cobranza', raw)
        mask &= cond

    # Resultado IVR (03 v2). Si la base no trae Estado_HT (bases viejas) el filtro no
    # aplica: si no, una seleccion que quedo de otra base dejaria la lista en cero.
    if ch.get('res_ivr') and arr.get('hay_ivr', False):
        mask &= col_isin('ivr_estado', ch['res_ivr'])
    if ch.get('nuevos') and arr.get('hay_nuevo', False):
        mask &= col_isin('nuevo', ch['nuevos'])

    if ch.get('plazos'):
        mask &= (col_isin('plazo', ch['plazos']) | arr['is_cartera_b'])

    if ch.get('ranks'):
        rk = arr['rank_num']
        cond = np.zeros(n, dtype=bool)
        for r in ch['ranks']:
            r = str(r).strip()
            if r == VACIO_LABEL:
                cond |= np.isnan(rk)
                continue
            try:
                if '-' in r:
                    r_min, r_max = map(int, r.split('-'))
                    cond |= (rk >= r_min) & (rk <= r_max)
                elif '+' in r:
                    cond |= (rk >= int(r.replace('+', '')))
                else:
                    cond |= (rk == int(r))
            except ValueError:
                pass
        mask &= cond

    # Rangos numericos (conviven con las pildoras: se aplican los dos)
    def _num(v):
        try:
            return float(str(v).replace(',', '.').strip()) if str(v).strip() != '' else None
        except ValueError:
            return None
    smin, smax = _num(ch.get('sueldoMin', '')), _num(ch.get('sueldoMax', ''))
    if smin is not None:
        mask &= (arr['sueldo_num'] >= smin)
    if smax is not None:
        mask &= (arr['sueldo_num'] <= smax)
    cmin, cmax = _num(ch.get('cantMin', '')), _num(ch.get('cantMax', ''))
    if cmin is not None:
        mask &= (arr['cant_num'] >= cmin)
    if cmax is not None:
        mask &= (arr['cant_num'] <= cmax)
    emin, emax = _num(ch.get('edadMin', '')), _num(ch.get('edadMax', ''))
    if (emin is not None or emax is not None) and arr.get('hay_edad', False):
        ed = arr['edad']
        with np.errstate(invalid='ignore'):
            cond = np.isfinite(ed)          # con rango activo, los que no tienen edad quedan fuera
            if emin is not None:
                cond &= (ed >= emin)
            if emax is not None:
                cond &= (ed <= emax)
        mask &= cond

    nro = arr['nrogestiones']
    if ch.get('nroMin'):
        mask &= (nro >= float(ch['nroMin']))
    if ch.get('nroMax'):
        mask &= (nro <= float(ch['nroMax']))

    # Exclusion por fecha de ultima gestion: saca de la seleccion a los que YA se
    # gestionaron dentro del rango. Se compara a nivel DIA (ambos extremos inclusive)
    # y los 'Sin Gestión' (NaT) nunca se excluyen: no hay gestion que excluir.
    fd, fa = _fecha_dia(ch.get('fechaDe')), _fecha_dia(ch.get('fechaA'))
    if fd is not None or fa is not None:
        if fd is not None and fa is not None and fd > fa:
            fd, fa = fa, fd          # rango al reves: el usuario quiso ese mismo rango
        dt_d = arr['fecha_d']
        with np.errstate(invalid='ignore'):
            in_range = ~np.isnat(dt_d)
            if fd is not None:
                in_range &= (dt_d >= fd)
            if fa is not None:
                in_range &= (dt_d <= fa)
        mask &= ~in_range

    # Top N (TAREA-058): al final, sobre todo lo anterior. De los clientes que quedan,
    # deja los N de mayor score (el mayor entre sus filas) con TODAS sus filas.
    # Los clientes sin score quedan fuera cuando el Top N esta activo.
    top_n = _top_n(ch)
    if top_n and arr.get('score_col'):
        mask &= _mascara_top_n(mask, top_n)

    return mask_global, mask


def _top_n(ch):
    try:
        n = int(float(str(ch.get('topN', '')).strip()))
    except ValueError:
        return 0
    return n if n > 0 else 0


def _mascara_top_n(mask, top_n):
    arr = global_data['arr']
    sc, codes = arr['score'], arr['doc_codes']
    m = mask & np.isfinite(sc)
    if arr['doc_empty'] >= 0:
        m &= (codes != arr['doc_empty'])
    if not m.any():
        return np.zeros(arr['n'], dtype=bool)
    mejor = pd.Series(sc[m]).groupby(codes[m]).max()
    # Desempate estable: a igual score, el documento que aparece primero en la base
    orden = pd.DataFrame({'c': mejor.index, 's': mejor.to_numpy()}).sort_values(
        ['s', 'c'], ascending=[False, True], kind='mergesort')
    elegidos = np.zeros(arr['doc_ncat'], dtype=bool)
    elegidos[orden['c'].to_numpy()[:top_n]] = True
    return elegidos[codes] & (codes >= 0)


def apply_filters(data):
    """Compatibilidad con /export: materializa solo el DataFrame filtrado."""
    res = build_mask(data)
    if res is None:
        return None
    _, mask = res
    return None, global_data['df_base'].loc[mask]


def id_cartera_series(df):
    """Version vectorizada de get_id_cartera_fallback (antes: apply axis=1)."""
    if 'idCartera' in df.columns:
        raw = df['idCartera'].to_numpy(dtype=object)
    else:
        raw = np.full(len(df), '', dtype=object)
    s = pd.Series(raw, index=df.index).astype(str).str.strip()
    has = ((s != '') & (s.str.lower() != 'nan')).to_numpy()
    res = np.where(has, raw, '').astype(object)
    cart = df['cartera'].astype(str).str.upper()
    pend = ~has
    for token, val in (('CARTERA_B - ACTIVA', 44), ('CARTERA_B ACTIVA', 44), ('ACTIVA', 44),
                       ('CARTERA_B', 50), ('CARTERA_E', 52), ('CARTERA_F', 48),
                       ('CARTERA_D', 41), ('COD_DQ', 41)):
        sel = pend & cart.str.contains(token, regex=False).to_numpy()
        res[sel] = val
        pend = pend & ~sel
    return pd.Series(res, index=df.index)


def rows_apply(df, fn):
    """Itera filas como dicts: ~5-10x mas rapido que df.apply(axis=1)."""
    return pd.Series([fn(r) for r in df.to_dict('records')], index=df.index, dtype=object)


@app.route('/')
def index():
    try:
        # TAREA-078 ronda 2 (Analista 2026-11-06: «ahi pon recomendado para Cartera_R»): la casilla abre en Cartera_R, en la
        # carpeta de hoy si ya existe (si no, la del mes: solo falta elegir el dia). Antes abria en Cartera_H.
        hoy = datetime.now()
        base = carpeta_cartera(19) if carpeta_cartera else os.path.join(get_data_root(), "Cartera_R")
        mes = os.path.join(base, "ESTRATEGIA_DIARIA", hoy.strftime("%Y-%m"))
        dias = sorted(str(p) for p in Path(mes).glob(f"Estrategia {hoy:%d-%m} (19-*)") if p.is_dir())
        default_path = dias[-1] if dias else mes
    except Exception:
        default_path = ""   # sin carpeta de datos la casilla sale vacia; el usuario pega la ruta a mano
    return render_template('index.html', default_path=default_path)

@app.route('/avance', methods=['GET'])
def avance():
    """Avance real de la carga en curso (TAREA-073 ronda 3)."""
    with _avance_lock:
        a = dict(_avance)
    with _trabajo_lock:
        t = dict(_trabajo)
    ahora = time.time()
    return jsonify({'activo': a['activo'], 'etapa': a['etapa'], 'pct': a['pct'], 'filas': a['filas'],
                    'seg_total': round(ahora - a['t0'], 1) if a['t0'] else 0,
                    'seg_etapa': round(ahora - a['t_etapa'], 1) if a['t_etapa'] else 0,
                    'trabajo': {'id': t['id'], 'estado': t['estado'],
                                'resultado': None if t['estado'] == 'procesando' else t['resultado']}})


# ── Carga en segundo plano (05-11-2026) ──────────────────────────────────────
# Antes /upload y /load_local procesaban DENTRO de la peticion: la pagina tenia que
# mantener una conexion abierta 2-3 minutos y, si el navegador la cortaba (paso el
# 05-11 a los 1 min 30 s, en «preparar»), el servidor terminaba bien (200) pero el
# resultado se perdia y la pagina mostraba error. Ahora la peticion solo recibe y
# responde al instante con un numero de trabajo; la carga corre en un hilo y la
# pagina sigue el avance con /avance (peticiones cortas, campo 'trabajo').
# Si se recarga la pagina durante la carga, /reset no borra nada y la pagina retoma el avance.
_trabajo = {'id': 0, 'estado': 'libre', 'resultado': None}
_trabajo_lock = threading.Lock()
MSG_OCUPADO = 'Ya hay una carga en curso en el servidor. Espera a que termine.'


def _hay_carga_en_curso():
    with _trabajo_lock:
        return _trabajo['estado'] == 'procesando'


def _lanzar_trabajo(fn, *args):
    """Corre fn(*args) en un hilo; fn devuelve {'status': 'ok', ...} o {'error': ...}.
    Devuelve el numero de trabajo, o None si ya habia otro en curso."""
    with _trabajo_lock:
        if _trabajo['estado'] == 'procesando':
            return None
        _trabajo['id'] += 1
        _trabajo.update(estado='procesando', resultado=None)
        jid = _trabajo['id']

    def correr():
        try:
            res = fn(*args)
        except Exception as e:   # MemoryError incluido: que se vea en la pagina y en la ventana negra
            traceback.print_exc()
            res = {'error': f'{type(e).__name__}: {e}'}
        _av(etapa='fin', activo=False)
        with _trabajo_lock:
            _trabajo.update(estado='error' if res.get('error') else 'ok', resultado=res)

    threading.Thread(target=correr, name=f'carga-{jid}', daemon=True).start()
    return jid


@app.route('/upload', methods=['POST'])
def upload():
    if _hay_carga_en_curso():
        return jsonify({'error': MSG_OCUPADO}), 409
    _av(activo=True, etapa='recibir')
    try:
        carpeta, archivos = _guardar_subidos()
    except Exception as e:
        _av(etapa='fin', activo=False)
        return jsonify({'error': f'No se pudieron recibir los archivos: {e}'}), 400
    jid = _lanzar_trabajo(_procesar_subidos, carpeta, archivos)
    if jid is None:
        shutil.rmtree(carpeta, ignore_errors=True)
        return jsonify({'error': MSG_OCUPADO}), 409
    return jsonify({'status': 'procesando', 'trabajo': jid})


def _guardar_subidos():
    """Copia cada archivo subido a una carpeta temporal propia: el temporal de Flask se
    cierra al terminar la peticion y el hilo de la carga lo usa despues."""
    carpeta = tempfile.mkdtemp(prefix='dash_carga_')
    archivos = []
    try:
        for i, f in enumerate(request.files.getlist('files[]')):
            ruta = os.path.join(carpeta, f'{i}.csv')
            f.save(ruta)
            archivos.append((f.filename or '', ruta))
    except Exception:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise
    return carpeta, archivos


def _procesar_subidos(carpeta, archivos):
    try:
        return _procesar_archivos(archivos)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def _procesar_archivos(archivos):
    # Si en esta tanda viene una base (no solo Alarmas/Pagos) Y ya habia una base cargada,
    # es otra cartera: se borra lo anterior, incluidas sus exclusiones.
    # Si todavia no hay base (p. ej. se subieron Alarmas/Pagos primero), NO se borra nada:
    # esas exclusiones son de esta carga (TAREA-058; antes se perdian y los que ya pagaron
    # volvian a salir en la estrategia).
    trae_base = any(not any(x in n.lower() for x in ('alarma', 'pago')) for n, _ in archivos)
    ya_hay_base = global_data['files_loaded'].get('base') or global_data['files_loaded'].get('correos')
    if trae_base and ya_hay_base:
        _reset_estado()

    for nombre, ruta in archivos:
        fname = nombre.lower()
        if 'alarma' in fname or 'pago' in fname:
            try:
                try:
                    df = pd.read_csv(ruta, dtype=str, low_memory=False)
                except Exception as ex:
                    print("Error leyendo alarmas/pagos:", ex)
                    df = pd.DataFrame()
                doc_col = next((c for c in df.columns if str(c).lower().strip() in ['documento', 'doc']), None)
                if doc_col:
                    docs = norm_doc(df[doc_col].dropna())
                    _anotar_exclusion(fname, docs)
            except Exception as e:
                return {'error': str(e)}

            if 'alarma' in fname:
                global_data['files_loaded']['alarmas'] = True
            else:
                global_data['files_loaded']['pagos'] = True
            _anotar_archivo(nombre, df)
        elif 'correo' in fname:
            try:
                df = pd.read_csv(ruta, usecols=is_needed_col, low_memory=False, dtype=str)
                registrar_correos(df)
                _anotar_archivo(nombre, df)
            except Exception as e:
                return {'error': f'correos.csv: {e}'}
        else:
            try:
                with open(ruta, 'rb') as fh:
                    df = leer_base_con_avance(fh, os.path.getsize(ruta))
                _anotar_archivo(nombre, df)
                preparar_y_registrar(df)
                # correos.csv subido ANTES que los telefonos: se registra de nuevo
                # para que tome los cuadrantes de esta base
                if global_data.get('correos_raw') is not None:
                    registrar_correos(global_data['correos_raw'])
            except Exception as e:
                return {'error': str(e)}

    return {'status': 'ok', 'files_loaded': global_data['files_loaded'], 'archivos': global_data.get('archivos', [])}


# --- Reconocimiento de carpetas de Cartera_G (Cartera_G_telefonos_2.py) -------------
# Si la carpeta trae cartera_g_AAAAMMDD.csv, /load_local no la procesa con
# pandas: devuelve el texto de los CSV y el navegador arma el dashboard Cartera_G
# (static/js/cartera_g.js), que es como funcionaba el HTML original.
_CARTERA_G_PREFIJOS = ('cartera_g_', 'alarmas_cartera_g_', 'pagos_cartera_g_')


def _archivos_cartera_g(folder):
    """Lista [{'name','text'}] con el CSV mas reciente de cada tipo, o None si no es carpeta Cartera_G."""
    try:
        nombres = os.listdir(folder)
    except OSError:
        return None
    if not any(n.lower().startswith('cartera_g_') and n.lower().endswith('.csv') for n in nombres):
        return None
    archivos = []
    for prefijo in _CARTERA_G_PREFIJOS:
        encontrados = sorted(n for n in nombres
                             if n.lower().startswith(prefijo) and n.lower().endswith('.csv'))
        if encontrados:
            nombre = encontrados[-1]   # ..._AAAAMMDD.csv -> el ultimo es el mas nuevo
            with open(os.path.join(folder, nombre), encoding='utf-8-sig') as fh:
                archivos.append({'name': nombre, 'text': fh.read()})
    # correos.csv (correos.py): activa la pestana Correos del dashboard Cartera_G
    correos = next((n for n in nombres if n.lower() == 'correos.csv'), None)
    if correos:
        with open(os.path.join(folder, correos), encoding='utf-8-sig') as fh:
            archivos.append({'name': correos, 'text': fh.read()})
    return archivos


@app.route('/load_local', methods=['POST'])
def load_local():
    if _hay_carga_en_curso():
        return jsonify({'error': MSG_OCUPADO}), 409
    data = request.get_json(silent=True) or {}
    folder = str(data.get('path', '')).strip().strip('"')
    if not folder or not os.path.exists(folder):
        return jsonify({'error': f'La ruta no existe: {folder}'}), 400
    # Cartera_G (version del equipo): se detecta aqui, al instante, y se responde como antes; el dashboard
    # Cartera_G lee esos CSV en el navegador. Lo demas va en segundo plano (TAREA-078).
    try:
        archivos_cartera_g = _archivos_cartera_g(folder)
    except PermissionError as ex:
        return jsonify({'error': f'Un CSV de Cartera_G esta abierto en otro programa (Excel?). Cierralo y reintenta. ({ex.filename})'}), 400
    # Cargar una carpeta siempre es empezar de cero (otra cartera u otro dia):
    # sin esto, las exclusiones de Alarmas/Pagos de la carga anterior seguian activas.
    _reset_estado()
    if archivos_cartera_g is not None:
        return jsonify({'tipo': 'cartera_g', 'archivos': archivos_cartera_g})
    _av(activo=True, etapa='abrir')
    jid = _lanzar_trabajo(_load_local, folder)
    if jid is None:
        return jsonify({'error': MSG_OCUPADO}), 409
    return jsonify({'status': 'procesando', 'trabajo': jid})


def _load_local(folder):
    # Corre en segundo plano (_lanzar_trabajo): devuelve dicts, nunca jsonify. Cartera_G y el reinicio ya se
    # hicieron en la ruta /load_local.
    try:
        # Load Alarmas / Pagos
        for fname in ['Alarmas.csv', 'Pagos.csv']:
            fpath = os.path.join(folder, fname)
            if os.path.exists(fpath):
                nota = ''
                try:
                    df = pd.read_csv(fpath, dtype=str, low_memory=False)
                except Exception as ex:
                    print(f"Error leyendo {fname}:", ex)
                    df = pd.DataFrame()
                    nota = 'no se pudo leer'
                doc_col = next((c for c in df.columns if str(c).lower().strip() in ['documento', 'doc']), None)
                if doc_col:
                    docs = norm_doc(df[doc_col].dropna())
                    _anotar_exclusion(fname, docs)
                if 'alarma' in fname.lower():
                    global_data['files_loaded']['alarmas'] = True
                else:
                    global_data['files_loaded']['pagos'] = True
                _anotar_archivo(fname, df, nota)
            else:
                _anotar_archivo(fname, nota='no está en la carpeta')

        # Load Base — acepta tanto telefono_manejo.csv como telefono_manejo_scoring_tel.csv
        base_candidates = ['telefono_manejo_scoring_tel.csv', 'telefono_manejo.csv']
        base_path = None
        for candidate in base_candidates:
            p = os.path.join(folder, candidate)
            if os.path.exists(p):
                base_path = p
                break

        if base_path is None:
            # Solo correos (TAREA-039): la pestaña Correos funciona sin la base de telefonos.
            correos_path = os.path.join(folder, 'correos.csv')
            if not os.path.exists(correos_path):
                return {'error': f'No se encontro telefono_manejo.csv, telefono_manejo_scoring_tel.csv ni correos.csv en {folder}'}
            dfc = pd.read_csv(correos_path, usecols=is_needed_col, low_memory=False, dtype=str)
            registrar_correos(dfc)
            _anotar_archivo('correos.csv', dfc)
            return {'status': 'ok', 'files_loaded': global_data['files_loaded'], 'archivos': global_data.get('archivos', [])}
             
        try:
            with open(base_path, 'rb') as fh:
                df = leer_base_con_avance(fh, os.path.getsize(base_path))
            _anotar_archivo(os.path.basename(base_path), df)
        except Exception as ex:
            print("Error leyendo base_path:", ex)
            df = pd.DataFrame()
            _anotar_archivo(os.path.basename(base_path), nota='no se pudo leer')

        preparar_y_registrar(df)

        # Correos (TAREA-039): correos.csv lo deja correos_campana.py en la carpeta del dia.
        correos_path = os.path.join(folder, 'correos.csv')
        if os.path.exists(correos_path):
            try:
                dfc = pd.read_csv(correos_path, usecols=is_needed_col, low_memory=False, dtype=str)
                registrar_correos(dfc)
                _anotar_archivo('correos.csv', dfc)
            except Exception as ex:
                print('Error leyendo correos.csv:', ex)
                _anotar_archivo('correos.csv', nota='no se pudo leer')
        else:
            _anotar_archivo('correos.csv', nota='no está (se saca con la opción 3 del menú)')

    except Exception as e:
        return {'error': str(e)}

    return {'status': 'ok', 'files_loaded': global_data['files_loaded'], 'archivos': global_data.get('archivos', [])}

def _anotar_archivo(nombre, df=None, nota=''):
    """TAREA-078 ronda 2 (Analista 2026-11-06: «como se si se cargo alarmas y pagos y el archivo de telefonos?»): que se
    cargo y con cuantas filas, para mostrarlo arriba del dashboard (el recuadro de carga se oculta al terminar)."""
    global_data.setdefault('archivos', []).append({'archivo': nombre, 'ok': df is not None and not nota,
                                                    'filas': int(len(df)) if df is not None else 0, 'nota': nota})

def _reset_estado():
    """Deja el servidor sin base ni exclusiones (Alarmas/Pagos).
    Las exclusiones se ACUMULAN (set.update) para poder subir Alarmas y Pagos en
    tandas distintas; por eso hay que vaciarlas al empezar otra carga. Si no, los
    DNI de la cartera anterior seguian excluyendo en la nueva."""
    global_data['df_base'] = None
    global_data['arr'] = None
    global_data['exclude_docs'] = set()
    global_data['exclude_pagos'] = set()
    global_data['files_loaded'] = {'base': False, 'correos': False, 'alarmas': False, 'pagos': False}
    global_data['archivos'] = []   # TAREA-078 ronda 2
    global_data['correos_state'] = None
    global_data['correos_raw'] = None
    global_data['cached_uniq'] = None
    global_data['last_global_hash'] = None
    global_data['exclude_mask'] = None
    global_data['exclude_mask_key'] = None
    global_data['exclude_mask_p'] = None
    global_data['exclude_mask_p_key'] = None
    global_data['base_version'] = global_data.get('base_version', 0) + 1
    global_data['excl_version'] = global_data.get('excl_version', 0) + 1


@app.route('/reset', methods=['POST'])
def reset_all():
    if _hay_carga_en_curso():
        return jsonify({'status': 'ocupado'})
    _reset_estado()
    return jsonify({'status': 'ok'})

@app.route('/filter', methods=['POST'])
def filter_data():
    data = request.json
    with usar_base(data.get('base')):
        return _filter_data(data)


def _top_n_base(data):
    """Para el aviso del Top N: clientes con y sin score antes de recortar."""
    ch = dict(data.get('channel_filters', {}) or {})
    ch['topN'] = ''
    _, m = build_mask(dict(data, channel_filters=ch))
    arr = global_data['arr']
    con = m & np.isfinite(arr['score'])
    return {'con_score': int(fast_nunique(arr['doc_codes'], arr['doc_ncat'], arr['doc_empty'], con)),
            'sin_score': int(fast_nunique(arr['doc_codes'], arr['doc_ncat'], arr['doc_empty'], m & ~np.isfinite(arr['score'])))}


def _filter_data(data):
    refrescar_dsg_si_cambio_el_dia()
    res = build_mask(data)
    if res is None:
        return jsonify({'error': 'No data loaded'})
    mask_global, mask = res
    arr = global_data['arr']
    # SMS y Manual_Crm_Sistema: al desmarcar a un asesor, los contadores bajan igual que el export
    fuera = _fuera_por_asesor(data, mask)
    if fuera is not None:
        mask = mask & ~fuera

    g_carteras_tuple = tuple(sorted(data.get('g_carteras', [])))
    g_cosechas_tuple = tuple(sorted(data.get('g_cosechas', [])))
    current_hash = hash((global_data.get('base_version', 0), global_data.get('excl_version', 0),
                         len(global_data['exclude_docs']), g_carteras_tuple, g_cosechas_tuple,
                         _solo_pagos(data)))   # TAREA-095: con «Quitar alarmas» apagado cambia la base global

    if global_data.get('cached_uniq') and global_data.get('last_global_hash') == current_hash:
        uniq = global_data['cached_uniq']
    else:
        by_num = lambda x: int(x) if str(x).isdigit() else 0
        uniq = {
            # SIN mask_global a proposito: esta lista alimenta el selector global de
            # carteras (renderGlobalPills en index.html). Con la mascara, al elegir
            # una cartera las demas desaparecen del selector y no hay forma de
            # cambiarse sin Reset. Mismo criterio que 'cosechas', aqui debajo.
            # Ver reviews/TAREA-026.md, hallazgo D.
            'carteras': sorted(unique_values('cartera')),
            'cosechas': sorted(unique_values('cosecha')),
            'tipos': sorted(unique_values('tipo_iniciogestion', mask_global)),
            'planes': sorted(unique_values('plan_regulador', mask_global)),
            'cods': sorted(unique_values('mejorcodigo', mask_global), key=by_num),
            'ultCods': sorted(unique_values('ultimocodigo', mask_global), key=by_num),
            'caps': sorted(unique_values('rangocapital', mask_global)),
            'anios': sorted(unique_values('anio_castigo', mask_global), key=by_num),
            'segs': sorted(unique_values('idsegmento', mask_global)),
            'tipoCtos': sorted(unique_values('tipoctobusqueda', mask_global)),
            'operadores': sorted(unique_values('operador_id', mask_global)),
            'mecs': sorted(unique_values('mejorestadocontacto', mask_global)),
            'cuadrantes': sorted(unique_values('cuadrante_cobranza', mask_global)),
            'plazos': sorted(unique_values('plazo', mask_global)),
            # 'origenes' se retiro el 2026-08-25 a pedido de Analista: la columna ORIGEN se usaba
            # cuando el se sobrescribia otros datos encima, y ya no la usa en ninguna cartera.
            # La columna SIGUE cargandose (COL_MAPPING) para no cambiar el export 'General (Todo)'.
            # Ojo: 00_motor_priorizacion.py y cartera_config.py SI siguen usando ORIGEN. No es lo mismo.
            # Lista fija (no sale de los datos), asi que la pildora del vacio se agrega
            # a mano y solo si de verdad hay Rank nulos en la seleccion global.
            'ranks': (['1', '2', '3', '4', '5', '6-10', '11-20', '21+'] +
                      ([VACIO_LABEL] if bool(np.isnan(arr['rank_num'][mask_global]).any()) else [])),
            'fechascompra': sorted(unique_values('fechacompra', mask_global)),
            'sueldos': sorted(unique_values('sueldo', mask_global)),
            'productos': sorted(unique_values('producto', mask_global)),
            'inbounds': sorted(unique_values('inbound', mask_global)),
            'nuevos': [v for v in ('SI', 'NO') if v in set(unique_values('nuevo', mask_global))],
            'solicitudes': sorted(unique_values('solicitud_credito', mask_global)),
            'anios_enriq': sorted(unique_values('anio_enriquecimiento', mask_global)),
            # TAREA-078 ronda 2: si el cuadrante salio de la prioridad, el filtro «Prioridad» repetiria las tarjetas P1-P4.
            'prioridades': ([] if _cuadrante_desde_prioridad_activo()
                            else sorted(unique_values('prioridad', mask_global))),
            'moras': sorted(unique_values('dias_mora', mask_global), key=by_num),
            # Tramos de mora (todas las carteras): orden logico, solo los que existen
            'rangosMora': (lambda pres: [v for v in MORA_LABELS + [VACIO_LABEL] if v in pres])(
                set(unique_values('rango_mora', mask_global))),
            # Tramos de monto de campana (todas las carteras): orden logico, solo los que existen
            'rangosMontoCamp': (lambda pres: [v for v in MONTO_CAMP_LABELS + [VACIO_LABEL] if v in pres])(
                set(unique_values('rango_monto_camp', mask_global))),
            'cant_telefonos': sorted(unique_values('cant_telefonos', mask_global)),
            # Solo los tramos que EXISTEN en la base, en orden logico. Antes era una lista fija y
            # salian pildoras vacias indistinguibles de las llenas (en CARTERA_B 24-08: '0', '2' y '9'
            # daban cero -- los dos ultimos son domingos, y el '0' depende de la hora a la que se
            # genero el CSV: de madrugada no hay gestiones de hoy, de tarde si).
            'dias_sin_gestion': [v for v in DSG_ORDEN
                                 if v in set(unique_values('dias_sin_gestion', mask_global))],
            # Resultado IVR (03 v2): orden fijo, solo los que existen en la base.
            'res_ivr': [v for v in IVR_ORDEN
                        if v in set(unique_values('ivr_estado', mask_global))]
        }
        # 'Sin dato' va al final de cada lista. Se hace aqui, en un solo sitio, para no
        # tener que meterle una clave de orden especial a cada uno de los sorted() de arriba.
        for _lst in uniq.values():
            if isinstance(_lst, list) and VACIO_LABEL in _lst:
                _lst.remove(VACIO_LABEL)
                _lst.append(VACIO_LABEL)

        global_data['cached_uniq'] = uniq
        global_data['last_global_hash'] = current_hash

    total_rows = int(mask.sum())
    uni_doc = fast_nunique(arr['doc_codes'], arr['doc_ncat'], arr['doc_empty'], mask)
    uni_tel = fast_nunique(arr['num_codes'], arr['num_ncat'], arr['num_empty'], mask)
    if uni_tel == 0:
        uni_tel = total_rows
    # Cuentas = idObligacion unicos por Doc_Cartera con los mismos filtros; None si la base no trae idObligacion
    uni_cta = fast_nunique(arr['cta_codes'], arr['cta_ncat'], -1, mask) if arr.get('hay_cta') else None

    cuad = arr['cuad']
    cuad_stats = {}
    for p in (1, 2, 3, 4):
        m = mask & (cuad == p)
        cuad_stats['P%d' % p] = {
            'tels': fast_nunique(arr['num_codes'], arr['num_ncat'], arr['num_empty'], m),
            'rows': int(m.sum())
        }

    return jsonify({
        'status': 'ok',
        'uniq': uniq,
        'stats': {
            'total_base': arr['n'],
            'global_filtered': int(mask_global.sum()),
            'excluded_docs': len(global_data['exclude_docs']),
            **exclude_stats(),
            'hay_edad': bool(arr.get('hay_edad', False)),
            'score_col': arr.get('score_col', ''),
            'top_n_base': _top_n_base(data) if _top_n(data.get('channel_filters', {}) or {}) and arr.get('score_col') else None,
            'uni_tel': int(uni_tel),
            'uni_doc': int(uni_doc),
            'uni_cta': uni_cta,
            'cuad_stats': cuad_stats,
            # Cosechas que toca la estrategia con TODOS los filtros (globales + del canal). Lo usa el
            # Resumen de estrategia de Cartera_A. Sin los valores que significan 'sin cosecha'.
            'cosechas_estrategia': [c for c in unique_values('cosecha', mask)
                                    if str(c).strip().upper() not in COSECHA_VACIA and c != VACIO_LABEL],
            'has_descuento': bool(np.any(arr['has_desc'] & mask))
        }
    })

def get_persona_map():
    """Carga el mapeo (campana_id, operador_id) -> Persona_id desde campana_gestor en Crm_Sistema."""
    if global_data['persona_map'] is not None:
        return global_data['persona_map']
    if not CRM_SISTEMA_AVAILABLE or _crm_sistema_engine is None:
        global_data['persona_map'] = {}
        return {}
    try:
        with _crm_sistema_engine.connect() as conn:
            result = conn.execute(text(
                "SELECT DISTINCT Campana_id, Operador_id, Persona_id "
                "FROM campana_gestor "
                "WHERE activo = 1 AND eliminado = 0 AND Persona_id > 0"
            ))
            rows = result.fetchall()
        # Clave: (str(campana_id), str(operador_id)) -> Persona_id
        pmap = {}
        for row in rows:
            campana_id, operador_id, persona_id = row[0], row[1], row[2]
            if campana_id is not None and operador_id is not None and persona_id is not None:
                key = (str(int(campana_id)), str(int(operador_id)))
                pmap[key] = int(persona_id)
        global_data['persona_map'] = pmap
        global_data['bd_error'] = None
        print(f"[persona_map] Cargados {len(pmap)} registros de campana_gestor")
        return pmap
    except Exception as e:
        # TAREA-073: NO se guarda el vacio. Antes quedaba {} en cache y la BD se «perdia»
        # hasta cerrar la ventana negra; ahora la siguiente consulta vuelve a intentar.
        print("Error cargando persona_map desde campana_gestor:", e)
        global_data['bd_error'] = str(e)[:300]
        return {}


def get_persona_nombres():
    """Persona_id (str) -> primer nombre, solo de quienes estan en campana_gestor."""
    if global_data['persona_nombres'] is not None:
        return global_data['persona_nombres']
    if not CRM_SISTEMA_AVAILABLE or _crm_sistema_engine is None:
        global_data['persona_nombres'] = {}
        return {}
    try:
        with _crm_sistema_engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT DISTINCT p.idPersona, p.primer_nombre "
                "FROM persona p "
                "INNER JOIN campana_gestor cg ON cg.Persona_id = p.idPersona "
                "WHERE cg.activo = 1 AND cg.eliminado = 0 AND cg.Persona_id > 0"
            )).fetchall()
        nombres = {}
        for pid, nombre in rows:
            if pid is None:
                continue
            n = str(nombre or '').strip()
            nombres[str(int(pid))] = n.title() if n else ''
        global_data['persona_nombres'] = nombres
        print(f"[persona_nombres] Cargados {len(nombres)} nombres de persona")
        return nombres
    except Exception as e:
        # TAREA-073: sin cache del vacio (ver get_persona_map)
        print("Error cargando nombres desde persona:", e)
        global_data['bd_error'] = str(e)[:300]
        return {}


def get_persona_dni():
    """Persona_id (str) -> DNI de la asesora (persona.dni), solo de quienes estan en campana_gestor.
    Es el agentUsername de Manual_Crm_Sistema (Analista 2026-11-12). DNI de solo digitos con menos de 8 se
    completa con ceros a la izquierda (si la BD lo guarda como numero pierde el 0 inicial)."""
    if global_data['persona_dni'] is not None:
        return global_data['persona_dni']
    if not CRM_SISTEMA_AVAILABLE or _crm_sistema_engine is None:
        global_data['persona_dni'] = {}
        return {}
    try:
        with _crm_sistema_engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT DISTINCT p.idPersona, p.dni "
                "FROM persona p "
                "INNER JOIN campana_gestor cg ON cg.Persona_id = p.idPersona "
                "WHERE cg.activo = 1 AND cg.eliminado = 0 AND cg.Persona_id > 0"
            )).fetchall()
        dnis = {}
        for pid, dni in rows:
            if pid is None:
                continue
            d = str(dni if dni is not None else '').strip()
            d = re.sub(r'\.0$', '', d)
            if d.lower() in ('nan', 'none', 'null'):
                d = ''
            if d.isdigit() and len(d) < 8:
                d = d.zfill(8)
            dnis[str(int(pid))] = d
        global_data['persona_dni'] = dnis
        print(f"[persona_dni] Cargados {len(dnis)} DNI de persona")
        return dnis
    except Exception as e:
        # sin cache del vacio (ver get_persona_map)
        print("Error cargando DNI desde persona:", e)
        global_data['bd_error'] = str(e)[:300]
        return {}


def _norm_id_series(s):
    """'123', 123, 123.0, ' 123 ' -> '123'; nulos/'nan' -> ''."""
    if isinstance(s.dtype, pd.CategoricalDtype):
        # Mismo resultado, pero se limpian solo las categorias (pocas) y se reparten por codigo:
        # con cientos de miles de filas era lo mas lento de las asesoras de SMS y Manual_Crm_Sistema.
        cats = _norm_id_series(pd.Series(np.asarray(s.cat.categories, dtype=object)))
        tabla = np.append(cats.to_numpy(dtype=object), '')     # codigo -1 (nulo) -> ''
        return pd.Series(tabla[s.cat.codes.to_numpy()], index=s.index, dtype=object)
    s = s.astype(str).str.strip().str.replace(r'\.0$', '', regex=True)
    return s.where(~s.str.lower().isin(['', 'nan', 'none', 'null']), '')


def gestor_series(df):
    """Gestor_id (str, '' si no hay) de cada fila: campana_gestor por (campana_id, operador_id)."""
    if 'campana_id' not in df.columns or 'operador_id' not in df.columns:
        return pd.Series('', index=df.index, dtype=object)
    pmap = get_persona_map()
    if not pmap:
        return pd.Series('', index=df.index, dtype=object)
    return pd.Series(_persona_activa(df, pmap), index=df.index, dtype=object)


def gestores_mans(df, ch):
    """Asesores para Manual_Crm_Sistema sobre la base YA deduplicada por documento.

    Candidatos = quienes estan en campana_gestor para las campanas de la base,
    mas cualquiera que ya tenga clientes. 'gestoresOff' (del front) son los
    desmarcados: sus clientes salen y no reciben los que no tienen gestor.
    """
    g = gestor_series(df)
    pmap = get_persona_map()
    cams = set(_norm_id_series(df['campana_id']).unique()) if 'campana_id' in df.columns else set()
    candidatos = {str(pid) for (c, _o), pid in pmap.items() if c in cams}
    candidatos |= set(g[g != ''].unique())
    off = {str(x) for x in (ch.get('gestoresOff') or [])}
    sel = sorted(candidatos - off, key=lambda x: int(x) if x.isdigit() else 0)
    return g, sorted(candidatos, key=lambda x: int(x) if x.isdigit() else 0), sel


def _cupos_mans(g, sel):
    """Cupo de clientes de cada asesor marcado en Manual_Crm_Sistema, sobre la base deduplicada por
    documento (g = asesor de cada cliente, '' = sin asesor): total // n, y +1 para los que ya tienen
    mas clientes (menos cambios). Los empates se rompen al azar, pero con semilla del dia y los
    filtros (2026-11-20): asi la lista de asesores muestra exactamente lo que trae el Excel.
    Devuelve (cupo {asesor: n}, actual {asesor: propios que se quedan}, total)."""
    sel = list(sel)
    vals = g.to_numpy(dtype=object) if isinstance(g, pd.Series) else np.asarray(g, dtype=object)
    keep = (vals == '') | pd.Series(vals, dtype=object).isin(set(sel)).to_numpy()
    vals = vals[keep]
    total, n = len(vals), len(sel)
    if not n:
        return {}, {}, total
    cnt = pd.Series(vals[vals != ''], dtype=object).value_counts()
    actual = {a: int(cnt.get(a, 0)) for a in sel}
    base, resto = divmod(total, n)
    semilla = hashlib.md5(f"{hoy_local()}|{total}|{sorted(actual.items())}".encode('utf-8')).hexdigest()
    orden = sorted(sel, key=_id_orden)
    random.Random(semilla).shuffle(orden)                # empates, al azar del dia
    orden.sort(key=lambda a: -actual[a])
    cupo = {a: base + (1 if i < resto else 0) for i, a in enumerate(orden)}
    return cupo, actual, total


def asignar_gestores_mans(df, ch):
    """Reparto de Manual_Crm_Sistema, siempre parejo entre TODOS los clientes (2026-11-24: se quito el
    modo «Solo sus clientes»). Deja a cada asesor elegido con la MISMA cantidad de clientes
    (documentos, no telefonos; la diferencia maxima es 1). Cada cliente conserva su asesor de
    campana_gestor mientras ese asesor no pase su cupo; los que sobran y los que no tienen asesor
    se reparten al azar entre los que les faltan clientes. Solo NO se reparten los clientes de los
    asesores desmarcados: esos salen del Excel.
    Devuelve (df, error)."""
    g, candidatos, sel = gestores_mans(df, ch)
    if not candidatos:
        # Sin BD Crm_Sistema o sin gestores para estas campanas: queda como antes.
        df = df.copy()
        df['_gestor'] = g
        return df, None
    if not sel:
        return None, 'Selecciona al menos un asesor en "Asesores para la estrategia manual".'
    sel_set = set(sel)
    keep = ((g == '') | g.isin(sel_set)).to_numpy()
    df = df.loc[keep].copy()
    vals = np.array(g[keep].to_numpy(dtype=object), copy=True)  # pandas 3: to_numpy puede ser de solo lectura
    rng = np.random.default_rng()                        # que clientes se mueven: al azar, como antes

    # Cupo de cada asesor (el mismo que muestra la lista de asesores)
    cupo, actual, _total = _cupos_mans(g, sel)

    # El asesor que pasa su cupo suelta clientes al azar
    for a in sel:
        exceso = actual[a] - cupo[a]
        if exceso > 0:
            idx = np.flatnonzero(vals == a)
            vals[rng.choice(idx, size=exceso, replace=False)] = ''
    # Los clientes libres van al azar a quienes les faltan
    vacios = np.flatnonzero(vals == '')
    if len(vacios):
        faltan = [a for a in sel for _ in range(cupo[a] - int((vals == a).sum()))]
        rng.shuffle(vacios)
        vals[vacios] = np.array(faltan, dtype=object)
    df['_gestor'] = pd.Series(vals, index=df.index, dtype=object)
    return df, None


@app.route('/gestores_manual', methods=['POST'])
def gestores_manual():
    """Lista para el checklist de la pestana Manual_Crm_Sistema."""
    data = request.json
    with usar_base(data.get('base')):
        res = apply_filters(data)
        if res is None:
            return jsonify({'error': 'No data loaded'})
        _, df = res
        df = df.drop_duplicates(subset=['doc_cartera'])
        ch = data.get('channel_filters', {}) or {}
        g, candidatos, sel = gestores_mans(df, ch)
    nombres = get_persona_nombres()
    conteo = g[g != ''].value_counts().to_dict()
    # Cada marcado muestra con cuantos clientes sale en el Excel: su cupo tras el reparto parejo (el
    # mismo del export). Los desmarcados no entran y sus clientes salen.
    sel_set = set(sel)
    cupo = _cupos_mans(g, sel)[0] if candidatos else {}
    lista = [{'id': pid,
              'nombre': nombres.get(pid) or f'ID {pid}',
              'asignados': int(conteo.get(pid, 0)),            # propios (campana_gestor)
              'queda': int(cupo.get(pid, 0)) if pid in sel_set else 0,
              'on': pid in sel_set} for pid in candidatos]
    lista.sort(key=lambda x: (x['nombre'].lower(), x['id']))
    sin = int((g == '').sum())
    quitados = int(g.isin(set(candidatos) - sel_set).sum())
    en_sel = int(g.isin(sel_set).sum())
    total = (en_sel + sin) if sel else 0    # los sin asesor tambien se reparten
    return jsonify({
        'db': bool(CRM_SISTEMA_AVAILABLE and get_persona_map()),
        'gestores': lista,
        'sin_gestor': sin,
        'quitados': quitados,
        'seleccionados': len(sel),
        'total_export': total,
    })


@app.route('/asesoras_sms', methods=['POST'])
def asesoras_sms():
    """Checklist 'Asesoras para el SMS' (SMS corto / largo): asesoras y clientes."""
    data = request.json
    with usar_base(data.get('base')):
        res = apply_filters(data)
        if res is None:
            return jsonify({'error': 'No data loaded'})
        _, df = res
        df = df.drop_duplicates(subset=['numero'])   # igual que el export SMS
        _, _, _, info = plan_sms(df, data.get('channel_filters', {}) or {})
    return jsonify(info)


# Columnas que leen _armar_mensaje() y sus ayudantes (_grupo_de, _es_activa,
# _op_id, _doc_key, _nro_propio). Si una de esas funciones empieza a leer otra
# columna, agregala aqui: si no, le llega vacia.
COLS_SMS = ['cartera', 'idcartera', 'cosecha', 'operador_id', 'doc_cartera',
            'nombredeudor', 'nombre_pila', 'desc_campania', 'producto', 'moneda',
            'deuda_vencida', 'totaldeuda', 'total_capital', 'monto_campania', 'dias_mora',
            'fecha_vencimiento',
            '_sms_nro', '_sms_nom', '_sms_propio']   # plan_sms() con la BD Crm_Sistema (Analista 2026-11-19)


def _registros_sms(df):
    """Filas como dicts, pero SOLO con las columnas de COLS_SMS. La base trae ~70
    columnas y pasarlas todas a dict era lo mas lento del export SMS."""
    cols = [c for c in COLS_SMS if c in df.columns]
    return df[cols].to_dict('records')


def _mensajes_sms(recs, tenor, asign, nro_fijo, plantilla_custom):
    """[(mensaje, nro)] para cada fila. Un cliente con varios telefonos tiene filas
    identicas en COLS_SMS, asi que su mensaje se arma una sola vez y se reutiliza."""
    memo, res = {}, []
    for r in recs:
        clave = tuple(r.values())
        v = memo.get(clave)
        if v is None:
            v = memo[clave] = _armar_mensaje(r, tenor, asign, nro_fijo, plantilla_custom)
        res.append(v)
    return res


def _resumen_sms(recs, res, ok):
    """attrs['resumen'] de SMS corto/largo a partir de las filas que si salen."""
    ok = np.asarray(ok, dtype=bool)
    nros = [n for (_, n), k in zip(res, ok) if k]
    docs = [_doc_key(r) for r, k in zip(recs, ok) if k]
    # Con la BD, plan_sms() ya marco quien tiene asesora propia y su nombre (_sms_propio / _sms_nom)
    propios = [(bool(r['_sms_propio']) if '_sms_propio' in r else _nro_propio(r) is not None)
               for r, k in zip(recs, ok) if k]
    nombres = [str(r.get('_sms_nom') or '') for r, k in zip(recs, ok) if k]
    ops, total = _resumen_operadores(nros, docs, propios, nombres)
    return {'mensajes': int(ok.sum()), 'total_mensajes': int(ok.sum()),
            'clientes': total, 'total_clientes': total, 'operadores': ops}


def format_export_df(df, key, tenor, is_consolidados=False, sms_plan=None, plantilla_custom=None):
    # sms_plan = (asign, nro_fijo) de plan_sms(); sin el, se calcula con todas las asesoras
    # plantilla_custom = texto del tenor propio cuando tenor == 'custom' (ya validado)
    if is_consolidados:
        out = pd.DataFrame()
        out['id_Cartera'] = id_cartera_series(df)
        out['id_Campana'] = df['campana_id']
        out['Documento'] = df['doc_cartera']
        out['Nombre Estrategia'] = ''
        out['Asesor'] = df['operador_id']
        out['Fecha Inicio'] = ''
        out['Fecha Fin'] = ''
        return out
    if key == 'correos':
        # TAREA-039: un correo por fila (export_data ya quito los repetidos).
        # Formato de carga (Analista 2026-11-12): Cartera_id, Campana_id, Documento (del cliente), Correo.
        out = pd.DataFrame(index=df.index)
        out['Cartera_id'] = id_cartera_series(df)
        out['Campana_id'] = df['campana_id']
        out['Documento'] = df['doc_cartera']
        out['Correo'] = df['correo']
        return out
    if key == 'man':
        out = pd.DataFrame()
        out['ID'] = ''
        out['NROOPERACION'] = df['nrooperacion']
        out['OPERACION'] = df['operacion']
        for c in ['PRODUCTO', 'MONEDA', 'CAPITAL', 'DEUDA_TOTAL', 'DEUDA_VENCIDA', 'MONTO_CAMPANA', 'DESC_CAMPANA', 'MONTO_CAMP_MIN', 'DESC_CAMP_MIN', 'DIAS_MORA', 'FECHA_VENCIMIENTO', 'NROCUOTA', 'PLAZO', 'ORIGEN', 'COSECHA', 'SEGMENTO', 'SEGMENTO_ID', 'PRIORIDAD', 'ESTRATEGIA1', 'ESTRATEGIA2', 'ESTRATEGIA3', 'FECH_ASIGNACION']: out[c] = ''
        out['ID_OPERADOR'] = df['operador_id']
        for c in ['ACTIVO', 'RETIRADO', 'MONTO_ESTUDIO', 'TIENE_PAGO', 'FECHA_PAGO', 'MONTO_PAGO', 'MONTO_NEGOCIACION', 'TIPO_COMISION_ID']: out[c] = ''
        return out
    elif key in ('mans', 'pred'):
        # Formato documento + telefonos en columnas (Analista 2026-11-12): una fila por cliente con
        # telefono, telefono2, telefono3, ... ordenados por Rank del telefono y luego Score_Numero.
        # La tabla ya la arma _preparar_export (_pivot_telefonos); aqui solo se devuelve.
        return df
    elif key == 'ivr':
        out = pd.DataFrame()
        out['Numero'] = df['numero']
        out['Codigo'] = df['idobligacion']
        out['Cliente'] = df['doc_cartera']
        return out
    elif key == 'smsc':
        out = pd.DataFrame()
        out['Cartera_id'] = id_cartera_series(df)
        out['Campana_id'] = df['campana_id']
        out['Documento'] = df['doc_cartera']
        # FIX: usar regex para quitar el prefijo '51' exacto (lstrip era incorrecto)
        out['Telefono'] = df['numero'].astype(str).str.replace(r'^51', '', regex=True)
        asign, nro_fijo = sms_plan if sms_plan else plan_sms(df)[1:3]
        recs = _registros_sms(df)
        res = _mensajes_sms(recs, tenor, asign, nro_fijo, plantilla_custom)
        out['Speech'] = [m for m, _ in res]
        ok = out['Speech'].astype(str).str.strip() != ''
        resumen = _resumen_sms(recs, res, ok.to_numpy())
        out = out[ok]
        out.attrs['resumen'] = resumen
        out.attrs['_nros_sms'] = [n for (_, n), k in zip(res, ok.to_numpy()) if k]   # para el reporte
        return out
    elif key == 'smsl':
        out = pd.DataFrame()
        # FIX: usar regex para quitar el prefijo '51' exacto (lstrip era incorrecto)
        out['NUMERO'] = pd.to_numeric(df['numero'].astype(str).str.replace(r'^51', '', regex=True), errors='coerce').astype('Int64')
        asign, nro_fijo = sms_plan if sms_plan else plan_sms(df)[1:3]
        recs = _registros_sms(df)
        res = _mensajes_sms(recs, tenor, asign, nro_fijo, plantilla_custom)
        out['mensaje'] = [m for m, _ in res]
        out['dni'] = df['doc_cartera']
        ok = out['mensaje'].astype(str).str.strip() != ''
        resumen = _resumen_sms(recs, res, ok.to_numpy())
        out = out[ok]
        out.attrs['resumen'] = resumen
        out.attrs['_nros_sms'] = [n for (_, n), k in zip(res, ok.to_numpy()) if k]   # para el reporte
        return out
    else:
        # 'gen' = volcado crudo: quitar las columnas internas de optimizacion
        # estado_ht / ivr_estado (filtro Resultado IVR) tampoco salen: el export general
        # se mantiene con las mismas columnas de siempre.
        internos = ['cuad_num', 'rank_num', 'is_cartera_b', 'has_desc', 'fecha_dia', 'estado_ht', 'ivr_estado', 'nuevo',
                    'correo', 'ultimocodigo', 'edad', '_cant_num', '_edad_num', '_sueldo_num', 'total_capital', 'monto_campania',
                    'score_modelo', 'valor_negociacion', '_score', '_score_tel',
                    'rango_mora', 'rango_monto_camp']   # columnas de los filtros por tramos
        drop = [c for c in internos if c in df.columns]
        out = df.drop(columns=drop) if drop else df
        if 'cuadrante_cobranza' in out.columns:
            out = out.copy() if out is df else out
            out['cuadrante_cobranza'] = _cuadrante_corto(out['cuadrante_cobranza'])
        return out

# xlsxwriter escribe el Excel 2-3 veces mas rapido que openpyxl (mismo archivo).
# Si no esta instalado (pip install xlsxwriter) se usa openpyxl como antes.
try:
    import xlsxwriter  # noqa: F401
    _EXCEL_ENGINE = 'xlsxwriter'
except ImportError:
    _EXCEL_ENGINE = 'openpyxl'


# =============================================================================
# REPORTE DE ESTRATEGIA (Excel que se baja junto con cada export)
# Por cada dimension (Cartera, Asesor, Rango capital, Mejor estado contacto,
# Producto...) cuenta clientes (DNI unicos) y telefonos / mensajes / correos.
# Se arma en /export y queda guardado un rato en memoria; el navegador lo pide
# con /reporte/<id> justo despues de bajar el archivo de la estrategia.
# =============================================================================
CANAL_NOMBRE = {'gen': 'General (Todo)', 'mans': 'Manual_Crm_Sistema', 'man': 'Manual',
                'pred': 'Predictivo/IVR', 'ivr': 'IVR', 'smsc': 'SMS corto', 'smsl': 'SMS largo',
                'correos': 'Correos'}

# (titulo en el Excel, columna de la base). Una dimension sin ningun dato en las
# filas exportadas no sale. 'Asesor' se arma aparte segun el canal (_etiquetas_asesor).
#   - Cosecha: solo si la base trae cosechas de verdad (no '', '0', 'SIN COSECHA'...).
#   - Prioridad: la de Crm_Sistema (obligacion.prioridad), en todas las carteras que la traen (TAREA-078).
DIMS_REPORTE = [('Cartera', 'cartera'), ('Cosecha', 'cosecha'), ('Asesor', None),
                ('Rango capital', 'rangocapital'), ('Mejor estado contacto', 'mejorestadocontacto'),
                ('Tipo Inicio Gestión', 'tipo_iniciogestion'),   # TAREA-082 (Analista 2026-11-07)
                ('Plazo', 'plazo'),   # TAREA-088 (Analista 2026-11-24): arriba de Producto
                ('Producto', 'producto'), ('Prioridad', 'prioridad')]
# Estas se listan en su orden natural ('1.- [...]', '2.- [...]'); el resto, de mayor a menor.
DIMS_ORDEN_ETIQUETA = {'Rango capital', 'Prioridad'}
# Valores de cosecha que en realidad significan "no tiene cosecha"
COSECHA_VACIA = {'', '0', '-', 'NA', 'N/A', 'SIN COSECHA', 'SIN DATO', 'SIN_COSECHA'}


_reportes = {}            # id -> (bytes, nombre de archivo)
_reportes_lock = threading.Lock()


def _cuadrante_corto(s):
    """TAREA-082 ronda 5 (Analista 2026-11-07: «no tiene q ir toda esta tonteria GESTIÓN MANUAL»): en los exports el
    cuadrante sale como P1-P4 ('PRIORIDAD 1: GESTIÓN MANUAL (ALTO POTENCIAL)' -> 'P1'); lo demás queda igual."""
    return _dim_txt(s).str.replace(r'^\s*PRIORIDAD\s*(\d+)\b.*$', r'P\1', case=False, regex=True)


def _dim_txt(s):
    """Texto limpio de una columna (tambien si es category), '' si viene vacia."""
    if isinstance(s.dtype, pd.CategoricalDtype):
        # Se limpian solo las categorias (pocas) y se reparten por codigo: mucho mas
        # rapido que convertir millones de filas a texto.
        cats = _dim_txt(pd.Series(np.asarray(s.cat.categories, dtype=object)))
        tabla = np.append(cats.to_numpy(dtype=object), '')     # codigo -1 (nulo) -> ''
        return pd.Series(tabla[s.cat.codes.to_numpy()], index=s.index, dtype=object)
    s = s.astype(object)
    s = s.where(s.notna(), '').astype(str).str.strip()
    return s.where(~s.str.lower().isin(['nan', 'none', 'null']), '')


def _codigos(valores):
    """Codigos int para contar unicos rapido; '' -> -1."""
    cod, uniq = pd.factorize(valores)
    cod = cod.astype(np.int64)
    if len(uniq):
        vacio = np.flatnonzero(np.asarray(uniq, dtype=object) == '')
        if len(vacio):
            cod[cod == vacio[0]] = -1
    return cod, len(uniq)


def _nombre_op_config():
    """operador_id (str) -> nombre, segun CONFIG_TELEFONOS + NOMBRE_OPERADOR."""
    res = {}
    for grp in CONFIG_TELEFONOS.values():
        for oid, tel in (grp.get('operadores') or {}).items():
            nom = NOMBRE_OPERADOR.get(str(tel), '')
            if nom:
                res.setdefault(str(oid), nom)
    return res


def _etiquetas_asesor(key, rows, nros_sms=None):
    """(titulo, etiqueta por fila) del asesor que lleva cada fila exportada."""
    n = len(rows)
    if key in ('smsc', 'smsl') and nros_sms is not None:
        nros = pd.Series(list(nros_sms), dtype=object).astype(str).str.strip()
        if '_sms_nom' in rows.columns and len(rows) == len(nros):
            # Con la BD (Analista 2026-11-19): nombre de la asesora activa, aunque lleve el numero de Asesora_Principal
            noms = _dim_txt(rows['_sms_nom']).to_numpy(dtype=object)
            labs = [(f"{nm or NOMBRE_OPERADOR.get(v) or 'Sin nombre'} - {v}" if v else '')
                    for nm, v in zip(noms, nros.to_numpy(dtype=object))]
            return 'Asesora (número del SMS)', np.array(labs, dtype=object)
        lab = {v: (f"{NOMBRE_OPERADOR.get(v) or 'Sin nombre'} - {v}" if v else '')
               for v in nros.unique()}
        return 'Asesora (número del SMS)', nros.map(lab).to_numpy(dtype=object)
    if key == 'mans' and '_gestor' in rows.columns:
        g = _dim_txt(rows['_gestor']).str.replace(r'\.0$', '', regex=True)
        nombres = get_persona_nombres() if g.ne('').any() else {}
        lab = {v: (f"{nombres.get(v) or 'Gestor'} (ID {v})" if v else '') for v in g.unique()}
        return 'Asesor (Gestor_id)', g.map(lab).to_numpy(dtype=object)
    if 'operador_id' not in rows.columns:
        return 'Asesor', np.full(n, '', dtype=object)
    op = _norm_id_series(rows['operador_id'].astype(object))
    cfg = _nombre_op_config()
    # Sin nombre en CONFIG_TELEFONOS: el de la persona de campana_gestor (si hay BD)
    falta = [o for o in op.unique() if o and o not in cfg]
    if falta:
        g = gestor_series(rows)
        if g.ne('').any():
            nombres = get_persona_nombres()
            t = pd.DataFrame({'op': op.to_numpy(), 'g': g.to_numpy()})
            t = t[(t['g'] != '') & t['op'].isin(falta)]
            if len(t):
                top = t.groupby('op')['g'].agg(lambda x: x.value_counts().index[0])
                for o, pid in top.items():
                    if nombres.get(pid):
                        cfg[o] = nombres[pid]
    lab = {o: ((f"{cfg[o]} (op {o})" if cfg.get(o) else f"Operador {o}") if o else '')
           for o in op.unique()}
    return 'Asesor (operador de la cartera)', op.map(lab).to_numpy(dtype=object)


def _orden_etiqueta(v):
    m = re.match(r'^\s*(-?\d+(?:\.\d+)?)', str(v))
    return (0, float(m.group(1)), str(v)) if m else (1, 0.0, str(v))


def _tabla_conteo(dim_vals, doc_cod, ndoc, uni_cod, peso, modo, natural, vacio=VACIO_LABEL):
    """[(valor, clientes, unidades)] para una dimension.
    modo: 'filas' (cada fila exportada es una unidad), 'unicos' (unidades distintas)
    o 'peso' (una fila por cliente; unidades = telefonos de ese cliente en la base)."""
    dim_vals = np.where(dim_vals == '', vacio, dim_vals).astype(object)
    dcod, dlab = pd.factorize(dim_vals)
    nd = len(dlab)
    base = np.int64(ndoc + 1)
    ok = doc_cod >= 0
    k = np.unique(dcod[ok].astype(np.int64) * base + doc_cod[ok])
    dim_de_k = (k // base).astype(np.int64)
    clientes = np.bincount(dim_de_k, minlength=nd)
    if modo == 'filas':
        unidades = np.bincount(dcod, minlength=nd)
    elif modo == 'unicos':
        okt = uni_cod >= 0
        ku = np.unique(dcod[okt].astype(np.int64) * np.int64(uni_cod.max() + 2) + uni_cod[okt])
        unidades = np.bincount((ku // np.int64(uni_cod.max() + 2)).astype(np.int64), minlength=nd)
    else:
        unidades = np.bincount(dim_de_k, weights=peso[k % base], minlength=nd).round().astype(np.int64)
    filas = [(str(dlab[i]), int(clientes[i]), int(unidades[i])) for i in range(nd)]
    if natural:
        filas.sort(key=lambda f: (f[0] == vacio, _orden_etiqueta(f[0])))
    else:
        filas.sort(key=lambda f: (f[0] == vacio, -f[1], -f[2], f[0]))
    return filas


def _datos_reporte(key, is_consolidados, rows, df_filtrado, nros_sms=None):
    """Arma las tablas del reporte a partir de las filas que SI salen en el archivo."""
    # Predictivo tambien sale por cliente desde 2026-11-12 (documento + telefonos en columnas)
    por_cliente = is_consolidados or key in ('man', 'mans', 'pred')
    if key in ('smsc', 'smsl') and not is_consolidados:
        unidad = 'Mensajes'
    elif key == 'correos':
        unidad = 'Correos'
    elif por_cliente:
        unidad = 'Teléfonos (base filtrada)'
    else:
        unidad = 'Teléfonos'

    docs = _dim_txt(rows['doc_cartera']).to_numpy(dtype=object)
    doc_cod, ndoc = _codigos(docs)
    tels = _dim_txt(rows['numero']).to_numpy(dtype=object) if 'numero' in rows.columns \
        else np.full(len(rows), '', dtype=object)
    uni_cod, _ = _codigos(tels)
    peso = None
    if por_cliente:
        # Telefonos de cada cliente entre las filas que cumplen los filtros
        t = pd.DataFrame({'d': _dim_txt(df_filtrado['doc_cartera']).to_numpy(dtype=object),
                          'n': _dim_txt(df_filtrado['numero']).to_numpy(dtype=object)})
        t = t[(t['n'] != '') & (t['d'] != '')].drop_duplicates()
        por_doc = t.groupby('d').size()
        _, uniq_docs = pd.factorize(docs)
        peso = np.zeros(ndoc + 1, dtype=np.float64)
        peso[:len(uniq_docs)] = pd.Series(np.asarray(uniq_docs, dtype=object)).map(por_doc).fillna(0).to_numpy()
        modo = 'peso'
    elif key in ('smsc', 'smsl', 'pred', 'ivr', 'correos'):
        modo = 'filas'          # el export ya viene con una fila por numero / correo
    else:
        modo = 'unicos'         # 'gen': volcado crudo, puede repetir numeros

    ok = doc_cod >= 0
    tot_cli = int(len(np.unique(doc_cod[ok])))
    if modo == 'filas':
        tot_uni = int(len(rows))
    elif modo == 'unicos':
        tot_uni = int(len(np.unique(uni_cod[uni_cod >= 0])))
    else:
        tot_uni = int(round(peso[np.unique(doc_cod[ok])].sum()))

    tablas = []
    todas = np.ones(len(rows), dtype=bool)
    for titulo, col in DIMS_REPORTE:
        m = todas                     # filas que entran en esta tabla
        if col is None:
            titulo, vals = _etiquetas_asesor(key, rows, nros_sms)
        elif col in rows.columns:
            vals = _dim_txt(rows[col]).to_numpy(dtype=object)
        else:
            continue
        if col == 'cosecha':
            vals = np.where(pd.Series(vals).str.upper().isin(COSECHA_VACIA).to_numpy(), '', vals)
        if not (vals[m] != '').any():
            continue
        filas = _tabla_conteo(vals[m], doc_cod[m], ndoc, uni_cod[m], peso, modo,
                              titulo in DIMS_ORDEN_ETIQUETA,
                              'Sin asesor' if col is None else VACIO_LABEL)
        unicos = tot_cli if m is todas else int(len(np.unique(doc_cod[m][doc_cod[m] >= 0])))
        tablas.append({'titulo': titulo, 'filas': filas, 'unicos': unicos,
                       'traslape': sum(f[1] for f in filas) > unicos,
                       'nota': ''})
    return {'unidad': unidad, 'tot_cli': tot_cli, 'tot_uni': tot_uni, 'tablas': tablas}


def _xlsx_reporte(meta, datos):
    """Bytes del .xlsx del reporte. Usa xlsxwriter (guarda el valor de las formulas,
    asi se ve bien hasta en la vista previa de WhatsApp/Outlook) y si no esta, openpyxl."""
    unidad = datos['unidad']
    celdas = []             # (fila, col, valor, estilo, formula)

    def put(r, c, v, est='txt', f=None):
        celdas.append((r, c, v, est, f))

    r = 0
    put(r, 0, meta['titulo'], 'titulo'); r += 2
    for etq, val in meta['lineas']:
        put(r, 0, etq, 'etq'); put(r, 1, val, 'txt'); r += 1
    put(r, 0, 'Clientes únicos (DNI)', 'etq'); put(r, 1, datos['tot_cli'], 'num_b'); r += 1
    put(r, 0, f'{unidad}', 'etq'); put(r, 1, datos['tot_uni'], 'num_b'); r += 1
    put(r, 0, 'Los totales de arriba cuentan cada cliente una sola vez. En cada tabla, un cliente '
              'que tiene filas en dos grupos (ej. dos productos) se cuenta en los dos.', 'nota')
    r += 2

    for t in datos['tablas']:
        filas = t['filas']
        put(r, 0, t['titulo'], 'cab'); put(r, 1, 'Clientes (DNI)', 'cab'); put(r, 2, '% Clientes', 'cab')
        put(r, 3, unidad, 'cab'); put(r, 4, f'% {unidad}', 'cab')
        r += 1
        r1 = r + 1                        # fila Excel (1-based) del primer dato
        rt = r + len(filas) + 1           # fila Excel del total
        sc = sum(f[1] for f in filas) or 0
        su = sum(f[2] for f in filas) or 0
        for val, cli, uni in filas:
            fx = r + 1
            put(r, 0, val, 'txt'); put(r, 1, cli, 'num'); put(r, 3, uni, 'num')
            put(r, 2, (cli / sc) if sc else 0, 'pct', f'=IF($B${rt}=0,0,B{fx}/$B${rt})')
            put(r, 4, (uni / su) if su else 0, 'pct', f'=IF($D${rt}=0,0,D{fx}/$D${rt})')
            r += 1
        put(r, 0, 'Total', 'tot')
        put(r, 1, sc, 'num_t', f'=SUM(B{r1}:B{rt - 1})')
        put(r, 2, 1 if sc else 0, 'pct_t', f'=SUM(C{r1}:C{rt - 1})')
        put(r, 3, su, 'num_t', f'=SUM(D{r1}:D{rt - 1})')
        put(r, 4, 1 if su else 0, 'pct_t', f'=SUM(E{r1}:E{rt - 1})')
        r += 1
        if t.get('nota'):
            put(r, 0, t['nota'], 'nota')
            r += 1
        if t['traslape']:
            put(r, 0, f'Ojo: la suma de clientes ({sc:,}) es mayor que los clientes únicos '
                      f'({t["unicos"]:,}) porque algunos están en más de un grupo.', 'nota')
            r += 1
        r += 1

    anchos = [44, 15, 12, 24, 14]
    s = io.BytesIO()
    if _EXCEL_ENGINE == 'xlsxwriter':
        import xlsxwriter
        wb = xlsxwriter.Workbook(s, {'in_memory': True})
        ws = wb.add_worksheet('Reporte')
        base = {'font_name': 'Arial', 'font_size': 10}
        F = {
            'txt': wb.add_format(base), 'etq': wb.add_format({**base, 'bold': True}),
            'titulo': wb.add_format({**base, 'bold': True, 'font_size': 14}),
            'nota': wb.add_format({**base, 'italic': True, 'font_color': '#666666', 'font_size': 9}),
            'cab': wb.add_format({**base, 'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#1F6F5C',
                                  'border': 1, 'text_wrap': True}),
            'num': wb.add_format({**base, 'num_format': '#,##0', 'border': 1}),
            'num_b': wb.add_format({**base, 'num_format': '#,##0', 'bold': True}),
            'pct': wb.add_format({**base, 'num_format': '0.0%', 'border': 1}),
            'tot': wb.add_format({**base, 'bold': True, 'bg_color': '#E8F3EF', 'border': 1}),
            'num_t': wb.add_format({**base, 'bold': True, 'bg_color': '#E8F3EF', 'num_format': '#,##0', 'border': 1}),
            'pct_t': wb.add_format({**base, 'bold': True, 'bg_color': '#E8F3EF', 'num_format': '0.0%', 'border': 1}),
        }
        F['txt_b'] = wb.add_format({**base, 'border': 1})
        for i, w in enumerate(anchos):
            ws.set_column(i, i, w)
        ws.fit_to_pages(1, 0)           # al imprimir: todo el ancho en una hoja
        en_tabla = {(rr, 0) for rr, cc, _v, est, _f in celdas if est in ('num', 'pct') and cc == 1}
        for rr, cc, v, est, f in celdas:
            fmt = F['txt_b'] if (rr, cc) in en_tabla else F[est]
            if f:
                ws.write_formula(rr, cc, f, fmt, v)
            else:
                ws.write(rr, cc, v, fmt)
        wb.close()
    else:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
        wb = Workbook()
        ws = wb.active
        ws.title = 'Reporte'
        borde = Border(*(Side(style='thin', color='999999'),) * 4)
        verde = PatternFill('solid', fgColor='1F6F5C')
        claro = PatternFill('solid', fgColor='E8F3EF')
        en_tabla = {(rr, 0) for rr, cc, _v, est, _f in celdas if est in ('num', 'pct') and cc == 1}
        for i, w in enumerate(anchos):
            ws.column_dimensions['ABCDE'[i]].width = w
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        for rr, cc, v, est, f in celdas:
            c = ws.cell(row=rr + 1, column=cc + 1, value=f if f else v)
            c.font = Font(name='Arial', size={'titulo': 14, 'nota': 9}.get(est, 10),
                          bold=est in ('titulo', 'etq', 'cab', 'num_b', 'tot', 'num_t', 'pct_t'),
                          italic=est == 'nota', color={'cab': 'FFFFFF', 'nota': '666666'}.get(est))
            if est in ('num', 'num_b', 'num_t'):
                c.number_format = '#,##0'
            if est in ('pct', 'pct_t'):
                c.number_format = '0.0%'
            if est == 'cab':
                c.fill = verde
                c.alignment = Alignment(wrap_text=True)
            if est in ('tot', 'num_t', 'pct_t'):
                c.fill = claro
            if est in ('cab', 'num', 'pct', 'tot', 'num_t', 'pct_t') or (rr, cc) in en_tabla:
                c.border = borde
        wb.save(s)
    return s.getvalue()


def _guardar_reporte(contenido, nombre):
    rid = hashlib.sha1(os.urandom(16)).hexdigest()[:20]
    with _reportes_lock:
        if len(_reportes) >= 20:            # solo se guardan los ultimos
            for k in list(_reportes)[:len(_reportes) - 19]:
                _reportes.pop(k, None)
        _reportes[rid] = (contenido, nombre)
    return rid


def _nombre_archivo(data):
    """Nombre estándar que manda main.js en Predictivo, IVR y SMS (TAREA-078), ej. 20261105_IVR_CRC.
    '' si no vino. Solo letras, números, '_' y '-' (es parte de un nombre de archivo)."""
    return re.sub(r'[^A-Za-z0-9_-]', '', str(data.get('nombre_archivo') or ''))[:80]


def _armar_reporte(data, key, is_consolidados, out_df, ctx):
    """id del reporte guardado, o None si algo falla (el export NO se cae por esto)."""
    try:
        rows = ctx['final'].loc[out_df.index]
        nros = ctx.get('nros_sms')
        datos = _datos_reporte(key, is_consolidados, rows, ctx['filtrado'], nros)
        canal = CANAL_NOMBRE.get(key, key)
        if is_consolidados:
            canal = f'Consolidados - {canal}'
        archivo = _nombre_archivo(data) or (f"Consolidados_{key}" if is_consolidados else f"Estrategia_{key}")
        lineas = [('Canal', canal),
                  ('Generado', datetime.now().strftime('%d/%m/%Y %H:%M')),
                  ('Carteras', ', '.join(map(str, data.get('g_carteras') or [])) or 'Todas'),
                  ('Cosechas', ', '.join(map(str, data.get('g_cosechas') or [])) or 'Todas'),
                  ('Archivo', archivo)]
        if key in ('man', 'mans') and not is_consolidados:
            lineas.append(('Orden', 'De mayor a menor TotalDeuda del cliente (S/, TC '
                                    f'{TC_USD_SOLES}); el asesor sigue saliendo al azar'))
        if data.get('_solo_reporte') and key == 'mans' and not is_consolidados:
            # TAREA-082: reporte pedido con el botón sin un export previo con esos filtros
            lineas.append(('Nota', 'Reporte sin exportar: los clientes sin asesor se repartieron al azar '
                                   'solo para este reporte. Para que coincida con el archivo, exporta '
                                   'primero y luego pulsa «Reporte».'))
        contenido = _xlsx_reporte({'titulo': f'Reporte de estrategia - {canal}', 'lineas': lineas}, datos)
        return _guardar_reporte(contenido, f"Reporte_{archivo}.xlsx")
    except Exception as e:
        print('[reporte] No se pudo armar el reporte:', repr(e))
        return None


@app.route('/reporte_actual', methods=['POST'])
def reporte_actual():
    """TAREA-082: botón «📊 Reporte». Arma el mismo reporte que el export, con los filtros
    de ahora, y lo devuelve sin bajar el archivo de la estrategia."""
    data = request.json or {}
    data['_solo_reporte'] = True
    key = data.get('key')
    is_consolidados = data.get('is_consolidados', False)
    with usar_base(data.get('base')):
        prep, err = _preparar_export(data)
        if err:
            return jsonify({'error': err})
        out_df, _resumen, ctx = prep
        rid = _armar_reporte(data, key, is_consolidados, out_df, ctx)
    with _reportes_lock:
        item = _reportes.get(rid) if rid else None
    if item is None:
        return jsonify({'error': 'No se pudo armar el reporte (revisa la ventana negra).'})
    contenido, nombre = item
    return send_file(io.BytesIO(contenido), download_name=nombre, as_attachment=True,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@app.route('/reporte/<rid>', methods=['GET'])
def bajar_reporte(rid):
    with _reportes_lock:
        item = _reportes.get(rid)   # TAREA-082: ya no se borra al bajarlo (se guardan los últimos 20)
    if item is None:
        return jsonify({'error': 'El reporte ya no está disponible. Vuelve a exportar.'}), 404
    contenido, nombre = item
    # tambien guarda el formato _FMT1 de Manual_Crm_Sistema (xlsx) y Predictivo (csv)
    tipo = 'text/csv' if nombre.lower().endswith('.csv') else \
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return send_file(io.BytesIO(contenido), download_name=nombre, as_attachment=True, mimetype=tipo)


# --- Estrategia manual: orden por deuda -------------------------------------
# Misma convencion que telefonos1.py (TC_USD_SOLES): TotalDeuda viene en moneda
# de origen; para comparar clientes en soles y dolares se pasa todo a soles.
TC_USD_SOLES = 3.5


def _pivot_telefonos(docs_df, filas_tel, quitar_sin_telefono, agente=None):
    """Una fila por cliente: documento, telefono, telefono2, telefono3, ... (Analista 2026-11-12).

    docs_df   : un registro por documento, YA en el orden de salida (su indice queda en el export,
                asi el reporte lo cruza con ctx['final'] como antes).
    filas_tel : las filas que pasaron los filtros (una por obligacion x telefono), de donde salen
                los telefonos de cada cliente. Solo entran los que cumplen los filtros (Rank, etc.).
    Orden de los telefonos de un cliente: Rank del telefono (1 = el mejor) y, a igual Rank o sin
    Rank, Score_Numero de mayor a menor; sin ninguno de los dos, el orden de la base. Cada numero
    sale una sola vez por cliente (la base lo repite en cada obligacion)."""
    t = pd.DataFrame({
        'd': _dim_txt(filas_tel['doc_cartera']).to_numpy(dtype=object),
        'n': _dim_txt(filas_tel['numero']).str.replace(r'\.0$', '', regex=True).to_numpy(dtype=object),
        'rk': pd.to_numeric(filas_tel['rank_num'], errors='coerce').to_numpy(dtype='float64')
              if 'rank_num' in filas_tel.columns else np.nan,
        'sc': pd.to_numeric(filas_tel['_score_tel'], errors='coerce').to_numpy(dtype='float64')
              if '_score_tel' in filas_tel.columns else np.nan,
        'pos': np.arange(len(filas_tel)),
    })
    t = t[(t['d'] != '') & (t['n'] != '')]
    # na_position='last': sin Rank / sin Score van despues de los que si tienen
    t = t.sort_values(['d', 'rk', 'sc', 'pos'], ascending=[True, True, False, True],
                      na_position='last', kind='mergesort')
    t = t.drop_duplicates(['d', 'n'])          # se queda con la mejor fila de cada numero
    t['k'] = t.groupby('d', sort=False).cumcount()
    ancho = t.pivot(index='d', columns='k', values='n') if len(t) else pd.DataFrame()

    docs = _dim_txt(docs_df['doc_cartera'])
    out = pd.DataFrame(index=docs_df.index)
    out['documento'] = docs.to_numpy(dtype=object)
    n_cols = max(1, ancho.shape[1])
    tels = ancho.reindex(docs.to_numpy()) if len(ancho) else pd.DataFrame(index=docs.to_numpy())
    for k in range(n_cols):
        nombre = 'telefono' if k == 0 else f'telefono{k + 1}'
        col = tels[k] if k in tels.columns else pd.Series(np.nan, index=tels.index)
        out[nombre] = col.fillna('').to_numpy(dtype=object)
    if agente is not None:
        # agentUsername: documento (persona.dni) de la asesora del cliente; ultima columna
        out['agentUsername'] = agente.to_numpy(dtype=object)
    if quitar_sin_telefono:
        out = out[out['telefono'] != '']
    out.attrs['resumen'] = {'clientes': int(len(out)),
                            'registros': int((out.filter(regex=r'^telefono') != '').to_numpy().sum())}
    return out


def _deuda_cliente_soles(docs):
    """TotalDeuda de cada cliente (suma de sus obligaciones, en soles), alineada a docs.
    Se toma de la base completa: es la deuda del cliente, no solo la de las filas
    que pasaron los filtros. Sin dato -> NaN."""
    base = global_data['df_base']
    claves = _dim_txt(docs)
    sub = base.loc[_dim_txt(base['doc_cartera']).isin(set(claves.unique())),
                   ['doc_cartera', 'idobligacion', 'totaldeuda', 'moneda']]
    monto = pd.to_numeric(_dim_txt(sub['totaldeuda']).str.replace(',', '', regex=False), errors='coerce')
    mon = _dim_txt(sub['moneda']).str.upper()
    dolar = (mon.str.startswith('D') | mon.str.startswith('US') | mon.str.startswith('$')
             | mon.isin(['2', '2.0'])).to_numpy()
    t = pd.DataFrame({'d': _dim_txt(sub['doc_cartera']).to_numpy(dtype=object),
                      'o': _dim_txt(sub['idobligacion']).str.replace(r'\.0$', '', regex=True).to_numpy(dtype=object),
                      'm': np.where(dolar, monto.to_numpy() * TC_USD_SOLES, monto.to_numpy())})
    t = t[np.isfinite(t['m'].to_numpy(dtype=float))]
    # Una vez cada obligacion (la base trae una fila por obligacion x telefono)
    con_obl = t[t['o'] != ''].drop_duplicates(['d', 'o']).groupby('d')['m'].sum()
    sin_obl = t[t['o'] == ''].groupby('d')['m'].max()
    total = con_obl.combine_first(sin_obl)
    return claves.map(total).astype(float)


def _ordenar_por_deuda(df):
    """Filas de la estrategia manual de mayor a menor TotalDeuda del cliente. Solo
    cambia el ORDEN: el asesor de cada cliente (al azar) no se toca. A igual deuda
    se mantiene el orden anterior; los clientes sin deuda van al final."""
    if df is None or df.empty:
        return df
    deuda = _deuda_cliente_soles(df['doc_cartera'])
    orden = deuda.reset_index(drop=True).sort_values(ascending=False, na_position='last',
                                                     kind='mergesort').index.to_numpy()
    return df.iloc[orden]


@app.route('/export', methods=['POST'])
def export_data():
    data = request.json
    with usar_base(data.get('base')):
        return _export_data(data)


def _preparar_export(data):
    """Filtra, deduplica y arma la tabla de salida. Devuelve (out_df, error)."""
    key = data.get('key')
    tenor = data.get('tenor', '1')
    is_consolidados = data.get('is_consolidados', False)

    res = apply_filters(data)
    if res is None: return None, 'No data'
    _, filtered_df = res

    if filtered_df.empty:
        return None, 'No hay datos para exportar.'
    df_filtrado = filtered_df          # antes de deduplicar: el reporte cuenta sus telefonos

    if is_consolidados:
        filtered_df = filtered_df.drop_duplicates(subset=['doc_cartera'])
    elif key != 'gen':
        # deduplicate
        dup_col = 'doc_cartera' if key in ('man', 'mans', 'pred') else 'numero'   # pred: un cliente por fila (2026-11-12)
        # ensure no empty dup_cols are dropped entirely but keep first
        filtered_df = filtered_df.drop_duplicates(subset=[dup_col])
        if key == 'mans':
            filtered_df, err = asignar_gestores_mans(filtered_df, data.get('channel_filters', {}) or {})
            if err:
                return None, err
            if filtered_df.empty:
                return None, 'No hay clientes para los asesores elegidos.'
        if key in ('man', 'mans'):
            # Regla de la estrategia manual: primero los clientes con mayor TotalDeuda,
            # hasta el de menor deuda. El asesor ya quedo asignado arriba (propio o reparto parejo).
            filtered_df = _ordenar_por_deuda(filtered_df)

    plantilla_custom = None
    if key in ('smsc', 'smsl') and not is_consolidados and str(tenor) == 'custom':
        ch_t = data.get('channel_filters', {}) or {}
        plantilla_custom, err = validar_tenor_custom(ch_t.get('tenorCustom'))
        if err:
            return None, err

    if key in ('smsc', 'smsl') and ASESORAS_SMS_ERROR:   # TAREA-089: sin números reales no sale SMS
        return None, ASESORAS_SMS_ERROR

    sms_plan = None
    if key in ('smsc', 'smsl') and not is_consolidados:
        filtered_df, asign, nro_fijo, _info = plan_sms(filtered_df, data.get('channel_filters', {}) or {})
        if filtered_df.empty:
            return None, 'No hay clientes para las asesoras marcadas en "Asesoras para el SMS".'
        sms_plan = (asign, nro_fijo)

    if key in ('mans', 'pred') and not is_consolidados:
        # documento + telefono, telefono2, ... (Analista 2026-11-12). Manual deja los clientes sin telefono
        # (columna vacia); Predictivo los saca: el marcador no tiene a quien llamar.
        # El indice de out_df es el de filtered_df (un registro por cliente, con su _gestor): el reporte
        # lo cruza con ctx['final'] como siempre.
        agente = None
        if key == 'mans':
            # Gestor_id (Persona_id) de cada cliente tras el reparto parejo
            g = _dim_txt(filtered_df['_gestor']).str.replace(r'\.0$', '', regex=True) \
                if '_gestor' in filtered_df.columns else pd.Series('', index=filtered_df.index, dtype=object)
            dnis = get_persona_dni() if g.ne('').any() else {}
            agente = g.map(lambda v: dnis.get(v, '') if v else '')
        out_df = _pivot_telefonos(filtered_df, df_filtrado, quitar_sin_telefono=(key == 'pred'), agente=agente)
        filtered_df = filtered_df.loc[out_df.index]
        if out_df.empty:
            return None, 'Ningún cliente tiene teléfono con estos filtros.'
    else:
        out_df = format_export_df(filtered_df, key, tenor, is_consolidados, sms_plan, plantilla_custom)
    if key in ('smsc', 'smsl') and not is_consolidados and out_df.empty:
        return None, ('Ningún cliente tiene todos los datos que pide el tenor (por ejemplo, '
                      'un {descuento} sin % en desc_campania). Revisa los campos del tenor.')
    nros_sms = out_df.attrs.pop('_nros_sms', None)
    resumen = dict(out_df.attrs.get('resumen') or {})
    resumen.setdefault('registros', len(out_df))
    resumen.setdefault('clientes', int(filtered_df['doc_cartera'].nunique()))
    ctx = {'filtrado': df_filtrado, 'final': filtered_df, 'nros_sms': nros_sms}
    return (out_df, resumen, ctx), None


def _formato_fmt1(key, out_df, ctx):
    """Formato ANTIGUO (_FMT1) de Manual_Crm_Sistema y Predictivo, armado con los MISMOS clientes y el
    MISMO reparto de asesores que el formato nuevo (_FMT2). Analista 2026-11-12: se bajan los dos."""
    if key == 'mans':
        df = ctx['final'].loc[out_df.index]          # un registro por cliente, ya con _gestor y orden por deuda
        out = pd.DataFrame(index=df.index)
        out['Campana_id'] = df['campana_id']
        out['Cartera_id'] = id_cartera_series(df)
        out['Documento'] = df['doc_cartera']
        out['Telefono'] = ''
        g = _dim_txt(df['_gestor']).str.replace(r'\.0$', '', regex=True) if '_gestor' in df.columns \
            else gestor_series(df)
        out['Gestor_id'] = [int(v) if str(v).isdigit() else '' for v in g]
        return out
    # pred: una fila por telefono (como antes), solo de los clientes del archivo nuevo
    docs = set(_dim_txt(out_df['documento']))
    f = ctx['filtrado']
    df = f[_dim_txt(f['doc_cartera']).isin(docs) & (_dim_txt(f['numero']) != '')]
    df = df.drop_duplicates(subset=['numero'])
    out = pd.DataFrame(index=df.index)
    out['Numero'] = df['numero']
    out['DOC'] = df['doc_cartera']
    out['Cliente'] = df['nombredeudor']
    out['idTelefono'] = df['idTelefono']
    out['CAMPANA_ID'] = df['campana_id']
    return out


def _con_sufijo(nombre, sufijo):
    """'20261112_PRED_CRC.csv' -> '20261112_PRED_CRC_FMT2.csv'"""
    base, punto, ext = nombre.rpartition('.')
    return f"{base}{sufijo}.{ext}" if punto else f"{nombre}{sufijo}"


def _export_data(data):
    key = data.get('key')
    is_consolidados = data.get('is_consolidados', False)

    prep, err = _preparar_export(data)
    if err: return jsonify({'error': err})
    out_df, resumen, ctx = prep
    # TAREA-082 ronda 3 (Analista 2026-11-07): Consolidados es solo otro formato del mismo export: sin reporte
    reporte_id = None if is_consolidados else _armar_reporte(data, key, is_consolidados, out_df, ctx)

    # Analista 2026-11-16: el _FMT2 de Predictivo tambien sale en .xlsx (el _FMT1 de Predictivo sigue en .csv)
    if is_consolidados or key in ('smsl', 'mans', 'pred'):
        s = io.BytesIO()
        out_df.to_excel(s, index=False, engine=_EXCEL_ENGINE, sheet_name='Hoja1')
        s.seek(0)
        filename = f"Consolidados_{key}.xlsx" if is_consolidados else f"{_nombre_archivo(data) or f'Estrategia_{key}'}.xlsx"
        resp = send_file(s, download_name=filename, as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    else:
        s = io.StringIO()
        out_df.to_csv(s, index=False)
        b = io.BytesIO(s.getvalue().encode('utf-8-sig'))
        b.seek(0)
        filename = f"Consolidados_{key}.csv" if is_consolidados else f"{_nombre_archivo(data) or f'Estrategia_{key}'}.csv"
        resp = send_file(b, download_name=filename, as_attachment=True, mimetype='text/csv')
    # Analista 2026-11-12: Manual_Crm_Sistema y Predictivo bajan los dos formatos. Este archivo es el nuevo
    # (_FMT2); el antiguo (_FMT1) queda guardado y main.js lo baja con GET /reporte/<X-Alterno>.
    alterno_id = None
    if key in ('mans', 'pred') and not is_consolidados:
        resp.headers['Content-Disposition'] = f'attachment; filename={_con_sufijo(filename, "_FMT2")}'
        try:
            alt = _formato_fmt1(key, out_df, ctx)
            nombre_fmt1 = _con_sufijo(filename, '_FMT1')
            if key == 'mans':                    # Manual: _FMT1 en .xlsx, como siempre
                sa = io.BytesIO()
                alt.to_excel(sa, index=False, engine=_EXCEL_ENGINE, sheet_name='Hoja1')
                contenido = sa.getvalue()
            else:                                # Predictivo: _FMT1 sigue en .csv
                contenido = alt.to_csv(index=False).encode('utf-8-sig')
                nombre_fmt1 = re.sub(r'\.xlsx$', '.csv', nombre_fmt1)
            alterno_id = _guardar_reporte(contenido, nombre_fmt1)
        except Exception as e:
            print('[export] No se pudo armar el formato _FMT1:', repr(e))
    if alterno_id:
        resp.headers['X-Alterno'] = alterno_id
    # Lo lee main.js para el Resumen de estrategia (.txt): mensajes y operadores reales.
    resp.headers['X-Resumen'] = json.dumps(resumen, ensure_ascii=True)
    # main.js baja el reporte en Excel con este id (GET /reporte/<id>)
    if reporte_id:
        resp.headers['X-Reporte'] = reporte_id
    return resp


@app.route('/resumen', methods=['POST'])
def resumen_estrategia():
    """Mismo calculo que /export pero sin armar el archivo: conteo para el resumen."""
    data = request.json
    with usar_base(data.get('base')):
        prep, err = _preparar_export(data)
    if err: return jsonify({'error': err})
    return jsonify(prep[1])


@app.route('/tenores', methods=['GET'])
def tenores():
    """Plantillas de SMS tal cual, para mostrarlas en el Resumen de estrategia."""
    return jsonify({'cartera_b': TENORES_CARTERA_B, 'activa': TENORES_CARTERA_B_ACTIVA, 'otros': TENORES_OTROS,
                    'campos': CAMPOS_TENOR, 'campos_activa': CAMPOS_SOLO_ACTIVA,
                    'custom_max': TENOR_CUSTOM_MAX,
                    'guardados': _tg_leer()['guardados']})   # TAREA-088


# --- TAREA-095 (Analista 2026-11-26): nombres de los códigos para la línea 🎯 Clientes del resumen -------
_cod_desc_cache = {'v': None}


@app.route('/codigos_desc', methods=['GET'])
def codigos_desc():
    """{codigo: nombre corto} de la tabla resultado (solo lectura), para la línea 🎯 Clientes del
    resumen. Sin BD devuelve {} y el resumen usa los nombres que trae el Dashboard."""
    if _cod_desc_cache['v'] is None and CRM_SISTEMA_AVAILABLE:
        try:
            with _crm_sistema_engine.connect() as c:
                filas = c.execute(text('SELECT codigo, desc_abreviado FROM resultado WHERE eliminado = 0')).fetchall()
            _cod_desc_cache['v'] = {str(cod).strip(): str(d).strip() for cod, d in filas if cod and d}
        except Exception as e:
            print(f'[codigos_desc] sin BD: {e}')
            return jsonify({})
    return jsonify(_cod_desc_cache['v'] or {})


@app.route('/tenores/guardar', methods=['POST'])
def tenores_guardar():
    """TAREA-088. Guarda el tenor propio escrito (mismas reglas que al exportar)."""
    texto, err = validar_tenor_custom((request.get_json(silent=True) or {}).get('texto'))
    if err:
        return jsonify({'error': err}), 400
    with _tg_lock:
        try:
            d = _tg_leer(estricto=True)
        except Exception as e:
            return jsonify({'error': f'No se pudo leer tenores_guardados.json ({e}). No se guardó nada.'}), 500
        if any(t.get('texto') == texto for t in d['guardados']):
            return jsonify({'guardados': d['guardados'], 'aviso': 'Ese tenor ya estaba guardado.'})
        if len(d['guardados']) >= TENORES_GUARDADOS_MAX:
            return jsonify({'error': f'Ya hay {TENORES_GUARDADOS_MAX} tenores guardados. Borra alguno primero.'}), 400
        nid = 1 + max([_tg_id(t) for t in d['guardados'] + d['papelera']] or [0])
        d['guardados'].append({'id': nid, 'texto': texto, 'creado': datetime.now().strftime('%Y-%m-%d %H:%M')})
        try:
            _tg_escribir(d)
        except Exception as e:
            return jsonify({'error': f'No se pudo guardar ({e}).'}), 500
    return jsonify({'guardados': d['guardados'], 'id': nid})


@app.route('/tenores/borrar', methods=['POST'])
def tenores_borrar():
    """TAREA-088. Quita un tenor guardado (lo pasa a la papelera). Pide confirmado=true:
    la doble confirmacion se hace en la pantalla."""
    body = request.get_json(silent=True) or {}
    if body.get('confirmado') is not True:
        return jsonify({'error': 'Falta confirmar el borrado.'}), 400
    try:
        tid = int(body.get('id'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Tenor no válido.'}), 400
    with _tg_lock:
        try:
            d = _tg_leer(estricto=True)
        except Exception as e:
            return jsonify({'error': f'No se pudo leer tenores_guardados.json ({e}). No se borró nada.'}), 500
        quedan = [t for t in d['guardados'] if _tg_id(t) != tid]
        if len(quedan) == len(d['guardados']):
            return jsonify({'error': 'Ese tenor ya no está guardado.', 'guardados': d['guardados']}), 404
        borrado = next(t for t in d['guardados'] if _tg_id(t) == tid)
        d['papelera'].append(dict(borrado, borrado=datetime.now().strftime('%Y-%m-%d %H:%M')))
        d['guardados'] = quedan
        try:
            _tg_escribir(d)
        except Exception as e:
            return jsonify({'error': f'No se pudo borrar ({e}).'}), 500
    return jsonify({'guardados': d['guardados']})


@app.route('/config_sms', methods=['GET'])
def config_sms():
    """TAREA-089. Número por defecto (Asesora_Principal) y asesoras de Cartera_G para main.js / cartera_g.js."""
    return jsonify({'nro_asesora_principal': DEFAULT_GENERAL, 'cartera_g_asesoras': CARTERA_G_ASESORAS, 'error': ASESORAS_SMS_ERROR})


def _estado_bd():
    """TAREA-073. 'personas' = asesoras distintas (Persona_id); 'pares' = filas campaña-asesor de
    campana_gestor (lo que antes se mostraba como «personas»)."""
    pmap = get_persona_map()
    return {'available': bool(CRM_SISTEMA_AVAILABLE and pmap), 'count': len(pmap), 'pares': len(pmap),
            'personas': len(set(pmap.values())), 'error': None if pmap else global_data.get('bd_error')}


@app.route('/persona_status', methods=['GET'])
def persona_status():
    """Estado de la BD Crm_Sistema para la etiqueta de arriba."""
    return jsonify(_estado_bd())


@app.route('/reconectar_bd', methods=['POST'])
def reconectar_bd():
    """Boton «Conectar a la base de datos» (TAREA-073): olvida lo leido, cierra las conexiones
    viejas (pueden haber muerto si se cayo internet) y vuelve a leer campana_gestor y persona."""
    global_data['persona_map'] = None
    global_data['persona_nombres'] = None
    global_data['persona_dni'] = None
    global_data['bd_error'] = None
    if _crm_sistema_engine is not None:
        try:
            _crm_sistema_engine.dispose()
        except Exception as e:
            print("dispose:", e)
    get_persona_nombres()
    get_persona_dni()
    return jsonify(_estado_bd())

if __name__ == '__main__':
    app.run(debug=False, threaded=True, port=5000)