"""
Módulo central de configuración y conexión a bases de datos EMPRESA / Crm_Sistema.
Carga credenciales desde el archivo `.env` de forma segura.
"""
import os
from pathlib import Path
from urllib.parse import quote_plus
from dotenv import load_dotenv, dotenv_values
from sqlalchemy import create_engine
import pymysql

# Ruta al archivo .env en la misma carpeta que este script
_ENV_PATH = Path(__file__).resolve().parent / ".env"
# TAREA-077 ronda 2 (Analista 2026-11-06): el .env de ESTA carpeta manda sobre las variables de Windows. En la PC de Analista
# hay un EMPRESA_DATA_ROOT puesto con setx para su propia version; antes el .env era solo respaldo (load_dotenv sin
# override) y la version del equipo buscaba las carteras en la carpeta de Analista. Ahora:
#   - lo que dice este .env le gana a cualquier variable ya definida (override=True);
#   - las rutas EMPRESA_DATA_ROOT y EMPRESA_DIR_* SOLO salen de este .env: si no estan en el (o estan comentadas),
#     se ignora la de Windows (EMPRESA_DATA_ROOT cae en RUTA_DATOS, C:\EMPRESA_EQUIPO).
# Para pruebas, la ruta se pone en el .env de la copia de prueba (no con set/setx).
load_dotenv(_ENV_PATH, override=True)
_EN_ENV = {k.upper() for k in (dotenv_values(_ENV_PATH) if _ENV_PATH.is_file() else {})}
for _var in [k for k in os.environ if k.upper() == "EMPRESA_DATA_ROOT" or k.upper().startswith("EMPRESA_DIR_")]:
    if _var.upper() not in _EN_ENV:
        del os.environ[_var]


def _req(nombre: str) -> str:
    """Obtiene una variable requerida del entorno o lanza un error explícito."""
    v = os.getenv(nombre)
    if not v:
        raise RuntimeError(
            f"❌ Falta la variable requerida '{nombre}' en el archivo de entorno ({_ENV_PATH}).\n"
            f"Por favor crea el archivo `.env` copiando `.env.example` y completando tus credenciales."
        )
    return v


def _var(nombre: str, perfil: str = None, requerida: bool = True, defecto: str = None):
    """
    Lee una variable del .env. Con perfil (ej. "CARTERA_G") busca primero
    NOMBRE_PERFIL (DB_USER_CARTERA_G) y si no existe usa la general (DB_USER).
    Asi una BD en el mismo endpoint puede usar las mismas credenciales o unas propias.
    """
    if perfil:
        v = os.getenv(f"{nombre}_{perfil}")
        if v:
            return v
    if requerida:
        return _req(nombre)
    return os.getenv(nombre, defecto)


def get_db_url(db_name: str = None, charset: str = None, perfil: str = None) -> str:
    """
    Construye la URL de conexión SQLAlchemy para MySQL/PyMySQL.
    Escapa usuario y contraseña de forma segura con quote_plus.
    """
    user = quote_plus(_var("DB_USER", perfil))
    password = quote_plus(_var("DB_PASSWORD", perfil))
    host = _var("DB_HOST", perfil)
    port = _var("DB_PORT", perfil, requerida=False, defecto="3306")
    database = db_name or os.getenv("DB_NAME", "bd_crm")

    url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
    if charset:
        url += f"?charset={charset}"
    return url


def get_engine(db_name: str = None, charset: str = None, perfil: str = None, **kwargs):
    """Retorna una instancia de SQLAlchemy Engine lista para usar."""
    return create_engine(get_db_url(db_name, charset, perfil), **kwargs)


def get_engine_cartera_g(charset: str = None, **kwargs):
    """
    Engine para la BD de Cartera_G (mismo endpoint, otra BD).
    Nombre de la BD: DB_NAME_CARTERA_G (por defecto bd_cartera_g).
    Credenciales: DB_USER_CARTERA_G / DB_PASSWORD_CARTERA_G / DB_HOST_CARTERA_G / DB_PORT_CARTERA_G
    si existen en el .env; si no, usa las generales DB_USER / DB_PASSWORD / DB_HOST / DB_PORT.
    """
    db_cartera_g = os.getenv("DB_NAME_CARTERA_G", "bd_cartera_g")
    return get_engine(db_name=db_cartera_g, charset=charset, perfil="CARTERA_G", **kwargs)


def get_connection(db_name: str = None, charset: str = None, perfil: str = None, **extra_kwargs):
    """Retorna una conexión directa de PyMySQL."""
    user = _var("DB_USER", perfil)
    password = _var("DB_PASSWORD", perfil)
    host = _var("DB_HOST", perfil)
    port = int(_var("DB_PORT", perfil, requerida=False, defecto="3306"))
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

# Carpeta raiz donde se guardan los resultados de cada cartera
# (ahi estan CARTERA_C\, CARTERA_B\, CARTERA_H\, etc. con sus carpetas ESTRATEGIA_DIARIA).
#
# OneDrive: cada PC tiene su propia ruta, asi que se define en el .env de cada
# uno con EMPRESA_DATA_ROOT. Se pueden usar variables de Windows, por ejemplo:
#     EMPRESA_DATA_ROOT=%OneDriveCommercial%\ACTIVO
# (%OneDriveCommercial% = la carpeta "OneDrive - <Empresa>" del usuario).
# Si el .env no la trae, se usa RUTA_DATOS (la ruta local de siempre).
RUTA_DATOS = r"C:\EMPRESA_EQUIPO"   # TAREA-075: carpeta propia del equipo (la arma INSTALAR.bat)


def _expandir(ruta: str) -> str:
    """%VAR%, ${VAR} y ~ -> ruta real; sin comillas ni espacios sobrantes."""
    return os.path.normpath(os.path.expanduser(os.path.expandvars(ruta.strip().strip('"'))))


def get_data_root() -> str:
    """Carpeta raiz de datos: EMPRESA_DATA_ROOT del .env (OneDrive) o RUTA_DATOS."""
    origen = "EMPRESA_DATA_ROOT del .env" if os.getenv("EMPRESA_DATA_ROOT", "").strip() else "RUTA_DATOS de db_config.py"
    root = _expandir(os.getenv("EMPRESA_DATA_ROOT", "").strip() or RUTA_DATOS)
    if "%" in root or "${" in root:
        raise RuntimeError(
            f"La ruta de datos usa una variable que no existe en esta PC: '{root}'. "
            f"Revisa {origen}."
        )
    if not os.path.isdir(root):
        raise RuntimeError(
            f"No existe la carpeta de datos '{root}' ({origen}).\n"
            f"Si esta en OneDrive, revisa que este sincronizada en esta PC, o pon la ruta "
            f"correcta en EMPRESA_DATA_ROOT dentro del .env."
        )
    return root
