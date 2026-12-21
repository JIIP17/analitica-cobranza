# -*- coding: utf-8 -*-
"""Conexión de solo lectura a bd_crm. Las credenciales llegan por variables de entorno (--env-file); nunca por código."""
import os
import re

from urllib.parse import quote_plus

import pandas as pd

_PROHIBIDAS = re.compile(r"\b(insert|update|delete|drop|create|alter|truncate|replace|grant|revoke|call|load|lock)\b", re.I)


def _req(nombre):
    v = os.getenv(nombre)
    if not v:
        raise RuntimeError(f"Falta la variable de entorno {nombre} (revisa el archivo .env)")
    return v


def motor_lectura():
    from sqlalchemy import create_engine
    url = (f"mysql+pymysql://{quote_plus(_req('DB_USER'))}:{quote_plus(_req('DB_PASSWORD'))}@{_req('DB_HOST')}:"
           f"{os.getenv('DB_PORT', '3306')}/{os.getenv('DB_NAME', 'bd_crm')}?charset=utf8mb4")
    return create_engine(url, pool_pre_ping=True)


def leer_sql(motor, consulta, params=None):
    """Solo SELECT: rechaza cualquier consulta que no empiece por SELECT/WITH o que nombre una orden de escritura."""
    limpia = re.sub(r"--[^\n]*", " ", consulta).strip()
    if not re.match(r"^(select|with)\b", limpia, re.I) or _PROHIBIDAS.search(limpia) or ";" in limpia.rstrip(";"):
        raise PermissionError("Consulta rechazada: este proceso solo lee (SELECT)")
    from sqlalchemy import text
    with motor.connect() as con:
        return pd.read_sql(text(consulta), con, params=params or {}, dtype=str)
