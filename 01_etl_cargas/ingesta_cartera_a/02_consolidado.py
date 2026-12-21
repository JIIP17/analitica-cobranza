# -*- coding: utf-8 -*-
"""
02_consolidado.py
───────────────────────────────────────────────────────────────────────────────
CONSOLIDADO POR TELÉFONO — Proyecto Score Cartera_A

Lee la CAPA CRUDA (01_ingesta_cruda.py), une PREDICTIVO e IVR en un solo
dataset a nivel de TELÉFONO, y marca los números fuera de servicio.

SALIDAS
  1. consolidado_telefonos.parquet  → TODOS los teléfonos, con la columna
                                       _estado_numero. No se elimina ninguna
                                       fila: marcar en vez de borrar permite
                                       evaluar al proveedor (qué % de la base
                                       entregada está muerta) y revertir el
                                       criterio si cambia.
  2. numeros_fallidos_AAAAMMDD.xlsx → solo los FALLIDO, para desactivar en BD.

CRITERIO DE "FALLIDO"
  Es una CONJUNCIÓN: todas las condiciones del canal deben cumplirse a la vez.
  Se define en REGLAS_FALLIDO más abajo, no está incrustado en el código, porque
  el proveedor cambia las tipificaciones cada cierto tiempo. Cuando cambien,
  se edita ese diccionario y se recalcula todo el histórico sin tocar el resto.

SALVAGUARDA
  Un teléfono con CONTACTO EFECTIVO en cualquier canal o fecha queda ACTIVO,
  aunque cumpla la regla de fallido. La evidencia de existencia siempre gana:
  si contestó una vez, el número existe.

USO
  python 02_consolidado.py
  python 02_consolidado.py --dry-run          valida y reporta, no escribe
  python 02_consolidado.py --desde 2026-09-01

REQUISITOS
  pip install pandas pyarrow openpyxl
───────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ═══════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN
# ═══════════════════════════════════════════════════════════════════════════

BASE = Path(r"C:\Users\usuario\OneDrive - EMPRESA_SAC\Escritorio\Area de datos\P1 - Análisis de datos cartera")
RUTA_CAPA_CRUDA = BASE / "_CAPA_CRUDA"
RUTA_SALIDA = BASE / "_CONSOLIDADO"

# ── CRITERIO DE NÚMERO FALLIDO ─────────────────────────────────────────────
# Cada canal exige que TODAS sus condiciones se cumplan en el MISMO registro.
# Editar acá cuando el proveedor confirme las tipificaciones nuevas.
#
# Valores especiales:
#   VACIO     → la columna debe venir vacía o nula
#   ("<=", n) → la columna, como número, debe ser menor o igual que n
VACIO = "__VACIO__"

REGLAS_FALLIDO = {
    "PREDICTIVO": {
        "Codigo ISUP": ["21"],
        "Estado":      ["Llamada Fallida"],
        # Si timbró o hubo conversación, la línea existe. Ambos vacíos en los
        # N casos revisados del 04/08: no cambia el resultado hoy, protege
        # si mañana un código 21 llega con timbrado.
        "Timbrado":    [VACIO],
        "Duracion":    [VACIO],
    },
    "IVR": {
        "Codigo ISDN": ["21"],
        "Estado":      ["Revisar numero"],
        "Destino":     ["Peru - Mobile"],
        # Si el cliente marcó una tecla del menú, hay alguien del otro lado.
        # NO se usa 'Segundos hablados': en IVR nunca viene vacío (0 o 1 para
        # los no contestados), así que como condición sería redundante con
        # Estado = Revisar numero.
        "Digito marcado": [VACIO],
    },
}

# Estados que PRUEBAN que el número existe → nunca se marca fallido
ESTADOS_CONTACTO = {"Contestada", "Llamada contestada"}

FUENTE = "Arial"


# ═══════════════════════════════════════════════════════════════════════════
# LECTURA Y UNIFICACIÓN
# ═══════════════════════════════════════════════════════════════════════════

# Nombres unificados: cada canal aporta lo suyo, lo que no tiene queda nulo.
MAPEO = {
    "PREDICTIVO": {
        "Telefono": "telefono", "Estado": "estado", "Codigo ISUP": "codigo",
        "Definicion ISUP": "definicion", "DOC": "doc", "Cliente": "cliente",
        "idTelefono": "id_telefono", "CAMPANA_ID": "campana",
        "Intento": "intento", "Duracion": "duracion", "Timbrado": "timbrado",
    },
    "IVR": {
        "Numero marcado": "telefono", "Estado": "estado", "Codigo ISDN": "codigo",
        "Nombre cliente": "doc",          # OJO: el DNI va acá, no en 'Codigo cliente'
        "Codigo cliente": "id_proveedor",
        "ID-Campana": "campana", "Destino": "destino",
        "Segundos hablados": "duracion", "Digito marcado": "digito",
    },
}

COLS_FINAL = ["telefono", "estado", "codigo", "definicion", "destino", "doc",
              "cliente", "id_telefono", "id_proveedor", "campana", "intento",
              "duracion", "timbrado", "digito", "_canal", "_fecha_referencia",
              "_tipo_registro", "_archivo_origen"]


def cargar(ruta: Path, desde: str | None, hasta: str | None) -> pd.DataFrame:
    if not ruta.exists():
        raise FileNotFoundError(
            f"No existe la capa cruda en {ruta}.\n"
            f"       Corre primero 01_ingesta_cruda.py")

    archivos = sorted(ruta.glob("canal=*/anio=*/mes=*/*.parquet"))
    if not archivos:
        raise FileNotFoundError(f"Sin particiones parquet en {ruta}")

    partes = []
    for f in archivos:
        d = pd.read_parquet(f)
        canal = d["_canal"].iloc[0] if "_canal" in d.columns else "?"
        d = d.rename(columns=MAPEO.get(canal, {}))
        for c in COLS_FINAL:
            if c not in d.columns:
                d[c] = pd.NA
        partes.append(d[COLS_FINAL])

    df = pd.concat(partes, ignore_index=True)
    df["_fecha_referencia"] = pd.to_datetime(df["_fecha_referencia"], errors="coerce")

    if desde:
        df = df[df["_fecha_referencia"] >= pd.Timestamp(desde)]
    if hasta:
        df = df[df["_fecha_referencia"] <= pd.Timestamp(hasta) + pd.Timedelta(days=1)]

    for c in ("telefono", "estado", "codigo", "destino"):
        df[c] = df[c].astype("string").str.strip()

    df = df[df["telefono"].str.len() >= 6]     # descarta basura y números de prueba
    return df.reset_index(drop=True)


# ═══════════════════════════════════════════════════════════════════════════
# MARCADO
# ═══════════════════════════════════════════════════════════════════════════

def _cumple(serie: pd.Series, valores) -> pd.Series:
    """
    Evalúa una condición de REGLAS_FALLIDO sobre una columna.
      ["A","B"]  → el valor debe ser A o B
      [VACIO]    → la columna debe venir vacía o nula
      ("<=", n)  → la columna, como número, debe ser <= n
    Se pueden mezclar: [VACIO, "0"] acepta vacío o cero.
    """
    if isinstance(valores, tuple) and len(valores) == 2:
        op, n = valores
        num = pd.to_numeric(serie, errors="coerce")
        return {"<=": num.le, ">=": num.ge, "<": num.lt,
                ">": num.gt, "==": num.eq}[op](n).fillna(False)

    texto = serie.astype("string").str.strip()
    vacio = texto.isna() | (texto == "")
    literales = [v for v in valores if v != VACIO]

    res = pd.Series(False, index=serie.index)
    if VACIO in valores:
        res |= vacio
    if literales:
        res |= texto.isin(literales).fillna(False)
    return res


def marcar_fallidos(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """
    Aplica la conjunción de REGLAS_FALLIDO por canal.
    Devuelve (es_fallido, motivo) a nivel de REGISTRO.
    """
    es_fallido = pd.Series(False, index=df.index)
    motivo = pd.Series(pd.NA, index=df.index, dtype="object")

    for canal, condiciones in REGLAS_FALLIDO.items():
        m = df["_canal"] == canal
        detalle = []
        for columna, valores in condiciones.items():
            col = MAPEO[canal].get(columna, columna)
            if col not in df.columns:
                m &= False
                break
            m &= _cumple(df[col], valores)
            if isinstance(valores, tuple):
                detalle.append(f"{columna}{valores[0]}{valores[1]}")
            else:
                etiquetas = ["vacío" if v == VACIO else v for v in valores]
                detalle.append(f"{columna}={'/'.join(etiquetas)}")
        es_fallido |= m
        motivo[m] = f"{canal}: " + " + ".join(detalle)

    return es_fallido, motivo


def consolidar(df: pd.DataFrame) -> pd.DataFrame:
    """Una fila por teléfono, con métricas agregadas y estado del número."""
    df = df.copy()
    df["_es_fallido"], df["_motivo"] = marcar_fallidos(df)
    df["_es_contacto"] = df["estado"].isin(ESTADOS_CONTACTO)
    df["_es_carga"] = df["_tipo_registro"] == "CARGA_SIN_MARCAR"

    # ── SEÑALES DE VIDA ──
    # Cualquiera de estas prueba que la línea EXISTE, aunque otro registro del
    # mismo teléfono cumpla la regla de fallido. Se evalúan a nivel de teléfono,
    # no de registro: si el número timbró una vez en tres meses, existe.
    dur = pd.to_numeric(df["duracion"], errors="coerce")
    tim = pd.to_numeric(df["timbrado"], errors="coerce")
    dig = df["digito"].astype("string").str.strip()
    df["_senal_vida"] = (
        df["_es_contacto"]
        | dur.fillna(0).gt(1)                      # hubo conversación real
        | tim.fillna(0).gt(0)                      # la central hizo timbrar
        | (dig.notna() & (dig != ""))              # marcó una tecla del IVR
    )

    # Marcaciones reales: en PREDICTIVO cada fila es el ESTADO FINAL del teléfono
    # y 'Intento' dice cuántas veces se marcó. En IVR cada fila es una marcación.
    intento = pd.to_numeric(df["intento"], errors="coerce")
    df["_marcaciones"] = 1
    es_pred = df["_canal"] == "PREDICTIVO"
    df.loc[es_pred, "_marcaciones"] = intento[es_pred].fillna(1).clip(lower=1)
    df.loc[df["_es_carga"], "_marcaciones"] = 0      # cargado ≠ marcado

    g = df.groupby("telefono", dropna=False)
    cons = g.agg(
        marcaciones=("_marcaciones", "sum"),
        registros=("_marcaciones", "size"),
        contactos=("_es_contacto", "sum"),
        senales_vida=("_senal_vida", "sum"),
        veces_fallido=("_es_fallido", "sum"),
        veces_carga=("_es_carga", "sum"),
        primera_fecha=("_fecha_referencia", "min"),
        ultima_fecha=("_fecha_referencia", "max"),
        canales=("_canal", lambda s: ", ".join(sorted(set(s.dropna())))),
        motivo_fallido=("_motivo", lambda s: s.dropna().iloc[0] if s.notna().any() else pd.NA),
    ).reset_index()

    # Fecha en que se detectó el fallo por primera vez
    det = (df[df["_es_fallido"]].groupby("telefono")["_fecha_referencia"]
             .min().rename("fecha_deteccion"))
    cons = cons.merge(det, on="telefono", how="left")

    # Identificación del deudor: se prefiere el registro con id_telefono
    # (solo PREDICTIVO lo trae, y es la llave de la BD).
    ident = df.dropna(subset=["doc"]).copy()
    ident["_prio"] = ident["id_telefono"].notna().astype(int)
    ident = ident.sort_values(["_prio", "_fecha_referencia"])
    ref = (ident.groupby("telefono")
                .agg(id_telefono=("id_telefono", "last"),
                     doc=("doc", "last"),
                     cliente=("cliente", "last"),
                     campana=("campana", "last"))
                .reset_index())
    cons = cons.merge(ref, on="telefono", how="left")

    # ── ESTADO DEL NÚMERO ──
    # Prioridad: cualquier señal de vida (contacto, timbrado, conversación o
    # tecla marcada) prueba que la línea existe y anula el fallido, aunque
    # provenga de otro día u otro canal.
    cons["_estado_numero"] = "SIN_EVIDENCIA"
    cons.loc[cons["marcaciones"] > 0, "_estado_numero"] = "ACTIVO"
    cons.loc[cons["veces_fallido"] > 0, "_estado_numero"] = "FALLIDO"
    cons.loc[cons["senales_vida"] > 0, "_estado_numero"] = "ACTIVO"

    # Auditoría: cumplió la regla de fallido pero dio señal de vida
    cons["_contradiccion"] = (cons["veces_fallido"] > 0) & (cons["senales_vida"] > 0)
    cons.loc[~cons["_estado_numero"].eq("FALLIDO"), "motivo_fallido"] = pd.NA
    cons.loc[~cons["_estado_numero"].eq("FALLIDO"), "fecha_deteccion"] = pd.NaT

    return cons


# ═══════════════════════════════════════════════════════════════════════════
# EXCEL
# ═══════════════════════════════════════════════════════════════════════════

AZUL, GRIS, AMARILLO, ROJO = "1F3864", "D9D9D9", "FFF2CC", "F8CBAD"
BORDE = Border(*[Side(style="thin", color="BFBFBF")] * 4)


def _encabezado(ws, fila, titulos, anchos=None):
    for j, t in enumerate(titulos, start=1):
        c = ws.cell(row=fila, column=j, value=t)
        c.font = Font(name=FUENTE, size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=AZUL)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDE
    ws.freeze_panes = ws.cell(row=fila + 1, column=1)
    for j, a in enumerate(anchos or [], start=1):
        ws.column_dimensions[get_column_letter(j)].width = a


def _volcar(ws, df, cols, fila_inicio):
    for i, (_, r) in enumerate(df.iterrows(), start=fila_inicio):
        for j, col in enumerate(cols, start=1):
            v = r.get(col)
            if pd.isna(v):
                v = ""
            elif isinstance(v, pd.Timestamp):
                v = v.strftime("%Y-%m-%d")
            elif hasattr(v, "item"):
                v = v.item()
            c = ws.cell(row=i, column=j, value=v)
            c.font = Font(name=FUENTE, size=10)
            c.border = BORDE
            c.alignment = Alignment(horizontal="left" if j <= 4 else "center")
    return fila_inicio + max(len(df) - 1, 0)


def construir_excel(cons: pd.DataFrame, destino: Path) -> Path:
    fallidos = cons[cons["_estado_numero"] == "FALLIDO"].sort_values(
        "veces_fallido", ascending=False)
    contra = cons[cons["_contradiccion"]]

    # Deudores que quedan sin ningún teléfono utilizable
    tot = cons.dropna(subset=["doc"]).groupby("doc")["telefono"].nunique()
    mal = fallidos.dropna(subset=["doc"]).groupby("doc")["telefono"].nunique()
    comp = pd.DataFrame({"telefonos_total": tot, "telefonos_fallidos": mal}).dropna()
    comp["restantes"] = comp.telefonos_total - comp.telefonos_fallidos
    sin_tel = comp[comp.restantes == 0].reset_index()
    nombres = cons.dropna(subset=["doc", "cliente"]).groupby("doc")["cliente"].last()
    if not sin_tel.empty:
        sin_tel["cliente"] = sin_tel["doc"].map(nombres)

    wb = Workbook()

    # ── RESUMEN ──
    rs = wb.active
    rs.title = "RESUMEN"
    rs.column_dimensions["A"].width = 50
    rs.column_dimensions["B"].width = 16

    rs["A1"] = "CONSOLIDADO DE TELÉFONOS — CARTERA CARTERA_A"
    rs["A1"].font = Font(name=FUENTE, size=14, bold=True, color=AZUL)
    f0, f1 = cons.primera_fecha.min(), cons.ultima_fecha.max()
    rs["A2"] = (f"Generado {datetime.now():%Y-%m-%d %H:%M}  ·  Periodo "
                f"{f0:%Y-%m-%d} a {f1:%Y-%m-%d}" if pd.notna(f0) else "")
    rs["A2"].font = Font(name=FUENTE, size=9, italic=True)

    vc = cons["_estado_numero"].value_counts()
    bloques = [
        ("", None),
        ("UNIVERSO", "H"),
        ("Teléfonos distintos", len(cons)),
        ("Marcaciones totales", int(cons.marcaciones.sum())),
        ("Contactos efectivos", int(cons.contactos.sum())),
        ("", None),
        ("CLASIFICACIÓN", "H"),
        ("ACTIVO", int(vc.get("ACTIVO", 0))),
        ("FALLIDO (desactivar en BD)", int(vc.get("FALLIDO", 0))),
        ("SIN_EVIDENCIA (cargado, nunca marcado)", int(vc.get("SIN_EVIDENCIA", 0))),
        ("% fallidos sobre el universo", None),
        ("", None),
        ("CONTROL", "H"),
        ("Contradicciones (cumplen regla pero dieron señal de vida)", len(contra)),
        ("Deudores que quedan sin ningún teléfono", len(sin_tel)),
    ]
    r = 4
    for etiqueta, valor in bloques:
        ca, cb = rs.cell(row=r, column=1, value=etiqueta), rs.cell(row=r, column=2)
        if valor == "H":
            ca.font = Font(name=FUENTE, size=11, bold=True, color=AZUL)
            ca.fill = PatternFill("solid", fgColor=GRIS)
            cb.fill = PatternFill("solid", fgColor=GRIS)
        else:
            ca.font = Font(name=FUENTE, size=10)
            cb.font = Font(name=FUENTE, size=10, bold=True)
            if valor is not None and valor != "":
                cb.value = valor
        r += 1

    rs["B12"] = "=IFERROR(B11/B6,0)"          # fallidos / teléfonos distintos
    rs["B12"].number_format = "0.0%"
    rs["B12"].font = Font(name=FUENTE, size=10, bold=True)
    rs["B11"].fill = PatternFill("solid", fgColor=AMARILLO)

    def _fmt(v):
        if isinstance(v, tuple):
            return f"{v[0]}{v[1]}"
        return "=" + "/".join("vacío" if x == VACIO else x for x in v)

    reglas = " · ".join(
        f"{canal}: " + " + ".join(f"{k}{_fmt(v)}" for k, v in cond.items())
        for canal, cond in REGLAS_FALLIDO.items())
    nota = (f"Criterio de FALLIDO (todas las condiciones a la vez): {reglas}.\n"
            "Salvaguarda: un teléfono con cualquier señal de vida (contacto, "
            "timbrado, conversación o tecla marcada del IVR) en cualquier canal o "
            "fecha queda ACTIVO aunque cumpla la regla.\n"
            "Recomendación: DESACTIVAR, no borrar. Conserva trazabilidad y permite revertir.")
    rs.cell(row=r + 1, column=1, value=nota).font = Font(name=FUENTE, size=9, italic=True)
    rs.merge_cells(start_row=r + 1, start_column=1, end_row=r + 5, end_column=2)
    rs.cell(row=r + 1, column=1).alignment = Alignment(wrap_text=True, vertical="top")

    # ── DESACTIVAR ──
    ws = wb.create_sheet("DESACTIVAR")
    cols = ["telefono", "id_telefono", "doc", "cliente", "veces_fallido",
            "marcaciones", "fecha_deteccion", "ultima_fecha", "canales",
            "campana", "motivo_fallido"]
    _encabezado(ws, 1, ["Telefono", "idTelefono", "DOC", "Cliente",
                        "Veces fallido", "Marcaciones", "Detectado",
                        "Ultima fecha", "Canales", "Campana", "Motivo"],
                [14, 12, 12, 30, 12, 12, 12, 12, 16, 10, 42])
    fin = _volcar(ws, fallidos, cols, 2)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{max(fin, 1)}"

    # ── SIN_TELEFONO ──
    if len(sin_tel):
        w2 = wb.create_sheet("SIN_TELEFONO")
        w2["A1"] = ("⚠ Estos deudores quedan sin ningún teléfono utilizable. "
                    "Derivar a otro canal o a búsqueda de datos nuevos.")
        w2["A1"].font = Font(name=FUENTE, size=10, bold=True)
        w2["A1"].fill = PatternFill("solid", fgColor=ROJO)
        w2.merge_cells("A1:D1")
        _encabezado(w2, 2, ["DOC", "Cliente", "Teléfonos total",
                            "Teléfonos fallidos"], [14, 34, 15, 16])
        _volcar(w2, sin_tel, ["doc", "cliente", "telefonos_total",
                              "telefonos_fallidos"], 3)

    # ── CONTRADICCIONES ──
    if len(contra):
        w3 = wb.create_sheet("CONTRADICCIONES")
        w3["A1"] = ("NO desactivar: cumplen la regla de fallido pero dieron señal "
                    "de vida (contacto, timbrado, conversación o tecla marcada) "
                    "en otro día o canal. Revisar el criterio.")
        w3["A1"].font = Font(name=FUENTE, size=10, bold=True)
        w3["A1"].fill = PatternFill("solid", fgColor=AMARILLO)
        w3.merge_cells("A1:F1")
        _encabezado(w3, 2, ["Telefono", "DOC", "Cliente", "Veces fallido",
                            "Señales de vida", "Contactos", "Canales"],
                    [14, 12, 30, 12, 14, 12, 16])
        _volcar(w3, contra, ["telefono", "doc", "cliente", "veces_fallido",
                             "senales_vida", "contactos", "canales"], 3)

    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return destino


# ═══════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════

def main() -> int:
    ap = argparse.ArgumentParser(description="Consolidado de teléfonos — Score Cartera_A")
    ap.add_argument("--capa-cruda", type=Path, default=RUTA_CAPA_CRUDA)
    ap.add_argument("--salida", type=Path, default=RUTA_SALIDA)
    ap.add_argument("--desde"); ap.add_argument("--hasta")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    print("=" * 72)
    print("  CONSOLIDADO DE TELÉFONOS — CARTERA CARTERA_A")
    print(f"  {datetime.now():%Y-%m-%d %H:%M:%S}"
          f"{'   [DRY-RUN]' if args.dry_run else ''}")
    print("=" * 72)

    try:
        df = cargar(args.capa_cruda, args.desde, args.hasta)
    except FileNotFoundError as e:
        print(f"\n  ❌ {e}")
        return 1

    print(f"\n  Registros leídos  : {len(df):,}")
    print(f"  Canales           : {', '.join(sorted(df['_canal'].dropna().unique()))}")

    cons = consolidar(df)
    vc = cons["_estado_numero"].value_counts()
    n_fall = int(vc.get("FALLIDO", 0))

    print(f"\n  ── CONSOLIDADO ──")
    print(f"  Teléfonos distintos : {len(cons):,}")
    print(f"  Marcaciones totales : {int(cons.marcaciones.sum()):,}")
    print(f"  Contactos efectivos : {int(cons.contactos.sum()):,}")
    print(f"\n  ── CLASIFICACIÓN ──")
    for estado in ("ACTIVO", "FALLIDO", "SIN_EVIDENCIA"):
        n = int(vc.get(estado, 0))
        print(f"  {estado:<14}: {n:>7,}  ({100*n/max(len(cons),1):>5.1f}%)")

    n_contra = int(cons["_contradiccion"].sum())
    if n_contra:
        print(f"\n  ⚠️  {n_contra} contradicciones: cumplen la regla pero dieron señal de vida.")
        print(f"      Quedaron como ACTIVO. Revisar hoja CONTRADICCIONES.")

    if args.dry_run:
        print("\n  [DRY-RUN] No se escribió nada.")
        return 0

    args.salida.mkdir(parents=True, exist_ok=True)

    # Parquet: TODOS los teléfonos, marcados. No se elimina ninguna fila.
    f_par = args.salida / "consolidado_telefonos.parquet"
    cons.to_parquet(f_par, index=False, compression="snappy")
    print(f"\n  📦 {f_par}")
    print(f"     {len(cons):,} teléfonos, incluidos los fallidos (columna _estado_numero)")

    if n_fall:
        f_xls = args.salida / f"numeros_fallidos_{datetime.now():%Y%m%d}.xlsx"
        construir_excel(cons, f_xls)
        print(f"  📄 {f_xls}")
        print(f"     {n_fall:,} números para desactivar en BD")
    else:
        print("\n  Sin números fallidos con el criterio actual.")
        print("  Revisar REGLAS_FALLIDO si el proveedor cambió las tipificaciones.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
