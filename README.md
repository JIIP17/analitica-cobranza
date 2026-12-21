# Analítica de cobranza

Colección de herramientas de analítica de cobranza escritas por **Jose Luis Lipa Cerna** (Científico de Datos)
durante su trabajo en una empresa de cobranza de Lima. Es el código real, reorganizado por tema y **anonimizado**:
no hay datos de clientes, claves, hosts ni nombres de la empresa, de sus carteras ni de su personal.
Parte del código se desarrolló con asistentes de IA bajo su dirección.

> **Aviso.** Los nombres reales se cambiaron por nombres genéricos de **una sola palabra**, que conservan las
> mayúsculas del original (`Cartera_A`, `CARTERA_A`, `cartera_a`; `Asesor_01`, `Supervisor`, `Analista`; `Crm_Sistema`,
> `bd_crm`, `bd_historico`). Así el código se comporta igual que el original: una comparación como
> `cartera.upper() == "CARTERA_A"` sigue funcionando. Los documentos, teléfonos, correos e IP son ficticios y distintos
> entre sí; en las rutas, la cuenta de Windows y la carpeta personal pasan a `usuario` o `Analista`, y las claves salen de variables
> de entorno. El código no corre tal cual contra una base real: muestra cómo se resolvió cada problema.

Repositorio hermano: **[motor-priorizacion](https://github.com/JIIP17/motor-priorizacion)**, el motor de
priorización nocturna empaquetado como proyecto independiente.

## Mapa de carpetas

| Carpeta | Qué hay | Herramientas destacadas |
|---|---|---|
| `01_etl_cargas/` | Cargas y ETL hacia MySQL | `cargador_cartera_b/`: cargador en Docker de asignaciones y pagos desde Excel protegidos (normaliza cabeceras, valida y hace *upsert* de deudores, obligaciones, teléfonos y correos) · `base_historica/`: base MySQL en Docker para el histórico de IVR, SMS y marcador, con su cargador en Python, esquema SQL y validación · `ingesta_cartera_a/`: ingesta cruda de IVR, predictivo y SMS a parquet · `cargas_crm/`: sincronización de campañas y extracción de compromisos y pagos · `insercion_cuentas/`: inserción y reversión controladas de cuentas |
| `02_limpieza_calidad/` | Limpieza y calidad de datos | `limpieza_bases/`: horas mal registradas, dominios de correo y limpieza histórica |
| `03_analisis_carteras/` | Análisis por cartera y mes | `negociaciones_y_pagos/`: negociaciones, recupero por año de mora y comparativos |
| `04_dashboards_estrategia/` | Dashboards de estrategia | `paquete_estrategia_equipo/`: pipeline diario del equipo (`master_strategy.py`, alarmas, pagos, teléfonos, correos, SMS) + **Dashboard de Estrategia** en Flask/JS · `evolucion_cuadrantes/`: evolución de pagos por cuadrante y desempeño del modelo · `composicion_cartera/`: composición de la cartera por tipificación · `dashboard_predictivo/` · `evaluacion_por_rango/` · `evaluacion_por_prioridad/`: avance diario de las listas P1-P4 contra lo gestionado y lo pagado · `dashboard_estrategia_cartera_a/` (generadores HTML por mes) |
| `05_kpi_reportes/` | KPI y reportes | `kpi_gestiones_diaria/`: informe diario de KPI por asesor (contactabilidad, compromisos, recaudo) con semáforo · `reportes_gestion/`: hora pico con intervalos de Wilson, auditoría de llamadas entrantes, reporte híbrido de gestiones |
| `06_validaciones_auditoria/` | Validaciones y auditoría | `validacion_reparto/`: auditoría de campañas contra el reparto del banco por fases · `verificaciones_cobranza/`: cancelaciones, cosechas faltantes, pagos y cruce de prioridades |
| `07_modelos_priorizacion/` | Modelos y priorización | `motor_nocturno/`: priorización nocturna en producción (motor, scoring de teléfonos, escritura en BD con restauración) · `motor_priorizacion_v1/`: versión anterior · `modelo_cartera_a/`: modelo XGBoost en Docker con controles, escritura y aviso de fallas · `modelo_cartera_a_versiones/`: versiones del modelo con sus pruebas de reglas · `entrenamiento_cartera_a/`, `panel_cartera_a/`, `simulacion_prioridades/`, `pruebas_motor/`, `calificacion_cartera_b/` |
| `08_telefonos_contactabilidad/` | Teléfonos y contactabilidad | `telefonos_cartera_a/`, `telefonos_y_mensajes/`, `ilocalizados/`: scoring y depuración de teléfonos, DNI sin teléfono, SMS personalizados, correos de campaña, reglas para ilocalizados |
| `09_utilidades/` | Utilidades | `consultas/`: consultas rápidas a la base |

Las carpetas con scripts sueltos traen su propia copia de `db_config.py` (conexión) y `cartera_config.py`
(catálogo de carteras), para que los `import` funcionen sin tocar el `PYTHONPATH`.

## Stack
Python (pandas, NumPy, SQLAlchemy, PyMySQL, scikit-learn, XGBoost, Flask, openpyxl), SQL/MySQL 8, PowerShell y
.bat (tareas programadas y lanzadores), Docker y docker-compose, HTML/CSS/JavaScript (dashboards) y Power BI
(las reglas de varios indicadores replican las del tablero de Power BI).

## Cómo correrlo
1. Python 3.11 o superior. En cada herramienta: `pip install -r requirements.txt` (si lo trae).
2. Copia `.env.example` como `.env` en la carpeta de la herramienta y pon tus valores (base MySQL propia y
   carpeta de datos `EMPRESA_DATA_ROOT`). Ningún `.env` se sube: está en `.gitignore`.
3. Ejemplos que se pueden probar:
   - `07_modelos_priorizacion/modelo_cartera_a_versiones/v1.2.0_regla_campana/prueba_regla_campana.py` y
     `v1.3.0_seguimiento/prueba_seguimiento.py`: comparan una regla nueva contra la anterior; necesitan una carpeta de
     datos de prueba y el modelo entrenado (ver su docstring).
   - `01_etl_cargas/base_historica/pruebas/prueba_cargador.py`: prueba del cargador con datos falsos contra un
     MySQL desechable (`docker compose up` en `base_historica/`).
   - `04_dashboards_estrategia/paquete_estrategia_equipo/Dashboard de Estrategia/app.py`: `python app.py` abre el
     dashboard en `http://localhost:5000`; acepta las carpetas de estrategia en CSV que genera `master_strategy.py`.
4. El resto necesita una base MySQL con el esquema del CRM (tablas `obligacion`, `gestion`, `pago`, `compromiso`,
   `telefono`…); `01_etl_cargas/base_historica/sql/` muestra las tablas
   y columnas que se usan.

Todos los archivos Python (226 `.py` y 2 `.pyw`) compilan con `python -m py_compile`, todos los `.ps1` pasan el analizador de PowerShell y los `.js`
pasan `node --check`. Las cifras reales del negocio no están en el repo. Los informes puntuales de cada análisis (EDA, análisis numerados,
extracciones por rondas y la auditoría del modelo) se quitaron, porque estaban hechos de esas cifras; quedan las
herramientas. En lo que queda, los montos y conteos de las corridas reales dicen `S/ X` o `N`, y las validaciones de
cuadre leen sus totales esperados de variables de entorno (`ESPERADO_*`). Se conservan los porcentajes, los umbrales de
las reglas, las métricas de los modelos y los datos sintéticos de las pruebas. Las claves dicen `<OCULTO>`.

## Qué enseñó el EDA de una cartera comprada (resumen, sin cifras)

- La mayor pérdida del embudo de gestión está entre el **contacto directo y el compromiso**, no en conseguir el contacto.
- Lo que más separa a quien paga es **cómo vino la cartera** (cosecha, banco de origen, producto, días de atraso de
  origen, tipo de crédito SBS), más que las características del deudor. Se midió con el valor de información (IV) a 6 meses.
- La antigüedad del castigo parecía fuerte, pero casi todo su peso venía de los bancos **sin fecha de castigo real**:
  sin ese grupo es débil.
- Modelos de referencia sin optimizar (gradient boosting, random forest, regresión logística) con validación cruzada:
  el boosting y el bosque quedaron por delante de la logística.
- Se fijaron términos comunes para el equipo: tasa de pago a 6 meses solo con operaciones maduras, recupero con el
  recaudo topado al capital, y «sin dato» cuando no hay dato (nunca se estima).

## Licencia
MIT © 2026 Jose Luis Lipa Cerna. Ver `LICENSE`.

---

## English summary

**Debt-collection analytics toolkit** written by Jose Luis Lipa Cerna (Data Scientist, Lima, Peru): the real code from
a collections-analytics job, reorganized by topic and **anonymized** (no client data, credentials, hosts, or company,
portfolio or staff names; portfolios are `Cartera_A`, `Cartera_B`, `Cartera_C`…; real business figures and the one-off analysis reports were removed). Part of the code was developed with AI assistants under his direction. It covers ETL and loaders (Dockerized Excel loader,
MySQL history base), data cleaning, negotiation and payment analyses (plus a figure-free EDA summary in this README), strategy dashboards (Flask + JS), daily KPI
reports, assignment checks, nightly prioritization models (XGBoost, phone scoring, safe DB write-back),
and phone contactability tools. Stack: Python, pandas, SQL/MySQL, PowerShell, Docker, HTML/JS, Power BI.
Each tool reads its settings from a local `.env` (see `.env.example`). Sibling repo:
[motor-priorizacion](https://github.com/JIIP17/motor-priorizacion). MIT license.
