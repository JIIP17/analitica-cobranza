"""
Dashboard del predictivo: lee los reportes del marcador y los cruza con bd_crm.

Reglas de negocio: docs\\Scripts\\reviews\\ANALISIS-003.md §3 (respuestas de Analista, 2026-09-24).

- Todo sale de cada archivo: campaña (CAMPANA_ID), ventana (min/max de Fecha) y asesor (Agente).
- Una fila del archivo = un teléfono con el resultado de su ÚLTIMO intento; Intento = veces marcado.
- Base de los porcentajes = clientes que el predictivo tocó (A1). Intentos por DNI, no por teléfono (A2).
- Solo cuenta lo que generó el propio predictivo (A4): la gestión que registró el asesor que atendió
  una llamada "Contestada", en ese mismo teléfono y DNI, cerca de la hora de la llamada.
- Gestiones únicas reales, sin duplicar por obligación (A5).

Este módulo no escribe nada en la base: solo SELECT con el usuario de solo lectura.
"""
import io
import os
import sys
import time
import unicodedata
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import bindparam, text

# db_config vive en la carpeta Scripts (la carpeta padre de esta); sin rutas fijas (TAREA-023)
_CARPETA_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _CARPETA_SCRIPTS not in sys.path:
    sys.path.insert(0, _CARPETA_SCRIPTS)
from db_config import get_engine  # noqa: E402

# ─────────────────────────────────────────────
# CONFIGURACIÓN (ANALISIS-003 §3)
# ─────────────────────────────────────────────
# Analista, 2026-09-24: "CD: 1111-1124, CPP: 1111-1119 y PP: 1111-1116". 1118 es CD (ya se tipificó
# como contacto directo) y entra en CPP. 1130 no es CD. Mismas reglas que el Power BI.
CODIGOS = {
    "CD":   list(range(1111, 1125)),   # 1111–1124
    "CPP":  list(range(1111, 1120)),   # 1111–1119
    "PP":   list(range(1111, 1117)),   # 1111–1116
    "Nego": [1117],
}
CODIGOS_PAGO = [1111, 1112]  # Bloque C: el pago se busca el mismo día de la gestión 1111/1112
# Analista, 2026-09-25: en CARTERA_B Activa (cartera 44) el 1113 es "Pago confirmado por cliente" y esa cartera no
# registra pagos en la BD: ahí Nro Pagos cuenta a los clientes con 1111–1113 en la gestión del predictivo
# (en la práctica solo 1113), sin monto. En las demás carteras el 1113 sigue siendo "Cuenta refinanciada".
PAGO_POR_CODIGO = {44: [1111, 1112, 1113]}   # cartera → códigos que ya cuentan como pago (sin monto)
MINUTOS_ANTES = 10           # la gestión puede quedar hasta 10 min antes de la hora de la llamada…
MINUTOS_DESPUES = 60         # …y hasta 60 min después. Calibrar con "diagnostico" (desfase real).
TC_DOLAR = 3.5               # 20-empresa-datos.md: convención EMPRESA para solarizar
LOTE = 1000                  # valores por consulta IN (...)

# Catálogo: OTROS\Código de Tipificación Prejudicial 2019 V 3.0.2.xlsx, hoja "Codigos de Tipificación"
TIPIFICACIONES = {
    1111: "Cancelo deuda", 1112: "Pago realizado", 1113: "Cuenta refinanciada",
    1114: "Recordatorio de pago", 1115: "Compromiso de pago", 1116: "Posible pago",
    1117: "En negociación", 1118: "Dificultad de pago", 1119: "Compromiso de asistencia",
    1120: "Renuente", 1121: "Insolvente", 1122: "Reclamo/Descargo",
    1123: "Contacto sin compromiso", 1124: "Define horario", 1125: "Mensaje a cónyuge",
    1126: "Mensaje a familiar", 1127: "Mensaje a terceros", 1128: "Fallecido",
    1129: "Bajo puerta - Confirmado", 1130: "Bajo puerta - Sin confirmar", 1131: "Cortan la llamada",
    1132: "No contestan", 1133: "Teléfono apagado", 1134: "Sin contacto", 1135: "Mudado",
    1136: "Dirección equivocada", 1137: "Zona peligrosa", 1138: "Fds/Ne", 1139: "Nro. no pertenece",
    1140: "Fuera de zona", 1141: "Dirección no existe", 1142: "Recepcionar correo",
    1143: "Enviar correo", 1144: "Correo masivo", 1145: "Correo no pertenece",
    1146: "Correo incorrecto", 1147: "Recepcionar WhatsApp", 1148: "Enviar WhatsApp",
    1149: "WhatsApp masivo", 1150: "Enviar SMS", 1151: "SMS masivo", 1152: "IVR contestado",
    1153: "IVR no contestado", 1154: "IVR sin contacto", 1155: "Se encontraron resultados",
    1156: "No se encontraron resultados", 1157: "Sin gestión",
}
# Nombres que cambian según la cartera (Analista, 2026-09-25). Solo cambia el nombre que se muestra.
TIPIFICACIONES_CARTERA = {44: {1113: "Pago confirmado por cliente"}}

# Estado del marcador → clave corta. Prioridad para el "mejor resultado" de un cliente.
_ESTADOS = {"contestada": "C", "abandonada": "A", "no responde": "N",
            "buzon de voz": "B", "llamada fallida": "F"}
_PRIORIDAD = {"C": 6, "A": 5, "N": 4, "B": 3, "F": 2, "O": 1, "": 0}

# Nombre normalizado de columna → nombre que usa este módulo
_COLUMNAS = {
    "telefono": "Telefono", "estado": "Estado", "anexo": "Anexo", "agente": "Agente",
    "fecha": "Fecha", "duracion": "Duracion", "intento": "Intento", "documento": "Documento",
    "doc": "Documento", "cliente": "Cliente", "idtelefono": "idTelefono", "campana_id": "CAMPANA_ID",
}
_OBLIGATORIAS = ["Telefono", "Estado", "Agente", "Fecha", "Intento", "Documento", "idTelefono", "CAMPANA_ID"]


# ─────────────────────────────────────────────
# CONSULTAS (solo lectura, con parámetros enlazados)
# ─────────────────────────────────────────────
SQL_CAMPANAS = text("""
    SELECT c.idCampana, c.nombre AS campana, c.Cartera_id, ca.nombre AS cartera
    FROM campana c
    LEFT JOIN cartera ca ON ca.idCartera = c.Cartera_id
    WHERE c.idCampana IN :valores
""").bindparams(bindparam("valores", expanding=True))

SQL_GESTIONES = text("""
    SELECT g.idGestion, g.Telefono_id, d.documento, r.Codigo,
           g.fecha_gestion, g.hora_inicio, g.Gestor_id, g.tipogestion_id
    FROM gestion g
    INNER JOIN resultado r ON r.idResultado = g.Resultado_id
    INNER JOIN deudor d    ON d.idDeudor    = g.Deudor_id
    WHERE g.eliminado = 0
      AND g.Campana_id = :campana
      AND g.fecha_gestion BETWEEN :desde AND :hasta
      AND g.Telefono_id IN :valores
""").bindparams(bindparam("valores", expanding=True))

SQL_NEGOCIACIONES = text("""
    SELECT d.documento, n.MontoNegociacion, n.fecha_registro
    FROM negociacion n
    INNER JOIN deudor d ON d.idDeudor = n.Deudor_id
    WHERE n.eliminado = 0
      AND n.Campana_id = :campana
      AND DATE(n.fecha_registro) BETWEEN :desde AND :hasta
      AND d.documento IN :valores
""").bindparams(bindparam("valores", expanding=True))

SQL_PAGOS = text("""
    SELECT p.idPago, d.documento, p.monto, p.moneda, p.fecha_pago
    FROM pago p
    INNER JOIN deudor d ON d.idDeudor = p.Deudor_id
    WHERE p.eliminado = 0
      AND p.Campana_id = :campana
      AND DATE(p.fecha_pago) BETWEEN :desde AND :hasta
      AND d.documento IN :valores
""").bindparams(bindparam("valores", expanding=True))


_MOTOR = None


def _motor():
    """Un solo motor para toda la app (pool con ping: se recupera si la conexión se cae)."""
    global _MOTOR
    if _MOTOR is None:
        _MOTOR = get_engine(pool_pre_ping=True, pool_recycle=1800, connect_args={"connect_timeout": 8})
    return _MOTOR


def _resumen_error(e):
    msg = str(getattr(e, "orig", None) or e).split("\n")[0].strip()
    return msg[:220] or type(e).__name__


def estado_bd():
    """Prueba la conexión con un SELECT 1 (no lee datos). Lo usa el indicador del tablero."""
    inicio = time.time()
    hora = datetime.now().strftime("%H:%M:%S")
    try:
        with _motor().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"conectado": True, "ms": int((time.time() - inicio) * 1000), "error": None, "hora": hora}
    except Exception as e:  # noqa: BLE001 — se informa en pantalla, el tablero sigue con los datos del archivo
        return {"conectado": False, "ms": None, "error": _resumen_error(e), "hora": hora}


def _leer_por_lotes(engine, sql, valores, **params):
    """Ejecuta `sql` partiendo la lista IN (...) en lotes. Devuelve un DataFrame (vacío si no hay valores)."""
    valores = list(valores)
    partes = []
    with engine.connect() as conn:
        for i in range(0, len(valores), LOTE):
            partes.append(pd.read_sql(sql, conn, params={**params, "valores": valores[i:i + LOTE]}))
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def consultar_campanas(engine, ids):
    return _leer_por_lotes(engine, SQL_CAMPANAS, [int(i) for i in ids if str(i).isdigit()])


def consultar_gestiones(engine, campana, telefonos, desde, hasta):
    return _leer_por_lotes(engine, SQL_GESTIONES, [int(t) for t in telefonos if str(t).isdigit()],
                           campana=int(campana), desde=desde, hasta=hasta)


def consultar_negociaciones(engine, campana, documentos, desde, hasta):
    return _leer_por_lotes(engine, SQL_NEGOCIACIONES, list(documentos),
                           campana=int(campana), desde=desde, hasta=hasta)


def consultar_pagos(engine, campana, documentos, desde, hasta):
    return _leer_por_lotes(engine, SQL_PAGOS, list(documentos),
                           campana=int(campana), desde=desde, hasta=hasta)


# ─────────────────────────────────────────────
# LECTURA DEL ARCHIVO DEL MARCADOR
# ─────────────────────────────────────────────
def _normalizar(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return " ".join(s.replace('"', "").strip().lower().split())


def _decodificar(contenido):
    try:
        return contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenido.decode("cp1252", errors="replace")


def _a_fecha(serie):
    fechas = pd.to_datetime(serie, errors="coerce", format="%Y-%m-%d %H:%M:%S")
    faltan = fechas.isna() & serie.ne("")
    if faltan.any():  # otro formato (p. ej. dd/mm/aaaa): segundo intento solo para esas filas
        fechas.loc[faltan] = pd.to_datetime(serie[faltan], errors="coerce", dayfirst=True)
    return fechas


def _asesor(agente):
    """'1011 - Nombre Apellido - CARTERA_B Castigo - OUT' → '1011 - Nombre Apellido'."""
    partes = [p.strip() for p in str(agente).split(" - ") if p.strip()]
    return " - ".join(partes[:2])


def leer_archivo(nombre, contenido):
    """Lee un reporte del predictivo. Documentos siempre como texto (20-empresa-datos.md)."""
    texto = _decodificar(contenido)
    lineas = texto.splitlines()
    fila_cabecera = next((i for i, linea in enumerate(lineas[:30])
                          if "estado" in _normalizar(linea) and "telefono" in _normalizar(linea)), None)
    if fila_cabecera is None:
        raise ValueError(f"{nombre}: no encontré la cabecera (Telefono, Estado, Documento…). "
                         "¿Es un reporte del predictivo?")
    cabecera = lineas[fila_cabecera]
    separador = max([",", ";", "\t", "|"], key=cabecera.count)

    df = pd.read_csv(io.StringIO(texto), sep=separador, skiprows=fila_cabecera,
                     dtype=str, keep_default_na=False)
    df = df.rename(columns={c: _COLUMNAS.get(_normalizar(c), str(c).strip()) for c in df.columns})
    faltan = [c for c in _OBLIGATORIAS if c not in df.columns]
    if faltan:
        raise ValueError(f"{nombre}: faltan las columnas {', '.join(faltan)}.")
    for opcional in ("Duracion", "Cliente", "Anexo"):
        if opcional not in df.columns:
            df[opcional] = ""

    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()
    # Solo se quita basura (un ".0" final); nunca ceros ni caracteres del documento (20-empresa-datos.md)
    for col in ("Documento", "idTelefono", "CAMPANA_ID"):
        df[col] = df[col].str.replace(r"\.0$", "", regex=True)
    sin_documento = int((df["Documento"] == "").sum())
    df = df[df["Documento"] != ""].copy()

    df["estado"] = df["Estado"].map(lambda s: _ESTADOS.get(_normalizar(s), "O" if s else ""))
    df["intento"] = pd.to_numeric(df["Intento"], errors="coerce").fillna(0).astype(int)
    df["duracion"] = pd.to_numeric(df["Duracion"], errors="coerce").fillna(0).astype(int)
    df["fecha"] = _a_fecha(df["Fecha"])
    df["asesor"] = ""
    contestadas = df["estado"] == "C"
    df.loc[contestadas, "asesor"] = df.loc[contestadas, "Agente"].map(_asesor)
    return df.reset_index(drop=True), sin_documento


# ─────────────────────────────────────────────
# CRUCE CON LA BASE
# ─────────────────────────────────────────────
def _momento_gestion(ges):
    dia = pd.to_datetime(ges["fecha_gestion"], errors="coerce").dt.normalize()
    hora = ges["hora_inicio"]
    if not pd.api.types.is_timedelta64_dtype(hora):
        hora = pd.to_timedelta(hora.astype(str).replace({"None": None, "NaT": None, "nan": None}),
                               errors="coerce")
    return dia, dia + hora


def _cruzar_gestiones(cont, ges):
    """Empareja cada teléfono contestado con las gestiones del mismo teléfono y DNI cerca de la hora."""
    if ges.empty:
        return pd.DataFrame(columns=["_fila", "idGestion", "codigo", "dia", "momento", "desfase"]), 0
    ges = ges.copy()
    ges["Telefono_id"] = ges["Telefono_id"].astype(str).str.replace(r"\.0$", "", regex=True)
    ges["documento"] = ges["documento"].astype(str).str.strip()
    ges["codigo"] = pd.to_numeric(ges["Codigo"], errors="coerce")
    ges["dia"], ges["momento"] = _momento_gestion(ges)

    m = cont[["_fila", "idTelefono", "Documento", "fecha"]].merge(
        ges, left_on=["idTelefono", "Documento"], right_on=["Telefono_id", "documento"], how="inner")
    m["desfase"] = (m["momento"] - m["fecha"]).dt.total_seconds() / 60
    cerca = m["desfase"].between(-MINUTOS_ANTES, MINUTOS_DESPUES)
    sin_hora = m["momento"].isna() & (m["dia"] == m["fecha"].dt.normalize())
    fuera = int((~(cerca | sin_hora)).sum())
    m = m[cerca | sin_hora].drop_duplicates(["_fila", "idGestion"])  # A5: gestiones únicas
    return m[["_fila", "idGestion", "codigo", "dia", "momento", "desfase"]], fuera


def _atribuir_promesas(negs, match):
    """Cada promesa va a la atención del mismo DNI con gestión ese día (la más cercana en hora)."""
    if negs.empty or match.empty:
        return {}
    negs = negs.reset_index(drop=True).reset_index().rename(columns={"index": "_neg"})
    negs["documento"] = negs["documento"].astype(str).str.strip()
    negs["monto"] = pd.to_numeric(negs["MontoNegociacion"], errors="coerce").fillna(0)
    negs["registro"] = pd.to_datetime(negs["fecha_registro"], errors="coerce")
    negs["dia"] = negs["registro"].dt.normalize()
    c = negs.merge(match[["_fila", "Documento", "dia", "momento"]],
                   left_on=["documento", "dia"], right_on=["Documento", "dia"])
    if c.empty:
        return {}
    c["distancia"] = (c["registro"] - c["momento"]).abs().fillna(pd.Timedelta(days=1))
    c = c.sort_values("distancia").drop_duplicates("_neg")
    return c.groupby("_fila")["monto"].max().to_dict()


def _atribuir_pagos(pagos, match):
    """Pago del mismo día de una gestión 1111/1112 del predictivo (Analista, bloque C). Moneda D → TC 3.5."""
    if pagos.empty or match.empty:
        return {}
    pagos = pagos.copy()
    pagos["documento"] = pagos["documento"].astype(str).str.strip()
    pagos["dia"] = pd.to_datetime(pagos["fecha_pago"], errors="coerce").dt.normalize()
    monto = pd.to_numeric(pagos["monto"], errors="coerce").fillna(0)
    en_dolares = pagos["moneda"].astype(str).str.upper().str.startswith("D")
    pagos["soles"] = monto.where(~en_dolares, monto * TC_DOLAR)
    con_pago = match[match["codigo"].isin(CODIGOS_PAGO)]
    c = pagos.merge(con_pago[["_fila", "Documento", "dia"]].drop_duplicates(),
                    left_on=["documento", "dia"], right_on=["Documento", "dia"])
    c = c.drop_duplicates("idPago")  # cada pago se cuenta una vez
    return c.groupby("_fila")["soles"].sum().to_dict()


# ─────────────────────────────────────────────
# PROCESO POR ARCHIVO (cada archivo = una estrategia)
# ─────────────────────────────────────────────
def _procesar_archivo(nombre, df, engine, sin_documento=0):
    avisos = []
    fechas = df["fecha"].dropna()
    if fechas.empty:
        avisos.append("El archivo no tiene llamadas con fecha: no se consultó la base.")
    ventana_ini = fechas.min() if not fechas.empty else None
    ventana_fin = fechas.max() if not fechas.empty else None

    if sin_documento:
        avisos.append(f"{sin_documento} filas sin documento: no se consideran.")
    campanas = sorted(c for c in set(df["CAMPANA_ID"]) if c.isdigit())
    sin_campana = int((~df["CAMPANA_ID"].str.isdigit()).sum())
    if sin_campana:
        avisos.append(f"{sin_campana} filas sin CAMPANA_ID válido: no se cruzan con la base.")
    if len(campanas) > 1:
        avisos.append(f"El archivo trae {len(campanas)} campañas ({', '.join(campanas)}); "
                      "cada fila se cruza con la suya.")
    info = consultar_campanas(engine, campanas) if (campanas and engine is not None) else pd.DataFrame()
    info_campanas = [{
        "id": int(r["idCampana"]), "nombre": str(r["campana"]),
        "cartera_id": int(r["Cartera_id"]) if pd.notna(r["Cartera_id"]) else None,
        "cartera": str(r["cartera"]) if pd.notna(r["cartera"]) else "",
    } for _, r in info.iterrows()] if not info.empty else []
    # Cartera de cada campaña: el tablero la necesita por atención (regla de CARTERA_B Activa, PAGO_POR_CODIGO)
    cartera_de = {str(c["id"]): c["cartera_id"] for c in info_campanas if c["cartera_id"] is not None}

    df = df.copy()
    df["_fila"] = df.index
    cont = df[df["estado"] == "C"]

    match = pd.DataFrame(columns=["_fila", "idGestion", "codigo", "dia", "momento", "desfase"])
    fuera_tolerancia = 0
    promesas, pagos = {}, {}
    if engine is not None and ventana_ini is not None and not cont.empty:
        desde = (ventana_ini - timedelta(minutes=MINUTOS_ANTES)).date()
        hasta = (ventana_fin + timedelta(minutes=MINUTOS_DESPUES)).date()
        partes = []
        for campana in campanas:
            cont_c = cont[cont["CAMPANA_ID"] == campana]
            if cont_c.empty:
                continue
            ges = consultar_gestiones(engine, campana, cont_c["idTelefono"].unique(), desde, hasta)
            m, fuera = _cruzar_gestiones(cont_c, ges)
            fuera_tolerancia += fuera
            if m.empty:
                continue
            m = m.merge(cont_c[["_fila", "Documento"]], on="_fila")
            docs = m["Documento"].unique()
            promesas.update(_atribuir_promesas(
                consultar_negociaciones(engine, campana, docs, desde, hasta), m))
            docs_pago = m.loc[m["codigo"].isin(CODIGOS_PAGO), "Documento"].unique()
            if len(docs_pago):
                pagos.update(_atribuir_pagos(
                    consultar_pagos(engine, campana, docs_pago, desde, hasta), m))
            partes.append(m)
        if partes:
            match = pd.concat(partes, ignore_index=True)

    # Clientes (nivel DNI)
    df["prioridad"] = df["estado"].map(_PRIORIDAD).fillna(0).astype(int)
    grupos = df.groupby("Documento", sort=False)
    clientes = pd.DataFrame({
        "telefonos": grupos.size(),
        "intentos": grupos["intento"].sum(),
        "prioridad": grupos["prioridad"].max().astype(int),
    }).reset_index()
    inverso = {v: k for k, v in _PRIORIDAD.items()}
    clientes["estado"] = clientes["prioridad"].map(inverso)
    # Marcado pero sin estado (p. ej. llamada en curso al exportar): "E", distinto de "sin marcar"
    clientes.loc[(clientes["intentos"] > 0) & (clientes["estado"] == ""), "estado"] = "E"
    clientes.loc[clientes["intentos"] == 0, "estado"] = ""

    # Atenciones (una por teléfono contestado)
    codigos = match.dropna(subset=["codigo"]).groupby("_fila")["codigo"].apply(
        lambda s: sorted({int(x) for x in s})).to_dict()
    n_gestiones = match.groupby("_fila")["idGestion"].nunique().to_dict()
    atenciones = []
    for _, fila in cont.iterrows():
        f = fila["_fila"]
        atenciones.append({
            "dni": fila["Documento"],
            "asesor": fila["asesor"] or "Sin nombre en el archivo",
            "gestiones": int(n_gestiones.get(f, 0)),
            "codigos": codigos.get(f, []),
            "promesa": round(float(promesas.get(f, 0)), 2),
            "pago": round(float(pagos.get(f, 0)), 2),
            "duracion": int(fila["duracion"]),
            "hora": fila["fecha"].strftime("%Y-%m-%d %H:%M") if pd.notna(fila["fecha"]) else "",
            "cartera": cartera_de.get(fila["CAMPANA_ID"]),
        })

    desfases = match["desfase"].dropna()
    diagnostico = {
        "contestadas": int(len(cont)),
        "con_gestion": int(sum(1 for a in atenciones if a["gestiones"] > 0)),
        "gestiones_emparejadas": int(match["idGestion"].nunique()) if not match.empty else 0,
        "fuera_tolerancia": fuera_tolerancia,
        "desfase_mediana": round(float(desfases.median()), 1) if not desfases.empty else None,
        "desfase_p90": round(float(desfases.quantile(0.9)), 1) if not desfases.empty else None,
    }
    return {
        "archivo": nombre,
        "campanas": info_campanas or [{"id": int(c), "nombre": "", "cartera_id": None, "cartera": ""}
                                      for c in campanas],
        "ventana": [ventana_ini.strftime("%Y-%m-%d %H:%M") if ventana_ini is not None else "",
                    ventana_fin.strftime("%Y-%m-%d %H:%M") if ventana_fin is not None else ""],
        "registros": int(len(df)),
        "telefonos": int(df["idTelefono"].nunique()),
        "diagnostico": diagnostico,
        "avisos": avisos,
    }, clientes, atenciones


def procesar_dashboard(archivos):
    """archivos: lista de (nombre, bytes). Devuelve el JSON que consume templates/index.html."""
    bd = estado_bd()
    engine = _motor() if bd["conectado"] else None  # sin BD se muestran igual los datos del marcador
    estrategias, clientes_out, atenciones_out, asesores = [], [], [], []
    for nombre, contenido in archivos:
        df, sin_documento = leer_archivo(nombre, contenido)
        meta, clientes, atenciones = _procesar_archivo(nombre, df, engine, sin_documento)
        e = len(estrategias)
        estrategias.append(meta)
        clientes_out.extend(
            [e, r.Documento, int(r.telefonos), int(r.intentos), r.estado]
            for r in clientes.itertuples(index=False))
        for a in atenciones:
            if a["asesor"] not in asesores:
                asesores.append(a["asesor"])
            atenciones_out.append([e, a["dni"], asesores.index(a["asesor"]), a["gestiones"],
                                   a["codigos"], a["promesa"], a["pago"], a["duracion"], a["hora"],
                                   a["cartera"]])
    return {
        "generado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "bd": bd,
        "reglas": {"codigos": CODIGOS, "codigos_pago": CODIGOS_PAGO, "minutos_antes": MINUTOS_ANTES,
                   "minutos_despues": MINUTOS_DESPUES, "tc_dolar": TC_DOLAR,
                   "pago_por_codigo": {str(k): v for k, v in PAGO_POR_CODIGO.items()}},
        "tipificaciones": {str(k): v for k, v in TIPIFICACIONES.items()},
        "tipificaciones_cartera": {str(c): {str(k): v for k, v in m.items()}
                                   for c, m in TIPIFICACIONES_CARTERA.items()},
        "estrategias": estrategias,
        "asesores": asesores,
        "campos_clientes": ["e", "dni", "telefonos", "intentos", "estado"],
        "clientes": clientes_out,
        "campos_atenciones": ["e", "dni", "asesor", "gestiones", "codigos", "promesa", "pago",
                              "duracion", "hora", "cartera"],
        "atenciones": atenciones_out,
    }
