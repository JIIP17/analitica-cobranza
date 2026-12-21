# -*- coding: utf-8 -*-
"""Histórico del motor de priorización (XGBoost) de Cartera_C (19) y CARTERA_B Castigo (50).

Lee el reporte_motor_<CARTERA>.txt de cada carpeta «Estrategia DD-MM (...)» de ESTRATEGIA_DIARIA\\AAAA-MM y saca, por
día, la validación que el propio motor escribe: AUC de pago (con su IC95 cuando lo hay), lift / captura del top,
eventos y esperados, AUC de la regla Tipo_InicioGestion, la versión y el reparto P1–P4. Hay dos formatos:
  - v1 (junio a inicios de octubre): «PROPENSION A PAGAR», AUC, Lift @ top 10%, Precision y Recall @ top 10%.
  - v2.x (desde octubre): «VALIDACION FUERA DE TIEMPO», AUC (IC95%), captura top20%, esperados, regla.
Solo lee. Equipo, 2-nov-2026 (pedido de Analista).
"""
import re
import sys
from pathlib import Path

PAT_CARPETA = re.compile(r"^Estrategia (\d{2})-(\d{2})")
NUM = r"([\d.,]+)"


def _f(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def leer_reporte(texto):
    r = {}
    m = re.search(r"MOTOR DE PRIORIZACION\s*(v[\d.]+)?", texto)
    r["version"] = (m.group(1) if m and m.group(1) else "v1")
    m = re.search(r"(?:Fecha scoreada|Mes scoreado)\s*:\s*(\d{4}-\d{2}-\d{2})", texto)
    r["fecha_scoreada"] = m.group(1) if m else None
    m = re.search(r"\(\s*([\d,]+) clientes\)", texto) or re.search(r"Scoreados=([\d,]+)", texto)
    r["clientes"] = _f(m.group(1)) if m else None
    if "VALIDACION FUERA DE TIEMPO" in texto:
        m = re.search(r"ultimo mes cerrado:\s*(\d{4}-\d{2})", texto)
        r["mes_validado"] = m.group(1) if m else None
        r["metodo"] = "fuera de tiempo, último mes cerrado"
        m = re.search(r"Pago\s*:\s*AUC\s*" + NUM + r"\s*\(IC95%\s*" + NUM + r"-" + NUM + r"\)\s*\|\s*eventos\s*" + NUM +
                      r"\s*de\s*" + NUM + r"\s*\|\s*captura top(\d+)%\s*" + NUM + r"%\s*\|\s*esperados\s*" + NUM +
                      r"(?:\s*\|\s*regla [^|]*?AUC\s*" + NUM + r")?", texto)
        if m:
            g = m.groups()
            r.update(auc=_f(g[0]), ic_bajo=_f(g[1]), ic_alto=_f(g[2]), eventos=_f(g[3]), n_validacion=_f(g[4]),
                     top=f"top {g[5]}%", captura=_f(g[6]), esperados=_f(g[7]), auc_regla=_f(g[8]))
        m = re.search(r"Negociacion\s*:\s*AUC\s*" + NUM, texto)
        r["auc_negociacion"] = _f(m.group(1)) if m else None
    else:
        m = re.search(r"Validacion\s*:\s*(.+)", texto)
        r["metodo"] = m.group(1).strip() if m else None
        r["mes_validado"] = None
        bloque = texto.split("PROPENSION A PAGAR", 1)[1].split("CONTACTABILIDAD", 1)[0] if "PROPENSION A PAGAR" in texto else ""
        for k, pat in (("tasa_base", r"Tasa base de pago\s*:\s*" + NUM), ("lift10", r"Lift @ top 10%\s*:\s*" + NUM),
                       ("auc", r"AUC\s*:\s*" + NUM), ("precision10", r"Precision @ top 10%\s*:\s*" + NUM),
                       ("captura", r"Recall @ top 10%\s*:\s*" + NUM)):
            m = re.search(pat, bloque)
            r[k] = _f(m.group(1)) if m else None
        if r.get("captura") is not None:
            r["top"] = "top 10%"
        m = re.search(r"Train=([\d,]+)\s*\|\s*Eval=([\d,]+)", texto)
        if m:
            r["n_train"], r["n_validacion"] = _f(m.group(1)), _f(m.group(2))
    for q in "1234":
        m = re.search(r"^Prioridad " + q + r":.*?\s(\d+)\s*$", texto, re.M)
        r[f"P{q}"] = int(m.group(1)) if m else None
    m = re.search(r"En seguimiento[^:]*:\s*(\d+)", texto)
    r["seguimiento"] = int(m.group(1)) if m else None
    m = re.search(r"Suma de p_pago[^:]*:\s*" + NUM, texto)
    r["esperados_mes"] = _f(m.group(1)) if m else None
    return r


def historial(raiz, cartera):
    """Lista de dicts, uno por carpeta del día con reporte_motor_<cartera>.txt, ordenada por fecha de carpeta."""
    out = []
    for mes in sorted(p for p in Path(raiz).iterdir() if p.is_dir() and re.match(r"^\d{4}-\d{2}$", p.name)):
        for c in sorted(mes.iterdir()):
            m = PAT_CARPETA.match(c.name)
            f = c / f"reporte_motor_{cartera}.txt"
            if not m or not f.exists():
                continue
            try:
                r = leer_reporte(f.read_text(encoding="utf-8", errors="replace"))
            except Exception as e:   # un reporte raro no tumba el resto
                r = {"error": f"{type(e).__name__}: {e}"}
            r["carpeta"] = f"{mes.name}-{m.group(1)}"
            r["mes"] = mes.name
            out.append(r)
    return out


if __name__ == "__main__":
    import json
    raiz, cartera = sys.argv[1], sys.argv[2]
    h = historial(raiz, cartera)
    print(json.dumps(h, ensure_ascii=False))
