# -*- coding: utf-8 -*-
"""
Reclasificación de los eventos ya cargados con la versión vigente de map_tipif_ht (ANALISIS-022, Equipo, 29-oct-2026).

- Usa exactamente la misma función que la carga (ivr.tipificar) y la misma elección de versión (la vigente más alta),
  así un evento reclasificado queda igual que si se cargara hoy.
- Sin --aplicar solo calcula y reporta (no escribe nada).
- Con --aplicar cambia codigo_ht y regla_id de los eventos que cambian, en UNA transacción, y antes de confirmar
  comprueba en la base: mismo total de eventos, ninguna fila sin regla, y conteo por código igual al calculado.
  Si --esperado-cambios no coincide con lo calculado, no escribe. Si algo no cuadra, deshace todo.
- No toca la cruda, la atribución ni ninguna otra columna. Salidas sin datos personales (solo conteos).
"""
from collections import Counter

from sqlalchemy import text

from .ivr import tipificar

CANALES = ("IVR",)
LOTE = 5000


def reglas_vigentes(con, canal):
    v = con.execute(text("""SELECT MAX(version) FROM map_tipif_ht WHERE canal = :c AND vigente_desde <= CURDATE()
                            AND (vigente_hasta IS NULL OR vigente_hasta >= CURDATE())"""), {"c": canal}).scalar()
    if v is None:
        raise RuntimeError(f"No hay reglas vigentes para {canal} en map_tipif_ht")
    reglas = con.execute(text("""SELECT regla_id, proveedor_id, formato_id, estado_crudo, causa_q850, digito, intento_cero, prioridad, codigo_ht
                                 FROM map_tipif_ht WHERE canal = :c AND version = :v ORDER BY prioridad, regla_id"""),
                         {"c": canal, "v": v}).mappings().all()
    return v, [dict(r) for r in reglas]


def _conteo_bd(con, canal):
    return {int(k): int(n) for k, n in con.execute(
        text("SELECT codigo_ht, COUNT(*) FROM ht_evento WHERE canal = :c GROUP BY codigo_ht"), {"c": canal}).all()}


def retipificar(motor, canal, aplicar, esperado_cambios, log):
    if canal not in CANALES:
        raise RuntimeError(f"Canal no soportado: {canal}")
    with motor.connect() as con:
        version, reglas = reglas_vigentes(con, canal)
        versiones_regla = dict(con.execute(text("SELECT regla_id, version FROM map_tipif_ht WHERE canal = :c"), {"c": canal}).all())
        filas = con.execute(text("""
            SELECT e.evento_id, e.proveedor_id, a.formato_id, e.estado_crudo, e.causa_q850, e.digito, e.n_intentos,
                   e.codigo_ht, e.regla_id
              FROM ht_evento e JOIN ht_archivo a ON a.archivo_id = e.archivo_id
             WHERE e.canal = :c"""), {"c": canal}).mappings().all()
    log(f"Retipificar {canal}: {len(filas)} eventos · reglas versión {version} ({len(reglas)})")

    transiciones, antes, despues, versiones_antes = Counter(), Counter(), Counter(), Counter()
    cambios, sin_regla = [], 0
    for f in filas:
        nuevo, regla = tipificar(f, reglas)
        antes[int(f["codigo_ht"])] += 1
        versiones_antes[versiones_regla.get(f["regla_id"])] += 1
        if nuevo is None:
            sin_regla += 1
            continue
        despues[int(nuevo)] += 1
        transiciones[(int(f["codigo_ht"]), int(nuevo))] += 1
        if nuevo != f["codigo_ht"] or regla != f["regla_id"]:
            cambios.append((f["evento_id"], int(nuevo), int(regla)))
    cambian_codigo = sum(n for (a, b), n in transiciones.items() if a != b)
    res = {
        "canal": canal, "version_reglas": version, "eventos": len(filas), "sin_regla": sin_regla,
        "versiones_antes": {str(k): v for k, v in sorted(versiones_antes.items(), key=lambda x: str(x[0]))},
        "filas_a_actualizar": len(cambios), "cambian_de_codigo": cambian_codigo,
        "codigos_antes": {str(k): v for k, v in sorted(antes.items())},
        "codigos_despues": {str(k): v for k, v in sorted(despues.items())},
        "transiciones": [{"de": a, "a": b, "eventos": n} for (a, b), n in sorted(transiciones.items())],
        "aplicado": False,
    }
    log(f"Filas a actualizar: {len(cambios)} (cambian de código: {cambian_codigo}) · sin regla: {sin_regla}")
    for (a, b), n in sorted(transiciones.items()):
        if a != b:
            log(f"   {a} → {b}: {n}")
    if not aplicar:
        log("Modo revisión: no se escribió nada (para escribir: --aplicar --esperado-cambios N)")
        return res
    if sin_regla:
        raise RuntimeError(f"{sin_regla} eventos sin regla: no se escribe nada")
    if esperado_cambios is None or esperado_cambios != len(cambios):
        raise RuntimeError(f"--esperado-cambios ({esperado_cambios}) no coincide con las filas a actualizar ({len(cambios)}): no se escribe nada")
    if not cambios:
        log("No hay nada que cambiar")
        res["aplicado"] = True
        return res

    with motor.begin() as con:   # una sola transacción: si algo falla, se deshace todo
        con.execute(text("CREATE TEMPORARY TABLE tmp_retipif (evento_id BIGINT UNSIGNED PRIMARY KEY, codigo_ht SMALLINT UNSIGNED NOT NULL, regla_id INT UNSIGNED NOT NULL)"))
        for i in range(0, len(cambios), LOTE):
            con.execute(text("INSERT INTO tmp_retipif (evento_id, codigo_ht, regla_id) VALUES (:e, :c, :r)"),
                        [{"e": e, "c": c, "r": r} for e, c, r in cambios[i:i + LOTE]])
        n = con.execute(text("""UPDATE ht_evento e JOIN tmp_retipif t ON t.evento_id = e.evento_id
                                SET e.codigo_ht = t.codigo_ht, e.regla_id = t.regla_id
                                WHERE e.canal = :c"""), {"c": canal}).rowcount
        total = con.execute(text("SELECT COUNT(*) FROM ht_evento WHERE canal = :c"), {"c": canal}).scalar()
        en_bd = _conteo_bd(con, canal)
        fuera = con.execute(text("""SELECT COUNT(*) FROM ht_evento e JOIN map_tipif_ht r ON r.regla_id = e.regla_id
                                    WHERE e.canal = :c AND r.version <> :v"""), {"c": canal, "v": version}).scalar()
        con.execute(text("DROP TEMPORARY TABLE tmp_retipif"))
        problemas = []
        if n != len(cambios):
            problemas.append(f"filas actualizadas {n} ≠ {len(cambios)}")
        if total != len(filas):
            problemas.append(f"total de eventos {total} ≠ {len(filas)}")
        if en_bd != dict(despues):
            problemas.append(f"conteo por código en la base {en_bd} ≠ calculado {dict(despues)}")
        if fuera:
            problemas.append(f"{fuera} eventos siguen con reglas de otra versión")
        if problemas:
            raise RuntimeError("Se deshace la reclasificación: " + "; ".join(problemas))
    res["aplicado"] = True
    res["filas_actualizadas"] = n
    log(f"✅ Reclasificados {n} eventos con la versión {version}; comprobaciones conformes")
    return res
