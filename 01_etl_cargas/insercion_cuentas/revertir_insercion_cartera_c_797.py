# -*- coding: utf-8 -*-
"""
revertir_insercion_cartera_c_797.py (v2.1 - Saneado y probado)
---------------------------------------------------------------------------
Revierte de manera segura las N obligaciones insertadas en Campaña 797.

Garantías de seguridad:
1. Comprueba si existen filas hijas en: `pago`, `compromiso` (por Obligacion_id)
   y en `gestion`, `alarma` (por Deudor_id y Campana_id).
2. Si NO hay filas hijas: ejecuta DELETE atómico de los idObligacion exactos.
3. Si YA existen filas hijas: aplica borrado lógico (`eliminado = 1`, `activo = 0`).
4. Se detiene si encuentra menos filas en BD que los IDs registrados en el respaldo.

Uso:
    python revertir_insercion_cartera_c_797.py --respaldo "C:\\ruta\\Respaldo_...csv"
    python revertir_insercion_cartera_c_797.py --respaldo "C:\\ruta\\Respaldo_...csv" --ejecutar
"""

import argparse
import os
import sys
from urllib.parse import urlparse
import pandas as pd
import pymysql
from dotenv import dotenv_values

ENV_ESCRITURA = r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local"

def conectar_escritura():
    if not os.path.exists(ENV_ESCRITURA):
        sys.exit(f"ERROR: No se encuentra archivo de credenciales de escritura en:\n{ENV_ESCRITURA}")
    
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
        autocommit=True,  # MyISAM ignora transacciones, pero nos aseguramos
        charset="utf8mb4"
    )

def main():
    parser = argparse.ArgumentParser(description="Reversión segura en Campaña 797")
    parser.add_argument("--respaldo", required=True, help="Ruta del CSV de respaldo")
    parser.add_argument("--ejecutar", action="store_true", help="Persistir la reversión en BD")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")

    if not os.path.exists(args.respaldo):
        sys.exit(f"ERROR: Archivo de respaldo no existe: {args.respaldo}")

    df = pd.read_csv(args.respaldo, sep=";")
    if "idObligacion" not in df.columns:
        sys.exit("ERROR: El archivo de respaldo no contiene la columna idObligacion.")

    ids = [int(x) for x in df["idObligacion"].dropna().tolist()]
    ids_str = ", ".join(map(str, ids))

    print("=" * 65)
    if args.ejecutar:
        print("MODO EJECUTAR: Se revertirán las filas en bd_crm.")
    else:
        print("MODO SIMULACIÓN: Verificación previa sin modificar la BD.")
    print("=" * 65)

    conn = conectar_escritura()
    try:
        with conn.cursor() as cur:
            # 1. Validar que todos los idObligacion existan y pertenezcan a la 797
            cur.execute(f"SELECT idObligacion, campana_id, Deudor_id FROM obligacion WHERE idObligacion IN ({ids_str})")
            encontrados = cur.fetchall()
            print(f"Obligaciones encontradas en 797: {len(encontrados)} de {len(ids)}")
            
            if len(encontrados) != len(ids):
                sys.exit(f"ERROR DE INTEGRIDAD: Se esperaban {len(ids)} registros pero solo se encontraron {len(encontrados)} en BD. Abortando.")

            for r in encontrados:
                if r[1] != 797:
                    sys.exit(f"SEGURIDAD: idObligacion {r[0]} pertenece a la campaña {r[1]}, no a la 797. Abortando.")

            deudores_ids = list(set([r[2] for r in encontrados]))
            deudores_str = ", ".join(map(str, deudores_ids))

            # 2. Comprobar existencia de filas hijas en tablas satélite
            cur.execute(f"SELECT COUNT(*) FROM pago WHERE Obligacion_id IN ({ids_str})")
            n_pagos = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM compromiso WHERE Obligacion_id IN ({ids_str})")
            n_compromisos = cur.fetchone()[0]

            # En gestion y alarma el enlace a nivel de campana 797 es por Deudor_id
            cur.execute(f"SELECT COUNT(*) FROM gestion WHERE Campana_id = 797 AND Deudor_id IN ({deudores_str})")
            n_gestiones = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM alarma WHERE Campana_id = 797 AND Deudor_id IN ({deudores_str})")
            n_alarmas = cur.fetchone()[0]

            hijas_total = n_pagos + n_compromisos + n_gestiones + n_alarmas
            print(f"Filas hijas detectadas: {hijas_total} (pagos={n_pagos}, compromisos={n_compromisos}, gestiones={n_gestiones}, alarmas={n_alarmas})")

            if hijas_total == 0:
                print("-> Estrategia: DELETE FÍSICO (cero filas hijas, tabla limpia).")
                sql = f"DELETE FROM obligacion WHERE idObligacion IN ({ids_str}) AND campana_id = 797"
            else:
                print("-> Estrategia: BORRADO LÓGICO (existen filas hijas, se marca eliminado=1, activo=0).")
                sql = f"UPDATE obligacion SET eliminado = 1, activo = 0 WHERE idObligacion IN ({ids_str}) AND campana_id = 797"

            if args.ejecutar:
                cur.execute(sql)
                print(f"[REVERSIÓN EXITOSA] {len(encontrados)} registros procesados correctamente.")
            else:
                print(f"[SIMULACIÓN] Se procesarían {len(encontrados)} registros. Nada fue modificado.")

    except Exception as e:
        print(f"[ERROR] Error al revertir: {e}")
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    main()
