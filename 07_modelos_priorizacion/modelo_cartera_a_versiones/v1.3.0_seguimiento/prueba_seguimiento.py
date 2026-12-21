"""Prueba del candidato v1.3.0 (seguimiento a P1). Uso: python prueba_seguimiento.py <carpeta con cartera_a nuevo> <Proyecto_Cartera_A>"""
import sys, os, glob, importlib
import pandas as pd, numpy as np
nuevo, P = sys.argv[1], sys.argv[2]
sys.path.insert(0, nuevo)
pr = importlib.import_module("cartera_a.prioridades"); C = importlib.import_module("cartera_a.config")
ok = []
def chk(nombre, cond, detalle=""):
    ok.append(bool(cond)); print(("PASA " if cond else "FALLA"), nombre, detalle)
chk("config: SEGUIMIENTO_A_P1 activo", C.SEGUIMIENTO_A_P1 is True)
chk("config: P1 sigue en 500", C.P1_FIJO == 500)
# 1) Lista real de la tarde del 2-nov (modo prueba de Agente_Ejecutor, campaña 802)
L = pd.read_csv(f"{P}/app_modelo_cartera_a/salidas/prueba/2026-11-02_tarde/lista_prioridades_802_2026-11-02_tarde.csv", encoding="utf-8-sig", dtype={"deudor_id": str})
F = pd.read_csv(f"{P}/datos_Agente_Ejecutor/analisis035/cortes/foto_802_2026-11-02_tarde.csv", encoding="utf-8-sig", dtype={"deudor_id": str}, usecols=["deudor_id","s_mes_pp","s_mes_cpp","ya_pago_mes","puntaje","prioridad"])
act = F[F.ya_pago_mes == 0].copy()
pts = act.puntaje.astype(float)
p_sin, _ = pr.prioridades(pts)
chk("sin seguimiento = prioridades actuales (802, 2-nov)", (p_sin == act.prioridad).all(), f"{int((p_sin != act.prioridad).sum())} diferencias")
seg = pr.en_seguimiento(act)
p_con, pos = pr.prioridades(pr.orden_con_seguimiento(pts, seg))
vc = p_con.value_counts().to_dict()
chk("mismo reparto P1–P4", vc == p_sin.value_counts().to_dict(), str(vc))
chk("todos los de seguimiento en P1 (si son <= 500)", seg.sum() > 500 or (p_con[seg == 1] == "P1").all(), f"seguimiento={int(seg.sum())}")
chk("el puntaje guardado no cambia", np.allclose(act.puntaje.astype(float), pts))
cambian = int((p_con != p_sin).sum())
print(f"   2-nov 802: {int(seg.sum())} en seguimiento; {cambian} clientes cambian de prioridad; "
      f"entran a P1 {int(((p_con=='P1')&(p_sin!='P1')).sum())}, salen de P1 {int(((p_sin=='P1')&(p_con!='P1')).sum())}")
# 2) Reproduce la simulación de octubre con el código candidato
res = pd.read_csv(f"{P}/datos_Agente_Ejecutor/analisis035/resultado.csv", encoding="utf-8-sig", dtype={"deudor_id": str})
sim = pd.read_csv(f"{P}/analisis_Equipo/2026-11-02_simulacion_R/sim_r.csv")
for f in sorted(glob.glob(f"{P}/datos_Agente_Ejecutor/analisis035/cortes/foto_793_*_tarde.csv")):
    fe = os.path.basename(f).split("_")[2]
    t = pd.read_csv(f, encoding="utf-8-sig", dtype={"deudor_id": str}, usecols=["deudor_id","s_mes_pp","s_mes_cpp","ya_pago_mes","puntaje"])
    t = t[t.ya_pago_mes == 0]; r = res[res.corte == f"{fe} 16:00"].set_index("deudor_id")
    m = t.deudor_id.map(r.monto_soles).fillna(0)
    p, _ = pr.prioridades(pr.orden_con_seguimiento(t.puntaje.astype(float), pr.en_seguimiento(t)))
    v = round(100 * m[p == "P1"].sum() / m.sum(), 1); e = float(sim.loc[sim.corte == fe, "R_monto"].iloc[0])
    chk(f"octubre {fe}: monto en P1 igual a la simulación", abs(v - e) < 0.05, f"{v} vs {e}")
print(f"\n{sum(ok)} de {len(ok)} pasan")
sys.exit(0 if all(ok) else 1)
