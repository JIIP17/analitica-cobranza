"""Equipo · TAREA-086 ampliación · Fase A (SOLO LECTURA).
Cosecha de obligacion (cartera 19) abril–octubre 2026 vs reparto_202604_cartera_r.csv.
- Credencial de lectura (usuario_lectura), sesión READ ONLY, solo SELECT.
- Salidas con PII solo en Downloads\\validacion_reparto_202604\\cambios_abr_oct\\.
- Imprime solo agregados (sin operaciones ni documentos).
"""
import hashlib
import time
from pathlib import Path

import pandas as pd
import pymysql
import pymysql.cursors
from dotenv import dotenv_values

CSV_BANCO = Path(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv")
SALIDA = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct")
ENV = Path(r"C:\Users\usuario\Desktop\EMPRESA\Analista\Scripts\.env")
CAMP_CORREGIR = [746, 757, 761, 768, 776, 785, 789, 797]
CAMP_CONTROL = [801]  # solo para verificar que noviembre quedó bien; no genera cambios
NOMBRE = {746: "Abr", 757: "May", 761: "Jun(761)", 768: "Jun(768)", 776: "Jul",
          785: "Ago", 789: "Sep", 797: "Oct", 801: "Nov"}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def conectar():
    e = dotenv_values(ENV)
    con = pymysql.connect(host=e["DB_HOST"], user=e["DB_USER"], password=e["DB_PASSWORD"],
                          database=e.get("DB_NAME", "bd_crm"), port=int(e.get("DB_PORT", "3306")),
                          connect_timeout=20, read_timeout=900, cursorclass=pymysql.cursors.SSCursor)
    with con.cursor() as c:
        c.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    sha_csv_antes = sha(CSV_BANCO)
    print("SHA CSV banco:", sha_csv_antes[:8], "...", sha_csv_antes[-4:])

    # ---------- Banco ----------
    banco = pd.read_csv(CSV_BANCO, dtype=str, keep_default_na=False,
                        usecols=["nroperacion_empresa", "Cartera", "Fecha_Compra"])
    banco["nroperacion_empresa"] = banco["nroperacion_empresa"].str.strip()
    banco["Cartera"] = banco["Cartera"].str.strip()
    print(f"Banco: {len(banco):,} filas, {banco['nroperacion_empresa'].nunique():,} operaciones únicas")
    conflicto = banco.groupby("nroperacion_empresa")["Cartera"].nunique()
    ops_conflicto = set(conflicto[conflicto > 1].index)
    print(f"Operaciones del banco con más de una Cartera distinta (se excluyen): {len(ops_conflicto):,}")
    print(f"Filas del banco con Cartera vacía: {(banco['Cartera'] == '').sum():,}")
    banco_ok = banco[(banco["Cartera"] != "") & (~banco["nroperacion_empresa"].isin(ops_conflicto))]
    banco_ok = banco_ok.drop_duplicates("nroperacion_empresa")[["nroperacion_empresa", "Cartera"]]

    # ---------- BD: obligacion ----------
    con = conectar()
    partes = []
    try:
        for cid in CAMP_CORREGIR + CAMP_CONTROL:
            t = time.time()
            with con.cursor() as c:
                c.execute("SELECT idObligacion, Campana_id, nrooperacion, IFNULL(cosecha,'') "
                          "FROM obligacion WHERE Campana_id = %s AND eliminado = 0", (cid,))
                filas = c.fetchall()
            df = pd.DataFrame(filas, columns=["idObligacion", "Campana_id", "nrooperacion", "cosecha_actual"])
            partes.append(df)
            print(f"  BD campaña {cid} ({NOMBRE[cid]}): {len(df):,} filas en {time.time()-t:.0f} s")
        # FechComp cartera 19 (solo diagnóstico)
        t = time.time()
        with con.cursor() as c:
            c.execute("SELECT NroOperacion, FechComp FROM obligacioncartera WHERE Cartera_id = 19")
            oc = pd.DataFrame(c.fetchall(), columns=["NroOperacion", "FechComp"])
        print(f"  BD obligacioncartera 19: {len(oc):,} filas en {time.time()-t:.0f} s")
    finally:
        con.close()

    bd = pd.concat(partes, ignore_index=True)
    bd["nrooperacion"] = bd["nrooperacion"].astype(str).str.strip()
    bd["cosecha_actual"] = bd["cosecha_actual"].astype(str)
    bd.to_parquet(SALIDA / "_extraccion_obligacion_746_801.parquet", index=False)

    # ---------- Cruce ----------
    m = bd.merge(banco_ok, left_on="nrooperacion", right_on="nroperacion_empresa", how="left")
    m["en_banco"] = m["Cartera"].notna()
    m["conflicto"] = m["nrooperacion"].isin(ops_conflicto)
    m["igual"] = m["en_banco"] & (m["cosecha_actual"].str.strip() == m["Cartera"])
    m["cambia"] = m["en_banco"] & ~m["igual"]

    dup = bd.groupby(["Campana_id", "nrooperacion"]).size()
    print(f"Operaciones repetidas dentro de una misma campaña: {(dup > 1).sum():,}")

    resumen = []
    print("\nPor campaña:")
    for cid in CAMP_CORREGIR + CAMP_CONTROL:
        x = m[m["Campana_id"] == cid]
        r = dict(campana=cid, mes=NOMBRE[cid], filas_bd=len(x), en_banco=int(x["en_banco"].sum()),
                 iguales=int(x["igual"].sum()), a_cambiar=int(x["cambia"].sum()),
                 de_vacia=int((x["cambia"] & (x["cosecha_actual"].str.strip() == "")).sum()),
                 no_en_banco=int((~x["en_banco"] & ~x["conflicto"]).sum()),
                 excluidas_conflicto=int(x["conflicto"].sum()))
        resumen.append(r)
        print("  ", r)
    pd.DataFrame(resumen).to_csv(SALIDA / "resumen_por_campana.csv", index=False)

    # Listas de cambios (solo campañas a corregir) y respaldo
    cambios = m[m["cambia"] & m["Campana_id"].isin(CAMP_CORREGIR)][
        ["idObligacion", "Campana_id", "nrooperacion", "cosecha_actual", "Cartera"]
    ].rename(columns={"Cartera": "cosecha_nueva"}).sort_values(["Campana_id", "idObligacion"])
    ruta_c = SALIDA / "cambios_cosecha_abr_oct.csv"
    cambios.to_csv(ruta_c, index=False)
    ts = time.strftime("%Y%m%d_%H%M%S")
    ruta_r = SALIDA / f"respaldo_cosecha_abr_oct_{ts}.csv"
    cambios[["idObligacion", "Campana_id", "nrooperacion", "cosecha_actual"]].to_csv(ruta_r, index=False)

    print("\nMatriz actual -> nueva (todas las campañas a corregir):")
    piv = pd.crosstab(cambios["cosecha_actual"].replace("", "(vacía)"), cambios["cosecha_nueva"],
                      margins=True, margins_name="Total")
    print(piv.to_string())
    piv.to_csv(SALIDA / "matriz_actual_nueva.csv")

    # ---------- FechComp (diagnóstico, no se cambia) ----------
    oc["NroOperacion"] = oc["NroOperacion"].astype(str).str.strip()
    oc["fc"] = pd.to_datetime(oc["FechComp"], errors="coerce").dt.strftime("%Y-%m-%d")
    b2 = banco[["nroperacion_empresa", "Fecha_Compra"]].drop_duplicates("nroperacion_empresa").copy()
    b2["fb"] = pd.to_datetime(b2["Fecha_Compra"].str.strip(), format="%d/%m/%Y", errors="coerce").dt.strftime("%Y-%m-%d")
    f = b2.merge(oc[["NroOperacion", "fc"]], left_on="nroperacion_empresa", right_on="NroOperacion", how="left")
    est = pd.Series("IGUAL", index=f.index)
    est[f["NroOperacion"].isna()] = "SIN_FILA_OC19"
    est[f["NroOperacion"].notna() & f["fc"].isna()] = "BD_VACIA"
    est[f["NroOperacion"].notna() & f["fc"].notna() & (f["fc"] != f["fb"])] = "DISTINTA"
    print("\nFechComp (cartera 19) vs banco, por operación del banco:")
    print(est.value_counts().to_string())
    # ¿cuántas de las vacías/distintas están en alguna campaña abril–noviembre?
    ops_801 = set(bd.loc[bd["Campana_id"] == 801, "nrooperacion"])
    ops_abr_oct = set(bd.loc[bd["Campana_id"].isin(CAMP_CORREGIR), "nrooperacion"])
    for e in ["BD_VACIA", "DISTINTA"]:
        s = f.loc[est == e, "nroperacion_empresa"]
        print(f"  {e}: en 801={s.isin(ops_801).sum():,} · solo en abr-oct={(s.isin(ops_abr_oct) & ~s.isin(ops_801)).sum():,}")
    f.assign(estado=est)[est != "IGUAL"][["nroperacion_empresa", "Fecha_Compra", "fc", "estado"]] \
        .rename(columns={"fc": "FechComp_bd"}).to_csv(SALIDA / "diagnostico_fechcomp_oc19.csv", index=False)

    sha_csv_despues = sha(CSV_BANCO)
    with open(SALIDA / "RESUMEN.txt", "w", encoding="utf-8") as fo:
        fo.write("Fase A (SOLO LECTURA) - Equipo 2026-11-20. Cosecha obligacion cartera 19, campañas abril-octubre 2026.\n")
        fo.write("NADA se escribió en la BD. Llave: obligacion.nrooperacion = nroperacion_empresa; valor nuevo = Cartera del banco.\n")
        fo.write(f"CSV banco SHA-256 antes/después: {sha_csv_antes} / {sha_csv_despues}\n\n")
        fo.write(pd.DataFrame(resumen).to_string(index=False) + "\n\nMatriz actual -> nueva:\n" + piv.to_string() + "\n\n")
        fo.write("FechComp (diagnóstico, no se cambia):\n" + est.value_counts().to_string() + "\n\n")
        fo.write(f"cambios_cosecha_abr_oct.csv  {len(cambios):,} filas  SHA-256 {sha(ruta_c)}\n")
        fo.write(f"{ruta_r.name}  SHA-256 {sha(ruta_r)}\n")
    print(f"\nCambios totales: {len(cambios):,}. CSV banco sin cambios: {sha_csv_antes == sha_csv_despues}. "
          f"Tiempo total {time.time()-t0:.0f} s")


if __name__ == "__main__":
    main()
