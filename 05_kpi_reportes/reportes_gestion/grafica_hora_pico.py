#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
grafica_hora_pico.py
====================
Mapa de calor de horas pico de gestion telefonica: **dia del mes** en el eje X,
**rango horario** en el eje Y, un panel por cada mes calendario.

Genera un HTML interactivo con seis metricas conmutables y un CSV con el
agregado que alimenta el grafico (para que cualquier numero sea auditable).

Metricas
--------
1. Tasa de contacto (%)        contactos / gestiones      <- vista por defecto
2. Tasa de conversion (%)      positivos / contactos
3. Gestiones (volumen)
4. Contactos efectivos (volumen)
5. Positivos de pago (volumen)
6. Gestiones por asesor        gestiones / asesores unicos (si la BD lo permite)

Por que la tasa es la vista por defecto
---------------------------------------
Un heatmap de conteos absolutos se pinta mas oscuro donde hubo mas llamadas, y
hubo mas llamadas donde habia mas asesores conectados. Es decir: mide el turno,
no al deudor. La franja "pico" real es la de mayor tasa de contacto, no la de
mayor volumen. El volumen queda como metrica de contexto.

Uso
---
    # interactivo (como antes)
    python grafica_hora_pico.py

    # no interactivo / agendable
    python grafica_hora_pico.py --campanas 812,813 --bin-horas 2 --no-abrir

    # ver opciones
    python grafica_hora_pico.py --help

Historial
---------
2026-08-18  Reescritura a partir de la auditoria. Correcciones principales:
            - El GROUP BY incluye anio y mes: dos meses distintos ya no se
              suman en la misma celda (era el bug que corrompia los datos).
            - Tasas de contacto y conversion como metrica principal.
            - LEFT JOIN a `resultado`: las gestiones sin resultado ya no
              desaparecen del conteo de esfuerzo.
            - Contadores de auditoria: se informa cuantos registros se
              descartan y por que (antes se perdian en silencio).
            - Constantes de tipificacion y rutas importadas de cartera_config.
            - Rango horario deducido de los datos, no fijado a 8-18.
            - Solo se dibujan los dias que el mes realmente tiene.
            - Umbral de muestra minima: una celda con 3 intentos ya no compite
              con una de 300.
            - Ranking Top-N de franjas con intervalo de Wilson.
            - Nombre de archivo saneado para Windows.
            - SQL parametrizado, argparse, logging, export CSV.
"""

from __future__ import annotations

import argparse
import calendar
import logging
import os
import re
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from datetime import date, datetime
from importlib.util import find_spec
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Dependencias
# ---------------------------------------------------------------------------
# Se comprueba con importlib (pkg_resources fue eliminado en setuptools >= 81
# y en Python 3.12+; con el enfoque anterior, si su import fallaba se
# reinstalaban las seis librerias en cada ejecucion).
_DEPENDENCIAS = {
    "pandas": "pandas",
    "numpy": "numpy",
    "plotly": "plotly",
    "pymysql": "pymysql",
    "sqlalchemy": "sqlalchemy",
    "dotenv": "python-dotenv",
}


def verificar_dependencias(instalar: bool = True) -> None:
    """Comprueba los modulos requeridos y ofrece instalarlos con pip."""
    faltan = sorted(
        paquete for modulo, paquete in _DEPENDENCIAS.items() if find_spec(modulo) is None
    )
    if not faltan:
        return

    mensaje = "Faltan dependencias: " + ", ".join(faltan)
    if not instalar:
        raise SystemExit(f"{mensaje}\nInstalalas con: pip install {' '.join(faltan)}")

    print(f"{mensaje}\nInstalando...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *faltan])
        print("Dependencias instaladas.")
    except (subprocess.CalledProcessError, OSError) as exc:
        raise SystemExit(
            f"No se pudieron instalar automaticamente ({exc}).\n"
            f"Hazlo a mano: pip install {' '.join(faltan)}"
        ) from exc


if __name__ == "__main__" and "--sin-autoinstalar" not in sys.argv:
    verificar_dependencias()

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402
from sqlalchemy import bindparam, text  # noqa: E402

from db_config import get_engine  # noqa: E402
from db_config import get_data_root

# ---------------------------------------------------------------------------
# Constantes de negocio
# ---------------------------------------------------------------------------
# Se importan de cartera_config para que exista UNA sola definicion del
# criterio de tipificacion. La version anterior de este script tenia copias
# literales del rango 1111-1130 y de la lista de positivos: al ajustar la
# tipificacion en un lado, el otro mentia en silencio.
try:
    from cartera_config import CONTACTO_EFECTIVO, DATA_ROOT, FALLECIDO, POSITIVOS_PAGO
except ImportError:  # pragma: no cover - solo si el modulo no esta al lado
    logging.getLogger(__name__).warning(
        "No se pudo importar cartera_config; se usan valores de respaldo. "
        "Revisa que el script se ejecute desde la carpeta Scripts."
    )
    CONTACTO_EFECTIVO = set(range(1111, 1131))
    POSITIVOS_PAGO = {1111, 1112, 1113, 1115, 1116}
    FALLECIDO = 1128
    DATA_ROOT = get_data_root()

# Carteras ofrecidas en el menu.
# OJO: cartera_config.CARTERAS solo conoce 1, 19, 44 y 50. Las carteras 31, 39
# y 57 vienen del script original y no estan configuradas en ningun otro sitio
# del proyecto: o falta configurarlas, o no deberian aparecer aqui. Se
# mantienen para no cambiar el comportamiento del menu sin decidirlo.
CARTERAS_MENU: tuple[int, ...] = (1, 19, 31, 39, 44, 50, 57)

# Tipos de gestion considerados "llamada". Heredado del script original.
# PENDIENTE DE VERIFICAR contra el catalogo: si alguno de estos ids es SMS,
# correo o IVR automatico, esta sumado a las llamadas humanas y las tasas
# mezclan canales con curvas horarias muy distintas.
TIPOS_GESTION: tuple[int, ...] = (1, 3, 8, 10, 13, 14, 15)

# Feriados nacionales de Peru. Verificado contra el calendario oficial 2026.
# Actualizar cada anio (Jueves y Viernes Santo se mueven).
FERIADOS_PERU: frozenset[date] = frozenset(
    {
        # 2025
        date(2025, 1, 1), date(2025, 4, 17), date(2025, 4, 18), date(2025, 5, 1),
        date(2025, 6, 7), date(2025, 6, 29), date(2025, 7, 23), date(2025, 7, 28),
        date(2025, 7, 29), date(2025, 8, 6), date(2025, 8, 30), date(2025, 10, 8),
        date(2025, 11, 1), date(2025, 12, 8), date(2025, 12, 9), date(2025, 12, 25),
        # 2026
        date(2026, 1, 1), date(2026, 4, 2), date(2026, 4, 3), date(2026, 5, 1),
        date(2026, 6, 7), date(2026, 6, 29), date(2026, 7, 23), date(2026, 7, 28),
        date(2026, 7, 29), date(2026, 8, 6), date(2026, 8, 30), date(2026, 10, 8),
        date(2026, 11, 1), date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 25),
    }
)

# Al deducir el rango horario automaticamente, una hora con menos de este
# porcentaje del volumen total se considera marginal y queda fuera del eje
# (siempre informando cuantas gestiones son, nunca en silencio).
UMBRAL_HORA_MARGINAL = 0.002  # 0,2 %

MESES_ES = (
    "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Setiembre", "Octubre", "Noviembre", "Diciembre",
)

# ---------------------------------------------------------------------------
# Paleta (rampa secuencial de un solo tono, claro -> oscuro).
# Un heatmap codifica magnitud, asi que la escala es de un tono; nunca arcoiris.
# ---------------------------------------------------------------------------
RAMPA_SECUENCIAL = [
    [0.00, "#cde2fb"], [0.17, "#9ec5f4"], [0.33, "#6da7ec"],
    [0.50, "#3987e5"], [0.67, "#256abf"], [0.83, "#184f95"],
    [1.00, "#0d366b"],
]
SUPERFICIE = "#fcfcfb"
TINTA = "#0b0b0b"
TINTA_SEC = "#52514e"
TINTA_MUTE = "#898781"
REJILLA = "#e1e0d9"
ESTADO_BUENO = "#0ca30c"
ESTADO_CRITICO = "#d03b3b"

log = logging.getLogger("hora_pico")


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
_INVALIDOS_WINDOWS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanear_nombre(nombre: str, largo_max: int = 90) -> str:
    """
    Convierte un texto en un nombre de archivo valido en Windows.

    La version anterior solo reemplazaba espacios y '/', asi que una campana
    como 'CARTERA_B - CASTIGO 08/2026 (V2:1)' hacia fallar write_html con OSError
    DESPUES de haber corrido toda la consulta.
    """
    limpio = _INVALIDOS_WINDOWS.sub("-", nombre)
    limpio = re.sub(r"\s+", "_", limpio).strip("._-")
    limpio = re.sub(r"[-_]{2,}", "_", limpio)
    return (limpio[:largo_max].rstrip("._-") or "sin_nombre")


def wilson(exitos: float, total: float, z: float = 1.96) -> tuple[float, float]:
    """
    Intervalo de confianza de Wilson al 95 % para una proporcion, en %.

    Sirve para no confundir una franja con 2 de 3 contactos (67 %, pero podria
    ser cualquier cosa) con una de 200 de 300 (67 % de verdad).
    """
    if total <= 0:
        return (float("nan"), float("nan"))
    p = exitos / total
    denom = 1 + z**2 / total
    centro = (p + z**2 / (2 * total)) / denom
    margen = z * np.sqrt(p * (1 - p) / total + z**2 / (4 * total**2)) / denom
    return (max(0.0, (centro - margen)) * 100, min(1.0, (centro + margen)) * 100)


def etiqueta_bin(hora_inicio: int, ancho: int) -> str:
    """'08:00-08:59' para ancho 1, '08:00-09:59' para ancho 2."""
    fin = hora_inicio + ancho - 1
    return f"{hora_inicio:02d}:00-{min(fin, 23):02d}:59"


def pedir_opcion(mensaje: str, validas: dict[str, object]) -> list[object]:
    """Lee una seleccion multiple del teclado, deduplicando y sin reventar."""
    while True:
        try:
            crudo = input(mensaje).strip()
        except (EOFError, KeyboardInterrupt):
            print("\nCancelado.")
            raise SystemExit(130)
        vistos: list[str] = []
        for parte in crudo.split(","):
            clave = parte.strip()
            if clave in validas and clave not in vistos:
                vistos.append(clave)
        if vistos:
            return [validas[k] for k in vistos]
        print("  Opcion invalida, intenta de nuevo.")


# ---------------------------------------------------------------------------
# Acceso a datos
# ---------------------------------------------------------------------------
@dataclass
class Esquema:
    """Lo que se pudo averiguar del esquema real de la tabla `gestion`."""

    tipo_hora_inicio: str = "?"
    columna_asesor: str | None = None

    @property
    def hora_es_datetime(self) -> bool:
        return any(t in self.tipo_hora_inicio.lower() for t in ("datetime", "timestamp"))


def inspeccionar_esquema(engine) -> Esquema:
    """
    Averigua el tipo de `hora_inicio` y si existe una columna de asesor.

    Motivo: si `hora_inicio` es DATETIME puede caer en una fecha distinta a
    `fecha_gestion` (gestion que cruza medianoche o registro diferido); en ese
    caso el dia y la hora de una misma fila apuntan a momentos distintos y la
    celda queda mal ubicada. Conviene saberlo antes de creerle al grafico.
    """
    esquema = Esquema()
    try:
        cols = pd.read_sql(text("SHOW COLUMNS FROM gestion"), engine)
    except Exception as exc:  # noqa: BLE001 - el esquema es opcional
        log.warning("No se pudo inspeccionar el esquema de `gestion`: %s", exc)
        return esquema

    cols.columns = [str(c).lower() for c in cols.columns]
    if "field" not in cols.columns:
        return esquema

    nombres = {str(f): str(t) for f, t in zip(cols["field"], cols.get("type", ""))}
    esquema.tipo_hora_inicio = nombres.get("hora_inicio", "no existe")

    for candidato in nombres:
        if re.search(r"(usuario|asesor|user|operador)", candidato, re.IGNORECASE):
            esquema.columna_asesor = candidato
            break
    return esquema


def listar_carteras(engine, carteras: Sequence[int]) -> pd.DataFrame:
    stmt = text(
        """
        SELECT DISTINCT c.idCartera, c.nombre
        FROM cartera c
        INNER JOIN campana ca ON ca.Cartera_id = c.idCartera
        WHERE c.idCartera IN :ids
        ORDER BY c.idCartera
        """
    ).bindparams(bindparam("ids", expanding=True))
    return pd.read_sql(stmt, engine, params={"ids": list(carteras)})


def listar_campanas(engine, cartera_ids: Sequence[int], meses_atras: int) -> pd.DataFrame:
    """
    Campanas con actividad reciente.

    Antes se filtraba por `campana.nombre LIKE '%anio%'`, asi que una campana
    sin el anio escrito en el nombre era invisible en el menu. Ahora el
    criterio es "tiene gestiones en los ultimos N meses", que no depende de
    como este redactado el nombre.
    """
    stmt = text(
        """
        SELECT ca.idCampana, ca.nombre, c.nombre AS cartera,
               MIN(DATE(g.fecha_gestion)) AS desde,
               MAX(DATE(g.fecha_gestion)) AS hasta,
               COUNT(*) AS gestiones
        FROM campana ca
        INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
        INNER JOIN gestion g ON g.Campana_id = ca.idCampana
        WHERE ca.Cartera_id IN :carteras
          AND ca.eliminado = 0
          AND g.eliminado = 0
          AND g.fecha_gestion >= DATE_SUB(CURDATE(), INTERVAL :meses MONTH)
        GROUP BY ca.idCampana, ca.nombre, c.nombre
        ORDER BY hasta DESC, ca.idCampana DESC
        """
    ).bindparams(bindparam("carteras", expanding=True))
    return pd.read_sql(stmt, engine, params={"carteras": list(cartera_ids), "meses": meses_atras})


def traer_gestiones(engine, campana_ids: Sequence[int], tipos: Sequence[int]) -> pd.DataFrame:
    """
    Agregado crudo por fecha / hora / codigo de resultado.

    Dos diferencias de fondo con la version anterior:

    * `DATE(fecha_gestion)` en lugar de `DAY(fecha_gestion)`. Agrupar solo por
      el numero de dia sumaba el 5 de enero con el 5 de febrero en la misma
      celda, y el eje decia "Dia del Mes".
    * `LEFT JOIN resultado`. Con INNER JOIN, toda gestion sin resultado
      catalogado desaparecia del conteo de esfuerzo, que es justo el que
      deberia ser bruto.

    Tampoco se filtra la hora aqui: se filtra despues para poder informar
    cuantos registros quedan fuera y por que.
    """
    stmt = text(
        """
        SELECT
            DATE(g.fecha_gestion)              AS fecha,
            HOUR(g.hora_inicio)                AS hora,
            COALESCE(r.codigo, '__SIN_RESULTADO__') AS cod_resultado,
            COUNT(*)                           AS cantidad
        FROM gestion g
        LEFT JOIN resultado r ON r.idResultado = g.Resultado_id
        WHERE g.eliminado = 0
          AND g.tipogestion_id IN :tipos
          AND g.Campana_id IN :campanas
        GROUP BY fecha, hora, cod_resultado
        """
    ).bindparams(
        bindparam("tipos", expanding=True), bindparam("campanas", expanding=True)
    )
    return pd.read_sql(
        stmt, engine, params={"tipos": list(tipos), "campanas": list(campana_ids)}
    )


def traer_asesores(engine, campana_ids: Sequence[int], tipos: Sequence[int], columna: str) -> pd.DataFrame:
    """Asesores unicos por fecha y hora, para normalizar el volumen."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", columna):  # defensa por si cambia el esquema
        raise ValueError(f"Nombre de columna no valido: {columna!r}")
    stmt = text(
        f"""
        SELECT DATE(g.fecha_gestion) AS fecha,
               HOUR(g.hora_inicio)   AS hora,
               COUNT(DISTINCT g.`{columna}`) AS asesores
        FROM gestion g
        WHERE g.eliminado = 0
          AND g.tipogestion_id IN :tipos
          AND g.Campana_id IN :campanas
        GROUP BY fecha, hora
        """
    ).bindparams(
        bindparam("tipos", expanding=True), bindparam("campanas", expanding=True)
    )
    return pd.read_sql(
        stmt, engine, params={"tipos": list(tipos), "campanas": list(campana_ids)}
    )


def traer_mezcla_canales(engine, campana_ids: Sequence[int]) -> pd.DataFrame:
    """Volumen por tipo de gestion, para ver que canales se estan mezclando."""
    stmt = text(
        """
        SELECT g.tipogestion_id AS tipo, COUNT(*) AS gestiones
        FROM gestion g
        WHERE g.eliminado = 0 AND g.Campana_id IN :campanas
        GROUP BY g.tipogestion_id
        ORDER BY gestiones DESC
        """
    ).bindparams(bindparam("campanas", expanding=True))
    return pd.read_sql(stmt, engine, params={"campanas": list(campana_ids)})


# ---------------------------------------------------------------------------
# Procesamiento
# ---------------------------------------------------------------------------
@dataclass
class Auditoria:
    """Contadores para que ningun descarte sea silencioso."""

    leidas: int = 0
    sin_fecha: int = 0
    sin_hora: int = 0
    sin_resultado: int = 0
    fuera_de_rango: int = 0
    domingos: int = 0
    feriados: int = 0
    graficadas: int = 0
    fallecidos: int = 0

    def lineas(self) -> list[tuple[str, int, str]]:
        return [
            ("Gestiones leidas de la BD", self.leidas, ""),
            ("Sin fecha_gestion (descartadas)", self.sin_fecha, "critico" if self.sin_fecha else ""),
            ("Sin hora_inicio (descartadas)", self.sin_hora, "critico" if self.sin_hora else ""),
            ("Fuera del rango horario pedido", self.fuera_de_rango, ""),
            ("Excluidas por domingo", self.domingos, ""),
            ("Excluidas por feriado", self.feriados, ""),
            ("Sin resultado catalogado (cuentan como esfuerzo)", self.sin_resultado, ""),
            (f"Tipificadas como fallecido ({FALLECIDO})", self.fallecidos, ""),
            ("Gestiones efectivamente graficadas", self.graficadas, "bueno"),
        ]


def preparar(
    df_raw: pd.DataFrame,
    *,
    hora_min: int | None,
    hora_max: int | None,
    ancho_bin: int,
    excluir_domingos: bool,
    excluir_feriados: bool,
    excluir_fallecidos: bool,
) -> tuple[pd.DataFrame, Auditoria, int, int]:
    """Normaliza, clasifica y agrega. Devuelve (df, auditoria, hora_min, hora_max)."""
    aud = Auditoria()
    df = df_raw.copy()
    aud.leidas = int(df["cantidad"].sum())

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    sin_fecha = df["fecha"].isna()
    aud.sin_fecha = int(df.loc[sin_fecha, "cantidad"].sum())
    df = df.loc[~sin_fecha]

    sin_hora = df["hora"].isna()
    aud.sin_hora = int(df.loc[sin_hora, "cantidad"].sum())
    df = df.loc[~sin_hora].copy()
    df["hora"] = df["hora"].astype(int)

    marca_sin_resultado = df["cod_resultado"].astype(str) == "__SIN_RESULTADO__"
    aud.sin_resultado = int(df.loc[marca_sin_resultado, "cantidad"].sum())
    codigos = pd.to_numeric(df["cod_resultado"], errors="coerce")
    df["cod"] = codigos.fillna(-1).astype(int)

    aud.fallecidos = int(df.loc[df["cod"] == FALLECIDO, "cantidad"].sum())

    if df.empty:
        # Todo quedo fuera por fecha u hora invalida: no hay rango que deducir.
        return df, aud, (hora_min if hora_min is not None else 0), (
            hora_max if hora_max is not None else 23
        )

    contacto = CONTACTO_EFECTIVO - ({FALLECIDO} if excluir_fallecidos else set())
    df["gestiones"] = df["cantidad"]
    df["contactos"] = np.where(df["cod"].isin(contacto), df["cantidad"], 0)
    df["positivos"] = np.where(df["cod"].isin(POSITIVOS_PAGO), df["cantidad"], 0)

    # Rango horario: se deduce de los datos en lugar de fijarse a 8-18, para no
    # esconder actividad como hacia la version anterior. Se recortan solo las
    # horas marginales (< umbral del volumen total) y lo recortado se informa.
    horas_vol = df.groupby("hora")["cantidad"].sum().sort_index()
    total = float(horas_vol.sum()) or 1.0
    relevantes = horas_vol.index[horas_vol / total >= UMBRAL_HORA_MARGINAL]
    if len(relevantes) == 0:
        relevantes = horas_vol.index
    lo = int(relevantes.min()) if hora_min is None else hora_min
    hi = int(relevantes.max()) if hora_max is None else hora_max
    if lo > hi:
        lo, hi = hi, lo
    fuera = (df["hora"] < lo) | (df["hora"] > hi)
    aud.fuera_de_rango = int(df.loc[fuera, "cantidad"].sum())
    df = df.loc[~fuera].copy()

    dow = df["fecha"].dt.dayofweek  # 0=lunes ... 6=domingo
    if excluir_domingos:
        marca = dow == 6
        aud.domingos = int(df.loc[marca, "cantidad"].sum())
        df = df.loc[~marca].copy()
    if excluir_feriados:
        marca = df["fecha"].dt.date.isin(FERIADOS_PERU)
        aud.feriados = int(df.loc[marca, "cantidad"].sum())
        df = df.loc[~marca].copy()

    if df.empty:
        return df, aud, lo, hi

    # Rangos horarios (bins) alineados al inicio del rango.
    df["bin"] = lo + ((df["hora"] - lo) // ancho_bin) * ancho_bin
    df["periodo"] = df["fecha"].dt.strftime("%Y-%m")
    df["dia"] = df["fecha"].dt.day

    agg = (
        df.groupby(["periodo", "dia", "bin"], as_index=False)[
            ["gestiones", "contactos", "positivos"]
        ]
        .sum()
        .sort_values(["periodo", "dia", "bin"])
    )
    aud.graficadas = int(agg["gestiones"].sum())
    return agg, aud, lo, hi


def agregar_tasas(agg: pd.DataFrame, minimo: int) -> pd.DataFrame:
    """
    Anade tasas con umbral de muestra minima.

    Debajo del umbral la tasa queda en NaN (celda sin pintar) en lugar de
    mostrar un 67 % construido con tres llamadas.
    """
    out = agg.copy()
    suficiente_g = out["gestiones"] >= minimo
    suficiente_c = out["contactos"] >= minimo
    out["tasa_contacto"] = np.where(
        suficiente_g, out["contactos"] / out["gestiones"].replace(0, np.nan) * 100, np.nan
    )
    out["tasa_conversion"] = np.where(
        suficiente_c, out["positivos"] / out["contactos"].replace(0, np.nan) * 100, np.nan
    )
    return out


def ranking_franjas(agg: pd.DataFrame, minimo: int, ancho_bin: int, top: int) -> pd.DataFrame:
    """Top-N de rangos horarios por tasa de contacto, con intervalo de Wilson."""
    por_bin = agg.groupby("bin", as_index=False)[["gestiones", "contactos", "positivos"]].sum()
    por_bin = por_bin.loc[por_bin["gestiones"] >= max(minimo, 30)].copy()
    if por_bin.empty:
        return por_bin
    por_bin["tasa_contacto"] = por_bin["contactos"] / por_bin["gestiones"] * 100
    por_bin["tasa_conversion"] = np.where(
        por_bin["contactos"] > 0, por_bin["positivos"] / por_bin["contactos"] * 100, np.nan
    )
    ic = [wilson(c, g) for c, g in zip(por_bin["contactos"], por_bin["gestiones"])]
    por_bin["ic_bajo"] = [a for a, _ in ic]
    por_bin["ic_alto"] = [b for _, b in ic]
    por_bin["franja"] = [etiqueta_bin(int(b), ancho_bin) for b in por_bin["bin"]]
    return por_bin.sort_values("tasa_contacto", ascending=False).head(top)


# ---------------------------------------------------------------------------
# Grafico
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Metrica:
    clave: str
    etiqueta: str
    unidad: str
    formato: str
    descripcion: str


METRICAS: tuple[Metrica, ...] = (
    Metrica("tasa_contacto", "Tasa de contacto", "%", ".1f",
            "contactos efectivos / gestiones. La franja mas alta es la hora pico real."),
    Metrica("tasa_conversion", "Tasa de conversion", "%", ".1f",
            "positivos de pago / contactos efectivos. Mide la calidad de la conversacion."),
    Metrica("gestiones", "Gestiones", "", ",.0f",
            "volumen bruto de intentos. Refleja la dotacion del turno, no al deudor."),
    Metrica("contactos", "Contactos efectivos", "", ",.0f",
            f"codigos {min(CONTACTO_EFECTIVO)}-{max(CONTACTO_EFECTIVO)}."),
    Metrica("positivos", "Positivos de pago", "", ",.0f",
            f"codigos {sorted(POSITIVOS_PAGO)}."),
    Metrica("gestiones_por_asesor", "Gestiones por asesor", "", ",.1f",
            "gestiones / asesores unicos conectados en la franja."),
)


def construir_figura(
    agg: pd.DataFrame,
    *,
    ancho_bin: int,
    hora_min: int,
    hora_max: int,
    minimo: int,
    metricas: Sequence[Metrica],
    etiquetas: bool,
) -> go.Figure:
    """Un panel por mes; X = dia del mes real, Y = rango horario."""
    periodos = sorted(agg["periodo"].unique())
    bins = list(range(hora_min, hora_max + 1, ancho_bin))
    y_labels = [etiqueta_bin(b, ancho_bin) for b in bins]

    titulos = []
    for p in periodos:
        anio, mes = (int(x) for x in p.split("-"))
        titulos.append(f"{MESES_ES[mes]} {anio}")

    # Presupuesto vertical: cada panel necesita ~245 px y la separacion entre
    # paneles ~80 px para que los ticks del eje X no choquen con el titulo del
    # mes siguiente.
    n_per = len(periodos)
    alto_panel, alto_sep, alto_chrome = 245, 80, 110
    alto_total = alto_chrome + n_per * alto_panel + max(n_per - 1, 0) * alto_sep
    fig = make_subplots(
        rows=n_per,
        cols=1,
        subplot_titles=titulos,
        vertical_spacing=(alto_sep / alto_total) if n_per > 1 else 0.0,
    )

    for i_p, periodo in enumerate(periodos, start=1):
        anio, mes = (int(x) for x in periodo.split("-"))
        # Solo los dias que el mes realmente tiene: sin columnas fantasma.
        n_dias = calendar.monthrange(anio, mes)[1]
        dias = list(range(1, n_dias + 1))

        sub = agg.loc[agg["periodo"] == periodo]
        idx = pd.MultiIndex.from_product([dias, bins], names=["dia", "bin"])
        base = pd.DataFrame(index=idx).reset_index()
        m = base.merge(sub, on=["dia", "bin"], how="left")

        # Los conteos ausentes son 0 reales; las tasas ausentes son "sin dato".
        for col in ("gestiones", "contactos", "positivos"):
            if col in m:
                m[col] = m[col].fillna(0)
        if "asesores" in m:
            m["asesores"] = m["asesores"].fillna(0)

        # Etiquetas del eje X con marca de domingo (D) y feriado (F): un
        # domingo con cero llamadas no debe leerse como "mala hora".
        x_labels = []
        for d in dias:
            f = date(anio, mes, d)
            sufijo = ""
            if f in FERIADOS_PERU:
                sufijo = " F"
            elif f.weekday() == 6:
                sufijo = " D"
            x_labels.append(f"{d}{sufijo}")

        pivotes = {}
        for col in ("gestiones", "contactos", "positivos", "tasa_contacto",
                    "tasa_conversion", "gestiones_por_asesor"):
            if col in m:
                pivotes[col] = m.pivot(index="bin", columns="dia", values=col).reindex(bins)

        customdata = np.dstack([
            pivotes["gestiones"].values,
            pivotes["contactos"].values,
            pivotes["positivos"].values,
        ])

        for i_m, met in enumerate(metricas):
            z = pivotes.get(met.clave)
            if z is None:
                continue
            hover = (
                f"<b>{titulos[i_p - 1]} · dia %{{x}}</b><br>"
                f"Franja %{{y}}<br>"
                f"<b>{met.etiqueta}: %{{z:{met.formato}}}{met.unidad}</b><br>"
                "Gestiones: %{customdata[0]:,.0f}<br>"
                "Contactos: %{customdata[1]:,.0f}<br>"
                "Positivos: %{customdata[2]:,.0f}"
                "<extra></extra>"
            )
            fig.add_trace(
                go.Heatmap(
                    z=z.values,
                    x=x_labels,
                    y=y_labels,
                    customdata=customdata,
                    coloraxis="coloraxis",
                    hovertemplate=hover,
                    xgap=1,
                    ygap=1,
                    zsmooth=False,
                    texttemplate=(f"%{{z:{met.formato}}}" if etiquetas else None),
                    textfont=dict(size=9),
                    visible=(i_m == 0),
                    name=met.etiqueta,
                    meta=met.clave,
                ),
                row=i_p,
                col=1,
            )

    n_met = len(metricas)

    def visibilidad(sel: int) -> list[bool]:
        return [(i % n_met) == sel for i in range(n_per * n_met)]

    botones = []
    for i_m, met in enumerate(metricas):
        valores = agg[met.clave].to_numpy(dtype=float) if met.clave in agg else np.array([np.nan])
        valores = valores[~np.isnan(valores)]
        cmax = float(np.nanpercentile(valores, 98)) if valores.size else 1.0
        if not np.isfinite(cmax) or cmax <= 0:
            cmax = 1.0
        sufijo = met.unidad
        botones.append(
            dict(
                label=f"{i_m + 1}. {met.etiqueta}" + (f" ({sufijo})" if sufijo else ""),
                method="update",
                args=[
                    {"visible": visibilidad(i_m)},
                    {
                        "coloraxis.cmin": 0,
                        "coloraxis.cmax": cmax,
                        "coloraxis.colorbar.title.text": f"{met.etiqueta}{(' ' + sufijo) if sufijo else ''}",
                        "coloraxis.colorbar.ticksuffix": sufijo,
                    },
                ],
            )
        )

    primera = metricas[0]
    v0 = agg[primera.clave].to_numpy(dtype=float) if primera.clave in agg else np.array([1.0])
    v0 = v0[~np.isnan(v0)]
    cmax0 = float(np.nanpercentile(v0, 98)) if v0.size else 1.0

    fig.update_layout(
        template="plotly_white",
        paper_bgcolor=SUPERFICIE,
        plot_bgcolor=SUPERFICIE,
        font=dict(family='system-ui, -apple-system, "Segoe UI", sans-serif',
                  size=12, color=TINTA),
        coloraxis=dict(
            colorscale=RAMPA_SECUENCIAL,
            cmin=0,
            cmax=cmax0 if cmax0 > 0 else 1.0,
            colorbar=dict(
                title=dict(text=f"{primera.etiqueta} {primera.unidad}".strip(), side="right"),
                ticksuffix=primera.unidad,
                thickness=12,
                outlinewidth=0,
                len=0.85,
            ),
        ),
        updatemenus=[
            dict(
                active=0,
                buttons=botones,
                direction="down",
                showactive=True,
                x=0.0,
                xanchor="left",
                y=1.0 + (52 / alto_total),
                yanchor="top",
                bgcolor="#ffffff",
                bordercolor=REJILLA,
                font=dict(size=12, color=TINTA),
                pad={"r": 8, "t": 4, "b": 4},
            )
        ],
        margin=dict(t=80, l=95, r=20, b=55),
        height=alto_total,
    )
    fig.update_xaxes(
        type="category",
        showgrid=False,
        tickfont=dict(size=10, color=TINTA_MUTE),
        title_font=dict(size=11, color=TINTA_SEC),
    )
    # El titulo del eje X va solo en el ultimo panel: repetido en cada mes
    # chocaba con el titulo del panel siguiente.
    fig.update_xaxes(
        title_text="Dia del mes  (D = domingo · F = feriado)", row=n_per, col=1
    )
    fig.update_yaxes(
        title_text="Rango horario",
        type="category",
        autorange="reversed",
        showgrid=False,
        tickfont=dict(size=10, color=TINTA_MUTE),
        title_font=dict(size=11, color=TINTA_SEC),
    )
    for anot in fig.layout.annotations:
        anot.font.size = 13
        anot.font.color = TINTA_SEC
    return fig


def tabla_ranking_html(rank: pd.DataFrame, minimo: int) -> str:
    if rank.empty:
        return (
            '<p class="nota">No hay ninguna franja con volumen suficiente '
            f"(minimo {max(minimo, 30)} gestiones) para rankear.</p>"
        )
    filas = []
    mejor = rank["tasa_contacto"].max()
    for _, r in rank.iterrows():
        destaca = ' class="mejor"' if r["tasa_contacto"] == mejor else ""
        conv = "-" if pd.isna(r["tasa_conversion"]) else f"{r['tasa_conversion']:.1f}%"
        filas.append(
            f"<tr{destaca}><td>{r['franja']}</td>"
            f"<td class=num>{r['gestiones']:,.0f}</td>"
            f"<td class=num>{r['contactos']:,.0f}</td>"
            f"<td class=num><b>{r['tasa_contacto']:.1f}%</b></td>"
            f"<td class=num muted>{r['ic_bajo']:.1f} – {r['ic_alto']:.1f}%</td>"
            f"<td class=num>{conv}</td></tr>"
        )
    return f"""
    <table>
      <thead><tr>
        <th>Rango horario</th><th class=num>Gestiones</th><th class=num>Contactos</th>
        <th class=num>Tasa contacto</th><th class=num>IC 95 %</th><th class=num>Conversion</th>
      </tr></thead>
      <tbody>{''.join(filas)}</tbody>
    </table>
    <p class="nota">Agregado de todos los meses seleccionados. El intervalo de
    Wilson al 95 % indica cuanto puede moverse la tasa por tamano de muestra:
    si dos franjas tienen intervalos que se solapan, la diferencia entre ellas
    no es concluyente.</p>
    """


def tabla_auditoria_html(aud: Auditoria) -> str:
    filas = []
    for etiqueta, valor, tono in aud.lineas():
        clase = f' class="{tono}"' if tono else ""
        filas.append(f"<tr{clase}><td>{etiqueta}</td><td class=num>{valor:,}</td></tr>")
    return f"<table class=compacta><tbody>{''.join(filas)}</tbody></table>"


def escribir_html(
    ruta: str,
    fig: go.Figure,
    *,
    titulo: str,
    subtitulo: str,
    rank: pd.DataFrame,
    aud: Auditoria,
    minimo: int,
    esquema: Esquema,
    mezcla: pd.DataFrame,
    advertencias: Iterable[str],
    ruta_csv: str,
) -> None:
    # plotly.js va EMBEBIDO (no por CDN) a proposito: el HTML pesa ~4 MB pero
    # abre sin internet y se puede enviar por correo. Con "cdn" el grafico sale
    # en blanco en cualquier PC sin salida a cdn.plot.ly.
    cuerpo = fig.to_html(full_html=False, include_plotlyjs=True,
                         config={"displaylogo": False, "responsive": True})
    avisos = "".join(f'<li>{a}</li>' for a in advertencias)
    bloque_avisos = f'<ul class="avisos">{avisos}</ul>' if avisos else ""

    mezcla_html = ""
    if not mezcla.empty:
        total = mezcla["gestiones"].sum()
        filas = "".join(
            f"<tr><td>tipogestion_id {int(r['tipo'])}</td>"
            f"<td class=num>{r['gestiones']:,.0f}</td>"
            f"<td class=num muted>{r['gestiones'] / total * 100:.1f}%</td></tr>"
            for _, r in mezcla.iterrows()
        )
        mezcla_html = (
            "<h3>Mezcla de canales en las campanas elegidas</h3>"
            f"<table class=compacta><tbody>{filas}</tbody></table>"
            f"<p class=nota>El grafico solo incluye {sorted(TIPOS_GESTION)}. "
            "Verifica contra el catalogo que todos sean telefonicos: manual, "
            "predictivo e IVR tienen curvas horarias distintas y aqui van sumados.</p>"
        )

    html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo}</title>
<style>
  :root {{
    --superficie: {SUPERFICIE}; --plano: #f9f9f7; --tinta: {TINTA};
    --tinta-sec: {TINTA_SEC}; --mute: {TINTA_MUTE}; --rejilla: {REJILLA};
    --bueno: {ESTADO_BUENO}; --critico: {ESTADO_CRITICO};
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--plano); color: var(--tinta);
    font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  .wrap {{ max-width: 1180px; margin: 0 auto; padding: 28px 20px 56px; }}
  h1 {{ font-size: 21px; margin: 0 0 4px; letter-spacing: -.01em; }}
  h2 {{ font-size: 16px; margin: 32px 0 10px; }}
  h3 {{ font-size: 14px; margin: 22px 0 8px; color: var(--tinta-sec); }}
  .sub {{ color: var(--tinta-sec); margin: 0 0 18px; font-size: 13px; }}
  .card {{ background: var(--superficie); border: 1px solid rgba(11,11,11,.10);
    border-radius: 10px; padding: 14px; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; align-items: start; }}
  @media (max-width: 860px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px;
    font-variant-numeric: tabular-nums; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--rejilla); }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: .04em;
    color: var(--mute); font-weight: 600; }}
  td.num, th.num {{ text-align: right; }}
  td[muted] {{ color: var(--mute); }}
  tr.mejor td {{ background: rgba(12,163,12,.07); }}
  tr.critico td:first-child::before {{ content: "! "; color: var(--critico); font-weight: 700; }}
  tr.bueno td {{ font-weight: 600; }}
  table.compacta td {{ padding: 4px 8px; }}
  .nota {{ font-size: 12px; color: var(--mute); margin: 8px 0 0; }}
  .avisos {{ margin: 0 0 18px; padding: 12px 14px 12px 30px; font-size: 13px;
    background: #fff8e6; border: 1px solid #f0dca8; border-radius: 8px; color: #5c4a12; }}
  .avisos li + li {{ margin-top: 5px; }}
  .leyenda {{ font-size: 12px; color: var(--mute); margin-top: 10px; }}
  code {{ background: #f0efec; padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
</style></head>
<body><div class="wrap">
  <h1>{titulo}</h1>
  <p class="sub">{subtitulo}</p>
  {bloque_avisos}
  <div class="card">{cuerpo}
    <p class="leyenda">Las celdas sin pintar son franjas sin dato suficiente
    (menos de {minimo} gestiones para una tasa). Un dia marcado <b>D</b> es
    domingo y <b>F</b> feriado.</p>
  </div>

  <h2>Mejores rangos horarios por tasa de contacto</h2>
  <div class="card">{tabla_ranking_html(rank, minimo)}</div>

  <div class="grid" style="margin-top:18px">
    <div><h2>Auditoria del dato</h2><div class="card">{tabla_auditoria_html(aud)}
      <p class=nota>Si alguna linea marcada con <b>!</b> no es cero, el grafico
      no cubre toda la operacion.</p></div></div>
    <div><h2>Esquema y canales</h2><div class="card">
      <h3>Columna <code>hora_inicio</code></h3>
      <p class=nota>Tipo detectado: <code>{esquema.tipo_hora_inicio}</code>.</p>
      {mezcla_html}
    </div></div>
  </div>

  <p class="nota" style="margin-top:24px">
    Agregado exportado a <code>{os.path.basename(ruta_csv)}</code> —
    generado el {datetime.now().strftime('%d/%m/%Y %H:%M')}.
  </p>
</div></body></html>"""
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(html)


# ---------------------------------------------------------------------------
# Menu interactivo
# ---------------------------------------------------------------------------
def elegir_campanas(engine, carteras: Sequence[int], meses_atras: int) -> tuple[list[int], str, str]:
    print("\n" + "-" * 66)
    print("  SELECCIONA CARTERA(S)")
    print("-" * 66)
    df_cart = listar_carteras(engine, carteras)
    if df_cart.empty:
        raise SystemExit("No hay carteras con campanas para los ids configurados.")

    mapa = {str(i + 1): row for i, (_, row) in enumerate(df_cart.iterrows())}
    for k, row in mapa.items():
        print(f"  {k}. [{row['idCartera']}] {row['nombre']}")
    elegidas = pedir_opcion("\n  Cartera(s) separadas por coma: ", mapa)
    cartera_ids = [int(r["idCartera"]) for r in elegidas]

    print("\n" + "-" * 66)
    print(f"  SELECCIONA CAMPANA(S)  (con actividad en los ultimos {meses_atras} meses)")
    print("-" * 66)
    df_camp = listar_campanas(engine, cartera_ids, meses_atras)
    if df_camp.empty:
        raise SystemExit("Ninguna campana de esas carteras tiene gestiones recientes.")

    mapa_c: dict[str, object] = {}
    for i, (_, row) in enumerate(df_camp.iterrows()):
        mapa_c[str(i + 1)] = row
        print(
            f"  {i + 1}. [{row['idCampana']}] {row['nombre']}  ({row['cartera']})"
            f"  {row['desde']} -> {row['hasta']}  {int(row['gestiones']):,} gest."
        )
    clave_todas = str(len(mapa_c) + 1)
    print(f"  {clave_todas}. Todas las listadas")
    mapa_c[clave_todas] = "__TODAS__"

    elegidas_c = pedir_opcion("\n  Campana(s) separadas por coma: ", mapa_c)
    if any(isinstance(x, str) and x == "__TODAS__" for x in elegidas_c):
        ids = [int(x) for x in df_camp["idCampana"]]
        nombres = [str(n) for n in df_camp["nombre"]]
    else:
        ids = [int(r["idCampana"]) for r in elegidas_c]
        nombres = [str(r["nombre"]) for r in elegidas_c]

    if len(nombres) <= 2:
        titulo = " y ".join(nombres)
    else:
        titulo = f"{nombres[0]} y {len(nombres) - 1} campanas mas"
    return ids, titulo, sanear_nombre("_".join(nombres[:2]))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Mapa de calor de horas pico: dia del mes x rango horario, un panel por mes.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--campanas", help="ids de campana separados por coma (modo no interactivo)")
    p.add_argument("--carteras", help=f"ids de cartera del menu (por defecto {list(CARTERAS_MENU)})")
    p.add_argument("--meses-atras", type=int, default=14,
                   help="antiguedad maxima de las campanas listadas en el menu")
    p.add_argument("--bin-horas", type=int, default=1, choices=(1, 2, 3, 4),
                   help="ancho del rango horario del eje Y, en horas")
    p.add_argument("--hora-min", type=int, help="hora inicial (por defecto: la del dato)")
    p.add_argument("--hora-max", type=int, help="hora final (por defecto: la del dato)")
    p.add_argument("--min-muestra", type=int, default=20,
                   help="gestiones minimas en una celda para calcular su tasa")
    p.add_argument("--top", type=int, default=10, help="franjas en el ranking")
    p.add_argument("--excluir-domingos", action="store_true")
    p.add_argument("--excluir-feriados", action="store_true")
    p.add_argument("--excluir-fallecidos", action="store_true",
                   help=f"no contar el codigo {FALLECIDO} como contacto efectivo")
    p.add_argument("--etiquetas", action="store_true",
                   help="escribir el valor dentro de cada celda (ilegible con muchos dias)")
    p.add_argument("--salida", help="carpeta de salida")
    p.add_argument("--no-abrir", action="store_true", help="no abrir el navegador al terminar")
    p.add_argument("--sin-autoinstalar", action="store_true",
                   help="no intentar instalar dependencias con pip")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def _ints(txt: str | None, defecto: Sequence[int]) -> list[int]:
    if not txt:
        return list(defecto)
    return [int(x) for x in re.split(r"[,\s]+", txt.strip()) if x]


def main(argv: Sequence[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s  %(message)s",
    )

    try:
        engine = get_engine()
    except Exception as exc:  # noqa: BLE001 - error de conexion, se reporta y sale
        log.error("No se pudo conectar a la base de datos: %s", exc)
        return 2

    try:
        esquema = inspeccionar_esquema(engine)
        log.info("Columna hora_inicio: tipo %s", esquema.tipo_hora_inicio)

        if args.campanas:
            campana_ids = _ints(args.campanas, ())
            titulo_campanas = f"{len(campana_ids)} campana(s): {', '.join(map(str, campana_ids))}"
            slug = sanear_nombre("campanas_" + "-".join(map(str, campana_ids[:4])))
        else:
            campana_ids, titulo_campanas, slug = elegir_campanas(
                engine, _ints(args.carteras, CARTERAS_MENU), args.meses_atras
            )
        if not campana_ids:
            log.error("No se selecciono ninguna campana.")
            return 1

        log.info("Extrayendo gestiones de %d campana(s)...", len(campana_ids))
        df_raw = traer_gestiones(engine, campana_ids, TIPOS_GESTION)
        if df_raw.empty:
            log.error("No hay gestiones para las campanas seleccionadas.")
            return 1

        agg, aud, hora_min, hora_max = preparar(
            df_raw,
            hora_min=args.hora_min,
            hora_max=args.hora_max,
            ancho_bin=args.bin_horas,
            excluir_domingos=args.excluir_domingos,
            excluir_feriados=args.excluir_feriados,
            excluir_fallecidos=args.excluir_fallecidos,
        )
        if agg.empty:
            log.error("Tras los filtros no queda ninguna gestion que graficar.")
            for etiqueta, valor, _ in aud.lineas():
                log.error("  %-52s %s", etiqueta, f"{valor:,}")
            return 1

        # Normalizacion por asesor, si el esquema lo permite.
        metricas = list(METRICAS)
        if esquema.columna_asesor:
            try:
                df_ase = traer_asesores(engine, campana_ids, TIPOS_GESTION, esquema.columna_asesor)
                df_ase["fecha"] = pd.to_datetime(df_ase["fecha"], errors="coerce")
                df_ase = df_ase.dropna(subset=["fecha", "hora"])
                df_ase["hora"] = df_ase["hora"].astype(int)
                df_ase["bin"] = hora_min + ((df_ase["hora"] - hora_min) // args.bin_horas) * args.bin_horas
                df_ase["periodo"] = df_ase["fecha"].dt.strftime("%Y-%m")
                df_ase["dia"] = df_ase["fecha"].dt.day
                # Suma de asesores-hora dentro del bin (aproximacion razonable
                # de la dotacion; no son asesores distintos por hora).
                ase = df_ase.groupby(["periodo", "dia", "bin"], as_index=False)["asesores"].sum()
                agg = agg.merge(ase, on=["periodo", "dia", "bin"], how="left")
                agg["gestiones_por_asesor"] = np.where(
                    agg["asesores"].fillna(0) > 0, agg["gestiones"] / agg["asesores"], np.nan
                )
                log.info("Normalizacion por asesor activa (columna `%s`).", esquema.columna_asesor)
            except Exception as exc:  # noqa: BLE001 - metrica opcional
                log.warning("No se pudo calcular gestiones por asesor: %s", exc)
                metricas = [m for m in metricas if m.clave != "gestiones_por_asesor"]
        else:
            log.info("Sin columna de asesor en `gestion`: se omite la metrica por asesor.")
            metricas = [m for m in metricas if m.clave != "gestiones_por_asesor"]

        agg = agregar_tasas(agg, args.min_muestra)
        rank = ranking_franjas(agg, args.min_muestra, args.bin_horas, args.top)

        try:
            mezcla = traer_mezcla_canales(engine, campana_ids)
        except Exception as exc:  # noqa: BLE001 - informativo
            log.warning("No se pudo leer la mezcla de canales: %s", exc)
            mezcla = pd.DataFrame()

        advertencias: list[str] = []
        if esquema.hora_es_datetime:
            advertencias.append(
                "<code>hora_inicio</code> es "
                f"<code>{esquema.tipo_hora_inicio}</code>: si su fecha puede diferir "
                "de <code>fecha_gestion</code> (gestion que cruza medianoche o "
                "registro diferido), el dia y la hora de una misma fila apuntan a "
                "momentos distintos y la celda queda mal ubicada. Verificalo antes "
                "de tomar decisiones de dotacion con este grafico."
            )
        if aud.sin_hora:
            advertencias.append(
                f"{aud.sin_hora:,} gestiones no tienen <code>hora_inicio</code> y "
                "quedaron fuera del grafico."
            )
        if aud.sin_fecha:
            advertencias.append(f"{aud.sin_fecha:,} gestiones no tienen fecha valida.")
        if aud.fuera_de_rango:
            advertencias.append(
                f"{aud.fuera_de_rango:,} gestiones caen fuera del rango "
                f"{hora_min:02d}:00–{hora_max:02d}:59 y no se grafican. "
                "Usa <code>--hora-min</code> / <code>--hora-max</code> para ampliarlo."
            )
        if aud.sin_resultado:
            advertencias.append(
                f"{aud.sin_resultado:,} gestiones no tienen resultado catalogado: "
                "cuentan como esfuerzo pero nunca como contacto, asi que bajan la tasa."
            )
        if aud.fallecidos and not args.excluir_fallecidos:
            advertencias.append(
                f"El codigo {FALLECIDO} (fallecido) esta dentro del rango de contacto "
                f"efectivo: {aud.fallecidos:,} gestiones lo tienen y hoy cuentan como "
                "contacto. Usa <code>--excluir-fallecidos</code> si no quieres eso."
            )
        n_periodos = agg["periodo"].nunique()
        if n_periodos > 1:
            advertencias.append(
                f"La seleccion abarca {n_periodos} meses: cada uno tiene su propio panel. "
                "No se suman entre si."
            )

        fig = construir_figura(
            agg,
            ancho_bin=args.bin_horas,
            hora_min=hora_min,
            hora_max=hora_max,
            minimo=args.min_muestra,
            metricas=metricas,
            etiquetas=args.etiquetas,
        )

        carpeta = args.salida or os.path.join(DATA_ROOT, "Reportes_Automatizados")
        os.makedirs(carpeta, exist_ok=True)
        sello = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = os.path.join(carpeta, f"Horas_Pico_{slug}_{sello}")
        ruta_html, ruta_csv = base + ".html", base + ".csv"

        agg.to_csv(ruta_csv, index=False, encoding="utf-8-sig", float_format="%.4f")

        periodos_txt = ", ".join(
            f"{MESES_ES[int(p.split('-')[1])]} {p.split('-')[0]}"
            for p in sorted(agg["periodo"].unique())
        )
        escribir_html(
            ruta_html,
            fig,
            titulo="Horas pico de gestion",
            subtitulo=(
                f"{titulo_campanas} · {periodos_txt} · franjas de {args.bin_horas} h "
                f"entre {hora_min:02d}:00 y {hora_max:02d}:59 · "
                f"muestra minima {args.min_muestra} gestiones por celda"
            ),
            rank=rank,
            aud=aud,
            minimo=args.min_muestra,
            esquema=esquema,
            mezcla=mezcla,
            advertencias=advertencias,
            ruta_csv=ruta_csv,
        )

        print("\nListo.")
        for etiqueta, valor, _ in aud.lineas():
            print(f"  {etiqueta:<52} {valor:>12,}")
        if not rank.empty:
            mejor = rank.iloc[0]
            print(
                f"\n  Mejor franja por tasa de contacto: {mejor['franja']} "
                f"({mejor['tasa_contacto']:.1f}%, IC 95% {mejor['ic_bajo']:.1f}-{mejor['ic_alto']:.1f}%, "
                f"n={int(mejor['gestiones']):,})"
            )
        print(f"\n  HTML: {ruta_html}\n  CSV : {ruta_csv}")

        if not args.no_abrir:
            try:
                webbrowser.open("file://" + os.path.realpath(ruta_html))
            except Exception as exc:  # noqa: BLE001 - abrir el navegador es opcional
                log.warning("No se pudo abrir el navegador: %s", exc)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
