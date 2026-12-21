# -*- coding: utf-8 -*-
"""
SMS_personalizados.py — arma el CSV de SMS personalizados para subir a Crm_Sistema
(Cartera_id, Campana_id, Documento, Telefono, Speech) a partir del Excel de INBOUND.

Cómo se usa:
  1. Arriba, en CONFIGURACIÓN, elige la cartera, el tenor y el número del asesor.
  2. Dale Run. Te pide la ruta del Excel: arrástralo a la terminal o pega la ruta
     (Enter sin escribir nada abre una ventana para buscarlo).
  3. La campaña ya no se escribe a mano: se usa la campaña ACTIVA de la cartera
     en Crm_Sistema (tabla campana con activo = 1 y eliminado = 0).
  4. El CSV sale en la MISMA carpeta del Excel, con el mismo nombre + "_SMSpersonalizado".
     Ej.: INBOUND EMPRESA(2).xlsx  ->  INBOUND EMPRESA(2)_SMSpersonalizado.csv

También acepta la ruta como argumento (p. ej. desde un .bat):
    python SMS_personalizados.py "C:\\Users\\usuario\\INBOUND EMPRESA(2).xlsx"
"""
import os
import sys
import unicodedata

import pandas as pd
from sqlalchemy import text

from db_config import get_engine

# ==============================================================================
# CONFIGURACIÓN — lo único que se cambia a mano
# ==============================================================================
# Cartera a la que van los SMS (ID de cartera en Crm_Sistema):
#   50 = CARTERA_B - Castigo | 44 = CARTERA_B - Activa | 19 = Cartera_C Masiva | 1 = Cartera_H
CARTERA_SELECCIONADA = 50

# Tenor (mensaje) que quieres enviar hoy: 1, 2, 3 o 4 (ver TENORES más abajo)
OPCION_SELECCIONADA = 4

# Número del asesor que sale en el SMS ({asesor}). Es el mismo para todas las carteras.
# Si lo dejas vacío (""), se usa la columna "Numero Asesor" del Excel, fila por fila.
NUMERO_ASESOR = "900000004"

# Nombre del banco que sale en el SMS ({banco}) según la cartera.
# Para usar otra cartera, agrégala aquí con su ID y el nombre del banco.
BANCO_POR_CARTERA = {
    50: "CARTERA_B",       # CARTERA_B - Castigo
    44: "CARTERA_B",       # CARTERA_B - Activa
    19: "Cartera_R",  # Cartera_C Masiva
    1: "Cartera_H",    # Cartera_H
}

# Tenores. Puedes usar {nombre} (primer nombre del cliente), {banco} y {asesor}.
TENORES = {
    # 1: Enfoque personalizado y de revisión de caso
    1: "{nombre}, {banco} reviso tu caso y tiene un descuento ampliado para ti hasta cierre de mes, luego perderas el beneficio. Escribenos ya: {asesor}",
    # 2: Enfoque de confirmación y aprobación directa
    2: "{nombre}, tu descuento {banco} fue aprobado por cierre de mes. Aprovecha hoy, el proximo mes se borrara este beneficio. Escribenos: {asesor}",
    # 3: Alerta de revaluación de propuesta
    3: "{banco}: {nombre}, ultima oportunidad hoy para mantener la evaluacion de tu propuesta de pago. Comunicate urgente al {asesor}",
    # 4: Recordatorio para regularizar (no usa el nombre)
    4: "{banco}: Aún puedes regularizar tu deuda. Hazlo hoy y evita recargos. Escribenos al {asesor}.",
}

# Lo que se agrega al nombre del Excel para el archivo de salida
SUFIJO_SALIDA = "_SMSpersonalizado"
# ==============================================================================

EXTENSIONES_EXCEL = (".xlsx", ".xlsm", ".xls")

SQL_CAMPANAS_ACTIVAS = text("""
    SELECT ca.idCampana, ca.nombre AS campana, c.nombre AS cartera, ca.fecha_inicio
    FROM campana ca
    INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
    WHERE ca.Cartera_id = :cartera
      AND ca.activo = 1
      AND ca.eliminado = 0
    ORDER BY ca.fecha_inicio DESC, ca.idCampana DESC
""")


class ErrorSMS(Exception):
    """Error con un mensaje claro para el usuario (se muestra sin traceback)."""


def texto_limpio(valor):
    """Texto sin espacios a los lados; '' si la celda está vacía (NaN / None)."""
    if valor is None:
        return ""
    t = str(valor).strip()
    return "" if t.lower() in ("nan", "none") else t


# ------------------------------------------------------------------------------
# 1. Configuración
# ------------------------------------------------------------------------------
def validar_configuracion():
    """Revisa la CONFIGURACIÓN y devuelve (cartera_id, banco, opcion, asesor_fijo)."""
    try:
        cartera_id = int(str(CARTERA_SELECCIONADA).strip())
    except ValueError:
        raise ErrorSMS(f"CARTERA_SELECCIONADA = {CARTERA_SELECCIONADA!r} no es un ID de cartera.")
    if cartera_id not in BANCO_POR_CARTERA:
        disponibles = ", ".join(str(c) for c in BANCO_POR_CARTERA)
        raise ErrorSMS(f"La cartera {cartera_id} no está en BANCO_POR_CARTERA (hay: {disponibles}). "
                       f"Agrégala arriba con el nombre del banco que sale en el SMS.")
    try:
        opcion = int(str(OPCION_SELECCIONADA).strip())
    except ValueError:
        opcion = None
    if opcion not in TENORES:
        disponibles = ", ".join(str(t) for t in TENORES)
        raise ErrorSMS(f"OPCION_SELECCIONADA = {OPCION_SELECCIONADA!r} no existe. Usa una de: {disponibles}.")
    return cartera_id, BANCO_POR_CARTERA[cartera_id], opcion, texto_limpio(NUMERO_ASESOR)


# ------------------------------------------------------------------------------
# 2. Campaña activa (BD Crm_Sistema)
# ------------------------------------------------------------------------------
def obtener_campana_activa(cartera_id):
    """Campaña ACTIVA de la cartera en Crm_Sistema. Si hay más de una, pregunta cuál usar."""
    engine = None
    try:
        engine = get_engine(pool_pre_ping=True)
        with engine.connect() as conn:
            df = pd.read_sql(SQL_CAMPANAS_ACTIVAS, conn, params={"cartera": cartera_id})
    except Exception as e:
        detalle = getattr(e, "orig", None) or e
        raise ErrorSMS(f"No se pudo consultar la campaña activa en la BD de Crm_Sistema: {detalle}")
    finally:
        if engine is not None:
            engine.dispose()

    if df.empty:
        raise ErrorSMS(f"La cartera {cartera_id} no tiene ninguna campaña activa en Crm_Sistema "
                       f"(activo = 1 y eliminado = 0). Revísalo en Crm_Sistema antes de enviar.")
    if len(df) == 1:
        return df.iloc[0]

    # Más de una activa (suele pasar en el cambio de mes): que elija quien corre el script.
    print(f"\n   OJO: la cartera {cartera_id} tiene {len(df)} campañas activas en Crm_Sistema:")
    for i, fila in enumerate(df.itertuples(index=False), start=1):
        inicio = pd.to_datetime(fila.fecha_inicio, errors="coerce")
        inicio = inicio.strftime("%d/%m/%Y") if pd.notna(inicio) else "sin fecha"
        extra = "   <- la más reciente" if i == 1 else ""
        print(f"     [{i}] Campaña {int(fila.idCampana)} - {fila.campana} (inicio {inicio}){extra}")
    ids = [int(x) for x in df["idCampana"]]
    while True:
        r = input("   ¿Cuál uso? Escribe el número de la lista o el ID de la campaña (Enter = 1): ").strip()
        if not r:
            return df.iloc[0]
        if r.isdigit() and 1 <= int(r) <= len(df):
            return df.iloc[int(r) - 1]
        if r.isdigit() and int(r) in ids:
            return df.iloc[ids.index(int(r))]
        print("   Opción no válida.")


# ------------------------------------------------------------------------------
# 3. Ruta del Excel (se pide al ejecutar) y ruta de salida
# ------------------------------------------------------------------------------
def limpiar_ruta(texto):
    """Quita lo que agrega la terminal al arrastrar o pegar una ruta: comillas, '& ' y espacios."""
    r = (texto or "").strip()
    if r.startswith("& "):
        r = r[2:].strip()
    return r.strip('"').strip("'").strip()


def elegir_con_ventana():
    """Abre una ventana para buscar el Excel. Devuelve '' si se cancela o no se puede abrir."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        raiz = tk.Tk()
        raiz.withdraw()
        raiz.attributes("-topmost", True)  # que no quede escondida detrás de VS Code
        ruta = filedialog.askopenfilename(
            parent=raiz,
            title="Elige el Excel para los SMS personalizados",
            initialdir=os.path.join(os.path.expanduser("~"), "Downloads"),
            filetypes=[("Excel", "*.xlsx *.xlsm *.xls"), ("Todos los archivos", "*.*")],
        )
        raiz.destroy()
    except Exception:
        print("   No se pudo abrir la ventana; pega la ruta del archivo.")
        return ""
    if not ruta:
        print("   No elegiste ningún archivo.")
        return ""
    return os.path.normpath(ruta)


def pedir_ruta_entrada():
    """Ruta del Excel: la del argumento del comando (si la hay) o se pide al ejecutar."""
    candidata = limpiar_ruta(" ".join(sys.argv[1:])) or None
    while True:
        if candidata is None:
            entrada = input("\nArrastra aquí el Excel (o pega su ruta) y presiona Enter.\n"
                            "Enter sin escribir nada = buscarlo en una ventana: ")
            candidata = limpiar_ruta(entrada) or elegir_con_ventana()
            if not candidata:
                candidata = None
                continue
        if not os.path.isfile(candidata):
            print(f"   [ERROR] No encuentro el archivo: {candidata}")
        elif not candidata.lower().endswith(EXTENSIONES_EXCEL):
            print(f"   [ERROR] Tiene que ser un Excel ({', '.join(EXTENSIONES_EXCEL)}): {candidata}")
        else:
            return os.path.abspath(candidata)
        candidata = None


def ruta_de_salida(ruta_entrada):
    """Misma carpeta y mismo nombre del Excel + SUFIJO_SALIDA, en .csv."""
    carpeta, archivo = os.path.split(ruta_entrada)
    return os.path.join(carpeta, os.path.splitext(archivo)[0] + SUFIJO_SALIDA + ".csv")


# ------------------------------------------------------------------------------
# 4. Armado de los SMS
# ------------------------------------------------------------------------------
def _normalizar(nombre):
    """'Número  Asesor' -> 'numeroasesor' (sin tildes, espacios ni mayúsculas)."""
    s = unicodedata.normalize("NFKD", str(nombre)).encode("ascii", "ignore").decode("ascii")
    return "".join(s.lower().split())


def buscar_columna(df, *nombres):
    """Columna del Excel que coincide con el primero de los nombres que exista."""
    columnas = {}
    for c in df.columns:
        columnas.setdefault(_normalizar(c), c)
    for n in nombres:
        if _normalizar(n) in columnas:
            return columnas[_normalizar(n)]
    return None


def primer_nombre(valor):
    """'ANALISTA_C CARLOS PEREZ' -> 'Analista_C'. Si la celda está vacía: 'Cliente'."""
    nombre_completo = texto_limpio(valor).title()
    return nombre_completo.split()[0] if nombre_completo else "Cliente"


def obtener_speech(nombre, asesor, opcion, banco):
    return TENORES[opcion].format(nombre=nombre, banco=banco, asesor=asesor)


def construir_sms(df, cartera_id, campana_id, banco, opcion, asesor_fijo):
    """DataFrame final con las columnas que espera Crm_Sistema."""
    col_doc = buscar_columna(df, "DOCUMENTO", "DNI") or df.columns[0]
    col_tel = next((c for c in df.columns if "tel" in str(c).lower()), None)
    col_nombre = buscar_columna(df, "NOMBRE")
    col_asesor = buscar_columna(df, "Numero Asesor")
    columnas_excel = ", ".join(str(c) for c in df.columns)

    if "{nombre}" in TENORES[opcion] and col_nombre is None:
        raise ErrorSMS(f"El tenor {opcion} usa el nombre y el Excel no tiene la columna 'NOMBRE'. "
                       f"Columnas del Excel: {columnas_excel}")
    if not asesor_fijo and col_asesor is None:
        raise ErrorSMS("NUMERO_ASESOR está vacío y el Excel no tiene la columna 'Numero Asesor'. "
                       f"Pon el número arriba en NUMERO_ASESOR. Columnas del Excel: {columnas_excel}")

    if col_nombre is not None:
        nombres = df[col_nombre].map(primer_nombre)
    else:
        nombres = pd.Series("Cliente", index=df.index)
    if asesor_fijo:
        asesores = pd.Series(asesor_fijo, index=df.index)
    else:
        asesores = df[col_asesor].map(texto_limpio)

    salida = pd.DataFrame(index=df.index)
    salida["Cartera_id"] = cartera_id
    salida["Campana_id"] = campana_id
    salida["Documento"] = df[col_doc]
    salida["Telefono"] = df[col_tel] if col_tel is not None else ""
    salida["Speech"] = [obtener_speech(n, a, opcion, banco) for n, a in zip(nombres, asesores)]

    print(f"   Columnas usadas -> Documento: '{col_doc}' | Teléfono: '{col_tel}' | "
          f"Nombre: '{col_nombre}' | Asesor: {repr(asesor_fijo) + ' (NUMERO_ASESOR)' if asesor_fijo else repr(col_asesor)}")
    if col_tel is None:
        print("   OJO: no encontré una columna de teléfono; 'Telefono' sale vacío.")
    sin_asesor = int((asesores == "").sum())
    if sin_asesor:
        print(f"   OJO: {sin_asesor:,} fila(s) sin 'Numero Asesor' en el Excel: su SMS sale sin número.")
    return salida


def guardar_csv(df, ruta):
    if os.path.exists(ruta):
        print(f"   (Ya existía {os.path.basename(ruta)}: se reemplaza.)")
    while True:
        try:
            df.to_csv(ruta, index=False, encoding="utf-8-sig")
            return
        except PermissionError:
            r = input(f"\n   [!] No se puede escribir {os.path.basename(ruta)}: parece que está abierto (¿en Excel?).\n"
                      "       Ciérralo y presiona Enter para reintentar, o escribe N para cancelar: ")
            if r.strip().lower() == "n":
                raise ErrorSMS("Cancelado: no se guardó el archivo de salida.")


# ------------------------------------------------------------------------------
def main():
    cartera_id, banco, opcion, asesor_fijo = validar_configuracion()

    print("=" * 60)
    print(" SMS PERSONALIZADOS")
    print("=" * 60)
    print(f" Cartera : {cartera_id}  (banco en el SMS: {banco})")
    print(f" Tenor   : {opcion}  ->  {TENORES[opcion]}")
    print(f" Asesor  : {asesor_fijo or 'columna Numero Asesor del Excel (NUMERO_ASESOR está vacío)'}")
    print("=" * 60)

    print(f"\nBuscando la campaña activa de la cartera {cartera_id} en Crm_Sistema...")
    campana = obtener_campana_activa(cartera_id)
    campana_id = int(campana["idCampana"])
    print(f"   Campaña activa: {campana_id} - {campana['campana']}  ({campana['cartera']})")

    ruta_entrada = pedir_ruta_entrada()
    ruta_salida = ruta_de_salida(ruta_entrada)

    print(f"\nProcesando {os.path.basename(ruta_entrada)}...")
    # Todo como texto para no perder ceros a la izquierda (DNI, teléfonos)
    df = pd.read_excel(ruta_entrada, dtype=str)
    if df.empty:
        raise ErrorSMS(f"El Excel no tiene filas: {ruta_entrada}")

    df_formato = construir_sms(df, cartera_id, campana_id, banco, opcion, asesor_fijo)
    guardar_csv(df_formato, ruta_salida)

    print("\n" + "=" * 60)
    print("¡PROCESO COMPLETADO CON ÉXITO!")
    print(f"Cartera: {cartera_id} - {campana['cartera']} (banco en el SMS: {banco})")
    print(f"Campaña activa: {campana_id} - {campana['campana']}")
    print(f"Mensaje utilizado: Opción {opcion}")
    print(f"Filas: {len(df_formato):,}")
    print(f"Archivo guardado en: {ruta_salida}")
    print(f"Ejemplo: {df_formato['Speech'].iloc[0]}")
    print("=" * 60)


def pausa_final():
    """Si se abrió con doble clic, que la ventana no se cierre antes de leer el resultado."""
    if os.environ.get("TERM_PROGRAM") != "vscode" and sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\nPresiona Enter para cerrar...")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    codigo = 0
    try:
        main()
    except ErrorSMS as e:
        print(f"\n[ERROR] {e}")
        codigo = 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.")
        codigo = 1
    except Exception as e:
        print(f"\n[ERROR] Ocurrió un inconveniente inesperado: {type(e).__name__}: {e}")
        codigo = 1
    pausa_final()
    sys.exit(codigo)
