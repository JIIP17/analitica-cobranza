"""
Módulo central de configuración y conexión a bases de datos EMPRESA / Crm_Sistema.
Carga credenciales desde el archivo `.env` de forma segura.
"""
import os
from pathlib import Path
from urllib.parse import quote_plus
from dotenv import load_dotenv
from sqlalchemy import create_engine
import pymysql

# Ruta al archivo .env en la misma carpeta que este script
_ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(_ENV_PATH)


def _req(nombre: str) -> str:
    """Obtiene una variable requerida del entorno o lanza un error explícito."""
    v = os.getenv(nombre)
    if not v:
        raise RuntimeError(
            f"❌ Falta la variable requerida '{nombre}' en el archivo de entorno ({_ENV_PATH}).\n"
            f"Por favor crea el archivo `.env` copiando `.env.example` y completando tus credenciales."
        )
    return v


def get_db_url(db_name: str = None, charset: str = None) -> str:
    """
    Construye la URL de conexión SQLAlchemy para MySQL/PyMySQL.
    Escapa usuario y contraseña de forma segura con quote_plus.
    """
    user = quote_plus(_req("DB_USER"))
    password = quote_plus(_req("DB_PASSWORD"))
    host = _req("DB_HOST")
    port = os.getenv("DB_PORT", "3306")
    database = db_name or os.getenv("DB_NAME", "bd_crm")

    url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
    if charset:
        url += f"?charset={charset}"
    return url


def get_engine(db_name: str = None, charset: str = None, **kwargs):
    """Retorna una instancia de SQLAlchemy Engine lista para usar."""
    return create_engine(get_db_url(db_name, charset), **kwargs)


def get_engine_cartera_g(charset: str = None, **kwargs):
    """Retorna una instancia de SQLAlchemy Engine para la base de datos Cartera_G."""
    db_cartera_g = os.getenv("DB_NAME_CARTERA_G", "bd_cartera_g")
    return get_engine(db_name=db_cartera_g, charset=charset, **kwargs)


def get_connection(db_name: str = None, charset: str = None, **extra_kwargs):
    """Retorna una conexión directa de PyMySQL."""
    user = _req("DB_USER")
    password = _req("DB_PASSWORD")
    host = _req("DB_HOST")
    port = int(os.getenv("DB_PORT", "3306"))
    database = db_name or os.getenv("DB_NAME", "bd_crm")

    conn_args = {
        "host": host,
        "user": user,
        "password": password,
        "database": database,
        "port": port,
    }
    if charset:
        conn_args["charset"] = charset
    conn_args.update(extra_kwargs)

    return pymysql.connect(**conn_args)

def get_data_root() -> str:
    root = os.environ.get("EMPRESA_DATA_ROOT")
    if not root:
        raise RuntimeError(
            "Falta EMPRESA_DATA_ROOT. Créalo en el .env junto a los scripts. "
            "Ver CONTEXTO_Equipo.md."
        )
    return root
