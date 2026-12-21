# -*- coding: utf-8 -*-
"""
Conexiones. Las credenciales llegan por variables de entorno; nunca por código ni en los registros.
- Base HT (bd_historico, MySQL local de Docker): usuario de carga (HT_USER / HT_PASSWORD).
- bd_crm: SOLO LECTURA. Se leen únicamente DB_HOST, DB_PORT, DB_USER, DB_PASSWORD y DB_NAME del archivo que indique
  CRM_SISTEMA_ENV (el .env de app_modelo_cartera_a, montado de solo lectura). Las demás claves de ese archivo no se usan.
"""
import os
import re
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import create_engine, text

_PROHIBIDAS = re.compile(r"\b(insert|update|delete|drop|create|alter|truncate|replace|grant|revoke|call|load|lock|set|into|outfile|dumpfile|sleep|benchmark|handler)\b", re.I)
_CLAVES_CRM_SISTEMA = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME")


def _req(valores, nombre):
    v = valores.get(nombre)
    if not v:
        raise RuntimeError(f"Falta la variable {nombre}")
    return v


def motor_ht():
    v = os.environ
    url = (f"mysql+pymysql://{quote_plus(_req(v, 'HT_USER'))}:{quote_plus(_req(v, 'HT_PASSWORD'))}@"
           f"{v.get('HT_HOST', 'mysql')}:{v.get('HT_PORT', '3306')}/{v.get('HT_DB', 'bd_historico')}?charset=utf8mb4")
    # Toda sesión empieza con la colación del diseño (D1/D29) y en hora de Lima
    return create_engine(url, pool_pre_ping=True, connect_args={
        "init_command": "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci, time_zone = '-05:00'"})


def _valores_crm_sistema():
    ruta = os.environ.get("CRM_SISTEMA_ENV", "/config/crm_sistema.env")
    if os.path.exists(ruta):
        from dotenv import dotenv_values
        crudo = dotenv_values(ruta)
        return {k: crudo.get(k) for k in _CLAVES_CRM_SISTEMA}
    return {k: os.environ.get(k) for k in _CLAVES_CRM_SISTEMA}


def motor_crm_sistema():
    v = _valores_crm_sistema()
    url = (f"mysql+pymysql://{quote_plus(_req(v, 'DB_USER'))}:{quote_plus(_req(v, 'DB_PASSWORD'))}@{_req(v, 'DB_HOST')}:"
           f"{v.get('DB_PORT') or '3306'}/{v.get('DB_NAME') or 'bd_crm'}?charset=utf8mb4")
    return create_engine(url, pool_pre_ping=True)


def leer_crm_sistema(motor, consulta, params=None):
    """Solo SELECT: rechaza cualquier consulta que no empiece por SELECT o que nombre una orden de escritura."""
    limpia = re.sub(r"--[^\n]*", " ", consulta).strip()
    if not re.match(r"^select\b", limpia, re.I) or _PROHIBIDAS.search(limpia) or ";" in limpia:
        raise PermissionError("Consulta rechazada: la copia desde Crm_Sistema solo lee (SELECT)")
    with motor.connect() as con:
        return pd.read_sql(text(consulta), con, params=params or {}, dtype=object)


def lista_params(prefijo, valores):
    """IN (:p0, :p1, …) con sus parámetros (sin armar SQL con los valores)."""
    nombres = [f"{prefijo}{i}" for i in range(len(valores))]
    return ", ".join(f":{n}" for n in nombres), dict(zip(nombres, valores))
