# -*- coding: utf-8 -*-
"""
insertar_cuentas_cartera_c_797.py  (v4.1 - MyISAM Multi-fila con soporte --operacion y omisión de duplicados)
-------------------------------------------------------------------------------------------------------------
Script para incorporar las N operaciones faltantes de Cartera_C a la
Campaña 797 (Octubre 2026) en bd_crm.

NOTA DE ARQUITECTURA:
La tabla `obligacion` utiliza el motor de almacenamiento MyISAM, el cual NO soporta
transacciones (BEGIN / COMMIT / ROLLBACK no aplican). Para garantizar la máxima
consistencia:
1. Todas las tuplas a insertar y sus 31 campos se validan exhaustivamente en memoria ANTES
   de realizar cualquier llamada de inserción a la base de datos.
2. La carga se efectúa en una única sentencia INSERT multi-fila.
3. Control de duplicados no destructivo: Si alguna cuenta ya se encuentra en la 797,
   se notifica en pantalla y se omite, continuando con las pendientes.
4. Soporte unitario `--operacion <nrooperacion>` para pruebas previas controladas.
5. Tras la inserción se ejecuta una verificación con SELECT que comprueba que la campaña
   subió exactamente en +N filas y que los N nrooperacion existen.
6. Genera inmediatamente el archivo de respaldo con los idObligacion creados.

Uso:
    python insertar_cuentas_cartera_c_797.py                                (Simulación completa en memoria)
    python insertar_cuentas_cartera_c_797.py --operacion 2000001_142        (Simulación prueba cuenta normal)
    python insertar_cuentas_cartera_c_797.py --operacion 2000002_138        (Simulación prueba empresa)
    python insertar_cuentas_cartera_c_797.py --operacion 2000001_142 --ejecutar (Prueba 1 autorizada)
    python insertar_cuentas_cartera_c_797.py --ejecutar                     (Carga de las restantes autorizada)
"""

import argparse
import os
import sys
import datetime
from urllib.parse import urlparse
import pandas as pd
import pymysql
from dotenv import dotenv_values

ENV_ESCRITURA = r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local"
CSV_TERCERO = r"C:\Users\usuario\Desktop\TerceroCm-Im_Cartera_C_altas_oct2026.csv"
CSV_CUARTO = r"C:\Users\usuario\Desktop\CuartoCm-Ac_Cartera_C_altas_oct2026.csv"
DESKTOP_DIR = r"C:\Users\usuario\Desktop"

# Excepciones históricas en Cartera 19 validadas exclusivamente por (nrooperacion, Deudor_id)
# RUC con sufijo de sucursal, RUC con error histórico de tipeo o asignados al representante legal
EXCEPCIONES_DOC_C19 = {
    ("2000002_138", 300001),  # RUC con sufijo sucursal 111
    ("2000003_159", 200001),  # Asociado históricamente al rep. legal en C19
    ("2000004_139", 1000001), # RUC con sufijo sucursal 22
    ("2000005_138", 700001),  # RUC con sufijo sucursal 11
    ("2000006_138", 300002),  # RUC con sufijo sucursal __
    ("2000007_138", 300003),  # RUC con sufijo sucursal 1111
    ("2000008_138", 300004),  # RUC con sufijo sucursal 1111
    ("1000002_138", 300005),  # RUC con sufijo sucursal 1111
    ("2000009_138", 300006),  # RUC con sufijo 1111
    ("2000010_138", 1000003), # RUC con sufijo sucursal 222
}

def conectar_escritura():
    if not os.path.exists(ENV_ESCRITURA):
        sys.exit(f"ERROR: No se encuentra archivo de credenciales en:\n{ENV_ESCRITURA}")
    
    vals = dotenv_values(ENV_ESCRITURA)
    url_str = vals.get("DB_WRITE_URL")
    if not url_str:
        sys.exit("ERROR: No se encontró DB_WRITE_URL en el archivo de credenciales.")

    u = urlparse(url_str)
    return pymysql.connect(
        host=u.hostname,
        port=u.port or 3306,
        user=u.username,
        password=u.password,
        database=u.path.lstrip("/"),
        charset="utf8mb4"
    )

def limpiar_opcional(val):
    if pd.isna(val):
        return None
    s = str(val).strip()
    if s.lower() in ("nan", "none", "", "null"):
        return None
    return s

def main():
    parser = argparse.ArgumentParser(description="Carga controlada de altas en Campaña 797")
    parser.add_argument("--ejecutar", action="store_true", help="Escribir realmente en la BD máster (requiere autorización previa de Analista)")
    parser.add_argument("--operacion", type=str, default=None, help="Cargar únicamente una operación específica (ej: 2000001_142)")
    parser.add_argument("--tiene-telefono", choices=["0", "1", "dinamico"], default="0",
                        help="Valor de tiene_telefono: '0' (defecto, igual al 100% de la 797), '1' o 'dinamico' (segun tabla telefono)")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")

    if not os.path.exists(CSV_TERCERO) or not os.path.exists(CSV_CUARTO):
        sys.exit("ERROR: Faltan las plantillas oficiales en el Escritorio (Tercero / Cuarto).")

    df3 = pd.read_csv(CSV_TERCERO, sep=",", dtype=str)
    df4 = pd.read_csv(CSV_CUARTO, sep=",", dtype=str)

    esperado = int(os.getenv("ESPERADO_ALTAS", "0"))   # filas que debe traer cada plantilla; sin definirla, no se carga nada
    if esperado <= 0 or len(df3) != esperado or len(df4) != esperado:
        sys.exit(f"ERROR: Se esperaban {esperado} filas (variable ESPERADO_ALTAS) en cada plantilla (Tercero={len(df3)}, Cuarto={len(df4)}).")

    df = df3.merge(df4, on=["NROOPERACION", "OPERACION"], suffixes=("_tercero", "_cuarto"))

    # Filtro opcional por operación unitaria
    if args.operacion:
        op_filtro = args.operacion.strip()
        df = df[df["NROOPERACION"] == op_filtro]
        if df.empty:
            sys.exit(f"ERROR: La operación '{op_filtro}' no se encuentra en el archivo oficial de las N cuentas.")

    print("=" * 65)
    if args.ejecutar:
        print(f"MODO EJECUTAR: Se insertarán {len(df)} cuenta(s) en bd_crm (Campaña 797).")
    else:
        print("MODO SIMULACIÓN: Validación de tuplas en memoria (solo lectura).")
    if args.operacion:
        print(f"Filtro activo: Operación {args.operacion}")
    print(f"Configuración tiene_telefono: {args.tiene_telefono}")
    print("=" * 65)

    conn = conectar_escritura()
    try:
        with conn.cursor() as cur:
            # 1. Comprobar host
            cur.execute("SELECT @@global.read_only")
            ro = cur.fetchone()[0]
            print(f"Conexión exitosa -> Host: {conn.host} | read_only: {ro}")
            if ro == 1 and args.ejecutar:
                sys.exit("ERROR: La base de datos está en modo solo lectura. Abortando.")

            # 2. Control de duplicados no destructivo: omitir las que ya existan en la 797
            ops_solicitadas = df["NROOPERACION"].tolist()
            ops_solic_quoted = ", ".join([repr(str(op)) for op in ops_solicitadas])
            cur.execute(f"SELECT nrooperacion, idObligacion FROM obligacion WHERE campana_id = 797 AND nrooperacion IN ({ops_solic_quoted})")
            existentes = cur.fetchall()

            if existentes:
                ops_existentes = set([r[0] for r in existentes])
                print(f"AVISO: {len(ops_existentes)} cuenta(s) ya existen en la Campaña 797 (se omiten de la carga):")
                for r in existentes:
                    print(f"   -> Op {r[0]} ya registrada con idObligacion: {r[1]}")
                df = df[~df["NROOPERACION"].isin(ops_existentes)]

            if df.empty:
                print("\n[INFO] Todas las cuentas solicitadas ya existen en la Campaña 797. Nada pendiente por insertar.")
                return

            n_a_insertar = len(df)
            ops_pendientes = df["NROOPERACION"].tolist()
            ops_pend_quoted = ", ".join([repr(str(op)) for op in ops_pendientes])
            print(f"Cuentas a procesar para inserción: {n_a_insertar}")

            # 3. Validación deudor↔documento estricta en Cartera 19 para las cuentas pendientes
            cur.execute(f"""
                SELECT o.nrooperacion, o.Deudor_id, d.documento, d.razon_social, c.fecha_inicio
                FROM obligacion o
                JOIN campana c ON o.Campana_id = c.idCampana
                JOIN deudor d ON o.Deudor_id = d.idDeudor
                WHERE c.cartera_id = 19 AND o.nrooperacion IN ({ops_pend_quoted})
                ORDER BY o.nrooperacion, c.fecha_inicio DESC
            """)
            filas_hist = cur.fetchall()
            
            mapeo_c19 = {}
            for r in filas_hist:
                op = r[0]
                if op not in mapeo_c19:
                    mapeo_c19[op] = {"Deudor_id": r[1], "documento_bd": r[2], "razon_social": r[3]}

            if len(mapeo_c19) != n_a_insertar:
                sys.exit(f"ERROR: Se esperaban {n_a_insertar} operaciones en Cartera 19 pero se mapearon {len(mapeo_c19)}.")

            # Validar documentos
            discrepancias_bloqueantes = []
            for _, r in df.iterrows():
                op = r["NROOPERACION"]
                doc_archivo = r["DOCUMENTO"]
                info = mapeo_c19[op]
                doc_bd = info["documento_bd"]
                id_deudor = info["Deudor_id"]

                coincide_exacto = (doc_archivo == doc_bd)
                es_excepcion_autorizada = ((op, id_deudor) in EXCEPCIONES_DOC_C19)

                if not (coincide_exacto or es_excepcion_autorizada):
                    discrepancias_bloqueantes.append((op, id_deudor, doc_archivo, doc_bd))

            if discrepancias_bloqueantes:
                print("ERROR: Se detectaron discrepancias no autorizadas en deudores:")
                for d in discrepancias_bloqueantes:
                    print(f"   Op: {d[0]} | Deudor_id: {d[1]} | Archivo: {d[2]} | BD: {d[3]}")
                sys.exit("Abortando por seguridad de integridad referencial.")

            print(f"[VALIDACIÓN DEUDORES OK] {n_a_insertar} operación(es) validada(s) contra Cartera 19.")

            # 4. Determinar tiene_telefono
            deudores_con_tel = set()
            if args.tiene_telefono == "dinamico":
                deudores_ids_str = ", ".join(map(str, [info["Deudor_id"] for info in mapeo_c19.values()]))
                cur.execute(f"SELECT DISTINCT Deudor_id FROM telefono WHERE Deudor_id IN ({deudores_ids_str}) AND numero IS NOT NULL AND TRIM(numero) != ''")
                deudores_con_tel = set([r[0] for r in cur.fetchall()])
                print(f"[TELÉFONOS OK] Modo dinámico: {len(deudores_con_tel)} deudores tienen al menos 1 teléfono.")
            elif args.tiene_telefono == "1":
                print("[TELÉFONOS OK] Modo forzado: tiene_telefono = 1 para todas las cuentas.")
            else:
                print("[TELÉFONOS OK] Modo por defecto: tiene_telefono = 0 (alineado al 100% de la Campaña 797).")

            # 5. PRE-CONSTRUCCIÓN Y VALIDACIÓN TOTAL DE LAS TUPLAS EN MEMORIA
            tuplas_validadas = []
            cols_insert = [
                "Campana_id", "Deudor_id", "Gestor_id", "Operador_id", "nrooperacion", "operacion",
                "producto", "moneda", "capital", "deuda_total", "deuda_vencida", "monto_campania",
                "desc_campania", "monto_camp_min", "desc_camp_min", "monto_negociacion", "dias_mora",
                "fecha_vencimiento", "nro_cuota", "fecha_asignacion", "plazo", "origen", "segmento",
                "IdSegmento", "activo", "eliminado", "retirado", "ingresado_por", "cosecha",
                "tiene_pago", "tiene_telefono"
            ]

            for idx, row in df.iterrows():
                op = str(row["NROOPERACION"]).strip()
                id_deudor = int(mapeo_c19[op]["Deudor_id"])
                
                # Conversión y comprobación de tipos
                try:
                    cap = float(row["CAPITAL_tercero"])
                    deuda = float(row["DEUDA_TOTAL_tercero"])
                    al_inst = float(row["MONTO_CAMPANA_tercero"])
                    d_venc = float(row["DEUDA_VENCIDA_tercero"])
                    m_min = float(row["MONTO_CAMP_MIN"])
                    m_neg = float(row["MONTO_NEGOCIACION"])
                    d_mora = int(row["DIAS_MORA_tercero"])
                    id_op = int(row["ID_OPERADOR"])
                    id_seg = int(row["SEGMENTO_ID"])
                    act = int(row["ACTIVO"])
                    ret = int(row["RETIRADO"])
                    tp = int(row["TIENE_PAGO"])
                except Exception as ex:
                    sys.exit(f"ERROR de tipo numérico en fila {idx+1} (Op: {op}): {ex}")

                # Limpieza estricta de campos opcionales -> None
                fvenc = limpiar_opcional(row["FECHA_VENCIMIENTO_tercero"])
                ncuota = limpiar_opcional(row["NROCUOTA_tercero"])
                plazo = limpiar_opcional(row["PLAZO_tercero"])
                cosecha = limpiar_opcional(row["COSECHA"])

                # Validación de longitudes varchar
                if len(op) > 50 or len(str(row["OPERACION"])) > 50:
                    sys.exit(f"ERROR: nrooperacion u operacion excede 50 caracteres en Op {op}")

                # Cálculo de tiene_telefono
                if args.tiene_telefono == "dinamico":
                    ttel = 1 if id_deudor in deudores_con_tel else 0
                elif args.tiene_telefono == "1":
                    ttel = 1
                else:
                    ttel = 0

                tupla = (
                    797, id_deudor, 0, id_op, op, str(row["OPERACION"]).strip(),
                    str(row["PRODUCTO_tercero"]).strip(), str(row["MONEDA_tercero"]).strip(),
                    cap, deuda, d_venc, al_inst, str(row["DESC_CAMPANA_tercero"]).strip(),
                    m_min, str(row["DESC_CAMP_MIN"]).strip(), m_neg, d_mora,
                    fvenc, ncuota, "2026-10-01", plazo, str(row["ORIGEN"]).strip(),
                    str(row["SEGMENTO_tercero"]).strip(), id_seg, act, 0, ret, 291, cosecha,
                    tp, ttel
                )
                assert len(tupla) == len(cols_insert), f"Error de aridad en tupla {op}"
                tuplas_validadas.append(tupla)

            assert len(tuplas_validadas) == n_a_insertar, f"ERROR: Se esperaban {n_a_insertar} tuplas validadas pero se tienen {len(tuplas_validadas)}"
            print(f"[PRE-VALIDACIÓN OK] Las {n_a_insertar} tupla(s) fueron validadas y tipadas al 100% en memoria.")

            # 6. MODO EJECUTAR O SIMULACIÓN
            if not args.ejecutar:
                print(f"[SIMULACIÓN CONFORME] Validación exitosa para {n_a_insertar} cuenta(s). No se ejecutó ningún INSERT en la BD.")
                print("Para ejecutar en producción, Analista debe autorizarlo explícitamente.")
                return

            # Contar filas previas en 797
            cur.execute("SELECT COUNT(*) FROM obligacion WHERE campana_id = 797")
            conteo_previo = cur.fetchone()[0]
            print(f"Filas actuales en Campaña 797: {conteo_previo:,}")

            # INSERT multi-fila único (un solo statement para las tuplas)
            placeholders = "(" + ", ".join(["%s"] * len(cols_insert)) + ")"
            sql_multi = f"""
            INSERT INTO obligacion ({', '.join(cols_insert)})
            VALUES {', '.join([placeholders] * len(tuplas_validadas))}
            """
            
            # Aplanar parámetros
            parametros_planos = [val for tupla in tuplas_validadas for val in tupla]
            
            cur.execute(sql_multi, parametros_planos)
            primer_id = cur.lastrowid
            filas_afectadas = cur.rowcount
            print(f"Resultado INSERT multi-fila: {filas_afectadas} filas afectadas. Primer ID: {primer_id}")

            if filas_afectadas != n_a_insertar:
                sys.exit(f"ERROR CRÍTICO: Se esperaban {n_a_insertar} filas afectadas pero cur.rowcount arrojó {filas_afectadas}.")

            # 7. POST-VERIFICACIÓN CON SELECT
            cur.execute(f"SELECT COUNT(*) FROM obligacion WHERE campana_id = 797")
            conteo_posterior = cur.fetchone()[0]
            diferencia_campana = conteo_posterior - conteo_previo

            cur.execute(f"SELECT idObligacion, nrooperacion, Deudor_id, capital, deuda_total, monto_campania FROM obligacion WHERE campana_id = 797 AND nrooperacion IN ({ops_pend_quoted})")
            filas_creadas = cur.fetchall()

            print(f"Post-verificación 1: Campaña 797 pasó de {conteo_previo:,} a {conteo_posterior:,} (+{diferencia_campana})")
            print(f"Post-verificación 2: Operaciones encontradas en 797: {len(filas_creadas)} de {n_a_insertar}")

            if diferencia_campana != n_a_insertar or len(filas_creadas) != n_a_insertar:
                sys.exit(f"ERROR CRÍTICO DE VERIFICACIÓN POST-INSERT: dif={diferencia_campana}, encontradas={len(filas_creadas)}.")

            # 8. Generar archivo de respaldo con los idObligacion
            lista_respaldo = [
                {
                    "idObligacion": r[0],
                    "nrooperacion": r[1],
                    "Deudor_id": r[2],
                    "capital": r[3],
                    "deuda_total": r[4],
                    "monto_campania": r[5]
                }
                for r in filas_creadas
            ]
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            sufijo_op = f"_{args.operacion}" if args.operacion else ""
            respaldo_path = os.path.join(DESKTOP_DIR, f"Respaldo_Insert_Cartera_C_797{sufijo_op}_{ts}.csv")
            pd.DataFrame(lista_respaldo).to_csv(respaldo_path, sep=";", index=False, encoding="utf-8-sig")

            print(f"\n[OK] Carga finalizada exitosamente: {n_a_insertar} cuenta(s) registrada(s) en Campaña 797.")
            print(f"-> Respaldo de IDs guardado en:\n   {respaldo_path}")

    except Exception as e:
        print(f"[ERROR]: {e}")
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    main()
