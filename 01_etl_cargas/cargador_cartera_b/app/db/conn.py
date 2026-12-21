import os, json
from functools import lru_cache
from typing import Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import QueuePool

import boto3
from botocore.exceptions import ClientError

def _get_env(name: str, default: Optional[str] = None) -> Optional[str]:
    v = os.getenv(name)
    return v if v not in (None, "", "null", "None") else default

def _build_url_from_secret_dict(secret: dict, engine: str = "mysql+mysqlconnector") -> str:
    # Secret JSON esperado: engine, host, username, password, dbname, port
    host = secret["host"]
    user = secret["username"]
    pwd  = secret["password"]
    db   = secret.get("dbname") or secret.get("database") or ""
    port = secret.get("port", 3306)
    return f"{engine}://{user}:{pwd}@{host}:{port}/{db}"

def _fetch_secret(arn_or_name: str, region: Optional[str]) -> dict:
    sm = boto3.client("secretsmanager", region_name=region) if region else boto3.client("secretsmanager")
    try:
        resp = sm.get_secret_value(SecretId=arn_or_name)
        raw = resp.get("SecretString")
        if not raw:
            raise RuntimeError("SecretString vacío")
        return json.loads(raw)
    except ClientError as e:
        raise RuntimeError(f"No se pudo leer el secret {arn_or_name}: {e}")

def _resolve_url(role: str) -> str:
    """
    role: 'WRITE' | 'READ'
    Prioridad:
      1) DB_<ROLE>_URL
      2) DB_<ROLE>_SECRET_ARN (Secrets Manager JSON → URL)
    """
    engine = _get_env("DB_ENGINE", "mysql+mysqlconnector")
    region = _get_env("AWS_DEFAULT_REGION", None)

    url_env = _get_env(f"DB_{role}_URL")
    if url_env:
        return url_env

    arn = _get_env(f"DB_{role}_SECRET_ARN")
    if arn:
        data = _fetch_secret(arn, region)
        return _build_url_from_secret_dict(data, engine=engine)

    raise RuntimeError(f"No hay configuración para DB_{role}: defina DB_{role}_URL o DB_{role}_SECRET_ARN")

def _mk_engine(url: str) -> Engine:
    # Pool con límites prudentes para Fargate
    connect_timeout = int(_get_env("DB_CONNECT_TIMEOUT", "5"))
    return create_engine(
        url,
        poolclass=QueuePool,
        pool_size=int(_get_env("DB_POOL_SIZE", "3")),
        max_overflow=int(_get_env("DB_MAX_OVERFLOW", "2")),
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"connect_timeout": connect_timeout},
        future=True,
    )

@lru_cache(maxsize=1)
def get_write_engine() -> Engine:
    return _mk_engine(_resolve_url("WRITE"))

@lru_cache(maxsize=1)
def get_read_engine() -> Engine:
    # Si no hay READ, reutiliza WRITE
    try:
        url = _resolve_url("READ")
    except RuntimeError:
        url = _resolve_url("WRITE")
    return _mk_engine(url)
