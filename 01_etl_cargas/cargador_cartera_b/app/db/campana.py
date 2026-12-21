# app/db/campana.py
"""Resolucion y verificacion de la campana vigente.

Existe por un incidente real (Analista, inicio de set-2026): `asignacion_activa.ps1` traia el
Campana_id EN DURO. Cuando CARTERA_B abrio campana nueva, el default se quedo apuntando a la
anterior y la carga entro al mes pasado. Y como el upsert retira lo que no viene en el
archivo, cargar en la campana equivocada puede DESACTIVAR obligaciones vivas del mes
anterior. Hubo que detectarlo a mano y corregirlo.

La regla en `bd_crm` es una sola campana activa por cartera (ver rules/20-empresa-datos.md).
"""
from typing import List, Optional, Tuple

from sqlalchemy import text

from app.db.conn import get_read_engine


class CampanaError(Exception):
    """No se pudo resolver la campana, o la pedida no es la activa."""


def campanas_activas(cartera_id: int) -> List[Tuple[int, str]]:
    """Campanas activas de una cartera, como [(idCampana, nombre), ...]."""
    sql = text(
        """
        SELECT ca.idCampana, ca.nombre
        FROM campana ca
        WHERE ca.Cartera_id = :cartera
          AND ca.activo     = 1
          AND ca.eliminado  = 0
        ORDER BY ca.idCampana DESC
        """
    )
    with get_read_engine().connect() as cx:
        filas = cx.execute(sql, {"cartera": int(cartera_id)}).fetchall()
    return [(int(f[0]), str(f[1])) for f in filas]


def resolver_campana(cartera_id: int,
                     campana_pedida: Optional[int],
                     activas: Optional[List[Tuple[int, str]]] = None) -> Tuple[int, List[str]]:
    """Devuelve (campana_id, avisos) o levanta CampanaError.

    - Sin `campana_pedida`: usa la unica activa. Si hay 0 o mas de 1, no adivina.
    - Con `campana_pedida`: la valida contra las activas y ABORTA si no coincide.

    `activas` es solo para pruebas; en produccion se consulta la BD.
    """
    avisos: List[str] = []
    if activas is None:
        activas = campanas_activas(cartera_id)

    if not activas:
        if campana_pedida is None:
            raise CampanaError(
                "La cartera {} no tiene ninguna campana activa en bd_crm y no se paso "
                "CampanaId. No hay forma de saber a donde cargar.".format(cartera_id)
            )
        avisos.append(
            "[campana] La cartera {} no tiene campanas activas en BD, asi que no se pudo "
            "verificar el id {}. Se carga igual porque se paso explicitamente.".format(
                cartera_id, campana_pedida)
        )
        return int(campana_pedida), avisos

    ids = [c[0] for c in activas]
    detalle = ", ".join("{} ({})".format(i, n) for i, n in activas)

    if campana_pedida is None:
        if len(activas) > 1:
            raise CampanaError(
                "La cartera {} tiene {} campanas activas: {}. Es ambiguo: pasa -CampanaId "
                "con la correcta.".format(cartera_id, len(activas), detalle)
            )
        avisos.append("[campana] Resuelta automaticamente: {} ({}).".format(*activas[0]))
        return activas[0][0], avisos

    campana_pedida = int(campana_pedida)
    if campana_pedida not in ids:
        raise CampanaError(
            "Se pidio cargar en la campana {}, pero la campana activa de la cartera {} es {}. "
            "Cargar en la equivocada mezcla meses y el upsert puede RETIRAR obligaciones vivas. "
            "Corrige el -CampanaId, o revisa en Crm_Sistema si la campana nueva ya esta creada."
            .format(campana_pedida, cartera_id, detalle)
        )
    if len(activas) > 1:
        avisos.append(
            "[campana] Hay {} campanas activas ({}); se usa la que se pidio: {}.".format(
                len(activas), detalle, campana_pedida)
        )
    return campana_pedida, avisos
