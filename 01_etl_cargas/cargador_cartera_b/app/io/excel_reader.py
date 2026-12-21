import io, os
import pandas as pd
from app.core.errors import ExcelFileNotFound, ExcelDecryptError, ExcelOpenError

def _read_plain(path: str):
    if not os.path.isfile(path):
        raise ExcelFileNotFound(f"No existe el archivo: {path}")
    try:
        return pd.ExcelFile(path)  # .xlsx (openpyxl) y .xls (xlrd) si está instalado
    except Exception as e:
        raise ExcelOpenError(f"No se pudo abrir el archivo (intento sin contraseña): {e}") from e

def _read_encrypted(path: str, password: str):
    if not os.path.isfile(path):
        raise ExcelFileNotFound(f"No existe el archivo: {path}")
    try:
        import msoffcrypto
    except Exception as e:
        raise ExcelOpenError("Falta dependencia para desencriptar: msoffcrypto-tool") from e

    decrypted = io.BytesIO()
    try:
        with open(path, "rb") as f:
            office = msoffcrypto.OfficeFile(f)
            office.load_key(password=password)
            office.decrypt(decrypted)
        decrypted.seek(0)
        return pd.ExcelFile(decrypted)
    except Exception as e:
        raise ExcelDecryptError("La contraseña es incorrecta o el archivo no pudo desencriptarse.") from e

def _render_pattern(pattern: str) -> str:
    from datetime import datetime
    today = datetime.utcnow()
    return (
        pattern.replace("{YYYY}", today.strftime("%Y"))
               .replace("{MM}", today.strftime("%m"))
               .replace("{DD}", today.strftime("%d"))
    )

def resolve_password(step_password: str | None, pattern_from_env: str | None) -> str | None:
    """
    Prioridad:
      1) EXCEL_PASSWORD (env / Secret)
      2) STEP_INPUT.config.password (step_password)
      3) EXCEL_PASSWORD_PATTERN (env, con placeholders)
      4) None
    """
    env_pwd = os.getenv("EXCEL_PASSWORD")
    if env_pwd:
        return env_pwd
    if step_password:
        return step_password
    if pattern_from_env:
        try:
            return _render_pattern(pattern_from_env)
        except Exception:
            pass
    return None

def open_excel(path: str, step_password: str | None = None, env_password_pattern: str | None = None, allow_empty: bool = True):
    """
    Devuelve un pandas.ExcelFile listo para leer hojas.
    Orden de intentos:
      - sin password (si allow_empty=True)
      - password resuelta por resolve_password(...)
      - sin password como último intento si no hubo password
    """
    last_error = None

    if allow_empty:
        try:
            return _read_plain(path)
        except Exception as e:
            last_error = e  # seguimos

    pwd = resolve_password(step_password, env_password_pattern)
    if pwd:
        try:
            return _read_encrypted(path, pwd)
        except Exception as e:
            last_error = e  # se conserva: si la clave falla, este es el error que importa

    if isinstance(last_error, ExcelFileNotFound):
        raise last_error
    if isinstance(last_error, ExcelDecryptError):
        raise last_error
    raise ExcelOpenError(f"No se pudo abrir el Excel: {last_error}")
