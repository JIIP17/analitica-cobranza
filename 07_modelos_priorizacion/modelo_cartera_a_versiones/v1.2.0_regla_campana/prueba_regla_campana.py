# -*- coding: utf-8 -*-
"""
prueba_regla_campana.py · v2 · Modelo Cartera_A v1.2.0 (regla de campaña de Analista, 26-oct-2026) · Equipo · 26-oct-2026
Uso: python prueba_regla_campana.py <app_modelo_cartera_a actual> <carpeta del candidato> <carpeta datos_Agente_Ejecutor> <carpeta temporal>

Arma la app nueva (la actual + los 4 archivos del candidato) y corre los dos códigos por la ruta COMPLETA de main(), con los datos
de prueba de Agente_Ejecutor (datos_Agente_Ejecutor) y el modelo real. Dobles: la lectura de la base (desde_bd → desde_csv con un campanas.csv modificado
por caso), la conexión (motor_lectura → None) y los dos escritores (registran campaña, filas y huella; nunca conectan).
Sin base, sin Docker, sin tareas de Windows. El caso del domingo 1-nov pone el corte a mano: NO prueba StartWhenAvailable real.
Cada comprobación es PASA o FALLA; el script termina con código 1 si alguna falla.
"""
import hashlib, json, os, shutil, sys, tempfile, types
import pandas as pd

ACTUAL, CAND, DATOS, TMP = [os.path.abspath(x) for x in sys.argv[1:5]]
os.makedirs(TMP, exist_ok=True)
NUEVA = tempfile.mkdtemp(prefix="app_nueva_", dir=TMP)
shutil.copytree(os.path.join(ACTUAL, "cartera_a"), os.path.join(NUEVA, "cartera_a"), ignore=shutil.ignore_patterns("__pycache__"))
for f in ("__init__.py", "config.py", "extraer.py", "main.py"):
    shutil.copy2(os.path.join(CAND, "cartera_a", f), os.path.join(NUEVA, "cartera_a", f))
MODELO = os.path.join(ACTUAL, "modelo", "modelo_cartera_a.joblib")
R, ESCRITURAS = [], []


def check(caso, cond, detalle):
    R.append((caso, bool(cond), detalle))


def huella(df):
    d = df.drop(columns=[c for c in df.columns if "version" in str(c).lower()], errors="ignore")
    return hashlib.sha256(d.to_csv(index=False).encode()).hexdigest()[:16]


def cargar(app):
    for m in [k for k in list(sys.modules) if k == "cartera_a" or k.startswith("cartera_a.")]:
        del sys.modules[m]
    sys.path.insert(0, app)
    import cartera_a, cartera_a.bd as B, cartera_a.extraer as E, cartera_a.main as M
    sys.path.pop(0)
    w = types.ModuleType("cartera_a.escritura")

    def eo(lista, campana, dir_noche, motor_lect, *a, **k):
        ESCRITURAS.append(("obligacion", str(campana), len(lista), huella(lista)))
        return {"campana": campana, "filas_actualizadas": len(lista), "filas_con_prioridad_antes": 0, "clientes_por_prioridad": {},
                "clientes_sin_prioridad": 0, "respaldo": "(doble)"}

    def em(lista, campana, corte):
        ESCRITURAS.append(("mysql", str(campana), len(lista), huella(lista)))
        return "scoring_cod_ax: (doble)"
    w.escribir_obligacion, w.escribir_mysql = eo, em
    sys.modules["cartera_a.escritura"] = w
    cartera_a.escritura = w
    B.motor_lectura = lambda: None
    return E, M


BASE = pd.read_csv(os.path.join(DATOS, "campanas.csv"), dtype=str, encoding="utf-8-sig")


def datos_con(cambios=None, extra=()):
    d = tempfile.mkdtemp(prefix="datos_", dir=TMP)
    for x in os.listdir(DATOS):
        if x != "campanas.csv":
            os.symlink(os.path.join(DATOS, x), os.path.join(d, x))
    c = BASE.copy()
    for cid, campos in (cambios or {}).items():
        for k, v in campos.items():
            c.loc[c.idCampana == cid, k] = v
    if extra:
        c = pd.concat([c, pd.DataFrame(list(extra))], ignore_index=True)
    c.to_csv(os.path.join(d, "campanas.csv"), index=False, encoding="utf-8-sig")
    return d


def correr(app, datos, args, via_bd=True):
    E, M = cargar(app)
    if via_bd:
        M.desde_bd = lambda motor, corte: E.desde_csv(datos, corte)
    sal = tempfile.mkdtemp(prefix="sal_", dir=TMP)
    antes = len(ESCRITURAS)
    base = ["--modo", "prueba", "--salidas", sal, "--modelo", MODELO, "--puntaje", "modelo"]
    base += ["--fuente", "bd"] if via_bd else ["--fuente", "csv", "--datos-csv", datos]
    cod = M.main(base + args)
    rj = [os.path.join(r, "result.json") for r, _, fs in os.walk(sal) if "result.json" in fs]
    res = json.load(open(rj[0], encoding="utf-8")) if rj else {}
    return cod, res, ESCRITURAS[antes:], sal


def tablas(sal):
    out = {}
    for r, _, fs in os.walk(sal):
        for f in fs:
            p = os.path.join(r, f); k = os.path.relpath(p, sal)
            if f.endswith(".xlsx"):
                out[k] = {h: huella(df) for h, df in pd.read_excel(p, sheet_name=None, dtype=str).items()}
            elif f.endswith(".csv"):
                out[k] = huella(pd.read_csv(p, dtype=str, encoding="utf-8-sig"))
            elif f == "result.json":
                j = json.load(open(p, encoding="utf-8"))
                for x in ("duracion_s", "version_codigo", "traza"):  # la traza trae rutas de cada copia
                    j.pop(x, None)
                out[k] = j
            else:
                out[k] = "(texto con horas: no se compara)"
    return out


OCT_EXT = {"793": {"fecha_fin": "2026-11-30"}}
NOV_801 = {"idCampana": "801", "Cartera_id": "57", "cartera_nombre": "Cartera_A", "campana_nombre": "Noviembre 2026 (ficticia)",
           "fecha_inicio": "2026-11-01", "fecha_fin": "2026-11-30", "activo": "1", "eliminado": "0"}
TARDE = lambda dia: ["--turno", "tarde", "--corte", dia]
W_OB, W_MY = ["--escribir-obligacion"], ["--escribir-mysql"]

# 0) El selector de campaña no cambia: cada día del 1-abr al 31-dic de 2026, a las 16:00 y a las 23:59:59
Eo, _ = cargar(ACTUAL); fo = Eo.campana_de_la_noche
En, _ = cargar(NUEVA); fn = En.campana_de_la_noche
esc = [BASE] + [pd.read_csv(os.path.join(datos_con(c, e), "campanas.csv"), dtype=str, encoding="utf-8-sig")
                for c, e in ((OCT_EXT, ()), (OCT_EXT, (NOV_801,)), ({"793": {"fecha_inicio": "2026-11-01", "fecha_fin": "2026-11-30"}}, ()))]
dif = sum(fo(df, t) != fn(df, t) for df in esc for d in pd.date_range("2026-04-01", "2026-12-31")
          for t in (d + pd.Timedelta(hours=16), d + pd.Timedelta(hours=23, minutes=59, seconds=59)))
check("0 selector de campaña igual (1-abr a 31-dic, 4 tablas, 16:00 y 23:59:59)", dif == 0, f"diferencias = {dif}")

# 1) Permitidos: llegan al escritor doble con la campaña correcta y la misma lista que el código actual
for caso, datos, args, tipo in (
        ("P1 sábado 31-oct, octubre (793) · obligacion", datos_con(), TARDE("2026-10-31") + W_OB, "obligacion"),
        ("P2 lunes 2-nov, campaña nueva (793 movida a noviembre) · obligacion",
         datos_con({"793": {"fecha_inicio": "2026-11-01", "fecha_fin": "2026-11-30"}}), TARDE("2026-11-02") + W_OB, "obligacion"),
        ("M2 sábado 31-oct · escribir-mysql", datos_con(), TARDE("2026-10-31") + W_MY, "mysql")):
    cn, rn, wn, _ = correr(NUEVA, datos, args)
    co, ro, wo, _ = correr(ACTUAL, datos, args)
    check(caso, cn == 0 and len(wn) == 1 and wn[0][0] == tipo and wn[0][1] == "793",
          f"nuevo: código {cn}, estado {rn.get('estado')}, escrituras {[(w[0], w[1], w[2]) for w in wn]}")
    check(caso + " = código actual", co == cn and [w[:3] for w in wo] == [w[:3] for w in wn] and [w[3] for w in wo] == [w[3] for w in wn],
          f"actual: código {co}, escrituras {[(w[0], w[1], w[2]) for w in wo]}; misma huella de la lista: {[w[3] for w in wo] == [w[3] for w in wn]}")

# 2) Bloqueados: código 8, estado y motivo, y CERO escrituras (el código actual sí escribe: es lo que se corrige)
for caso, datos, args, motivo in (
        ("B1 lunes 2-nov, sigue octubre (793 hasta 30-nov) · obligacion", datos_con(OCT_EXT), TARDE("2026-11-02") + W_OB,
         "la única campaña vigente (793) empezó el 2026-10-01"),
        ("B2 lunes 2-nov, 793 y 801 vigentes · obligacion", datos_con(OCT_EXT, (NOV_801,)), TARDE("2026-11-02") + W_OB,
         "hay 2 campañas vigentes (793, 801)"),
        ("B3 domingo 1-nov, tarde con corte a mano, 793 hasta 5-nov · obligacion", datos_con({"793": {"fecha_fin": "2026-11-05"}}),
         TARDE("2026-11-01") + W_OB, "la única campaña vigente (793) empezó el 2026-10-01"),
        ("B4 lunes 2-nov, 801 eliminada y 793 vigente · obligacion", datos_con(OCT_EXT, (dict(NOV_801, eliminado="1"),)),
         TARDE("2026-11-02") + W_OB, "la única campaña vigente (793)"),
        ("M1 lunes 2-nov, sigue octubre · escribir-mysql", datos_con(OCT_EXT), TARDE("2026-11-02") + W_MY,
         "la única campaña vigente (793) empezó el 2026-10-01")):
    cn, rn, wn, _ = correr(NUEVA, datos, args)
    co, ro, wo, _ = correr(ACTUAL, datos, args)
    err = " ".join(rn.get("errores", []))
    check(caso, cn == 8 and rn.get("estado") == "SIN_ESCRITURA_CAMPANA" and rn.get("codigo_salida") == 8 and motivo in err and not wn,
          f"nuevo: código {cn}, estado {rn.get('estado')}, escrituras {len(wn)}, motivo: {err[:110]}")
    if "B2" in caso:   # el código actual elige la 801 (inicio más reciente); con estos datos la 801 no tiene obligaciones y falla
        check(caso + " (el código actual no aplica la regla)", co != 8, f"actual: código {co}, escrituras {[(w[0], w[1]) for w in wo]}")
    else:
        check(caso + " (el código actual escribe)", len(wo) >= 1, f"actual: código {co}, escrituras {[(w[0], w[1]) for w in wo]}")

# 3) Sin campaña: código 3 y cero escrituras, igual que el código actual
datos = datos_con()
cn, rn, wn, _ = correr(NUEVA, datos, TARDE("2026-11-02") + W_OB)
co, ro, wo, _ = correr(ACTUAL, datos, TARDE("2026-11-02") + W_OB)
check("N0 lunes 2-nov, sin campaña · obligacion", cn == 3 and co == 3 and not wn and not wo, f"nuevo {cn}, actual {co}, escrituras {len(wn)}/{len(wo)}")

# 4) Noche (sin escritura) y tarde sin escritura: mismas salidas que el código actual (la regla no se aplica)
for caso, datos, args in (
        ("NOC1 noche del 2-nov, sigue octubre", datos_con(OCT_EXT), ["--turno", "noche", "--corte", "2026-11-02"]),
        ("NOC2 noche del 2-nov, dos campañas", datos_con(OCT_EXT, (NOV_801,)), ["--turno", "noche", "--corte", "2026-11-02"]),
        ("R1 tarde del 20-oct sin escritura", datos_con(), TARDE("2026-10-20"))):
    cn, rn, wn, sn = correr(NUEVA, datos, args, via_bd=False)
    co, ro, wo, so = correr(ACTUAL, datos, args, via_bd=False)
    tn, to = tablas(sn), tablas(so)
    check(caso, cn == co and tn == to and not wn and not wo,
          f"código nuevo {cn} / actual {co}; estado {rn.get('estado')}; archivos {len(tn)}; salidas iguales (sin versión ni duración): {tn == to}")

ok = all(x[1] for x in R)
for caso, bien, det in R:
    print(f"{'PASA ' if bien else 'FALLA'} · {caso} · {det}")
print(f"\nRESULTADO: {sum(x[1] for x in R)} de {len(R)} comprobaciones pasan" + ("" if ok else " · HAY FALLAS"))
sys.exit(0 if ok else 1)
