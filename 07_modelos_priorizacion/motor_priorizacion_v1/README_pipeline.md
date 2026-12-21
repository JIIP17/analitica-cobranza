# Pipeline de Priorización de Cobranza — Guía

Última actualización: 03-10-2026 (motor v2.1, 03 v2 con herramientas alternas y auditoría de 01, 02 y 03).
La versión anterior de esta guía está en `_to_delete\README_pipeline.md.bak_20261003`.

---

## 1. Flujo diario: un solo comando

```
python run_pipeline.py
```

Corre tres pasos en orden y se detiene si uno falla:

| Paso | Script | Qué hace | Qué deja |
|---|---|---|---|
| 1 | `master_strategy.py` | Extrae de la BD las carteras de `CARTERAS_GLOBALES` (19 Cartera_C, 50 CARTERA_B Castigo, 44 CARTERA_B Activa) con `alarmas.py`, `pagos.py` y `telefonos1.py`. | Carpeta `Estrategia DD-MM (id-Cartera)` dentro de la carpeta de cada cartera, con `telefono_manejo.csv`, `Pagos.csv` y `Alarmas.csv`. |
| 2 | `00_motor_priorizacion.py` (v2.1) | Prioriza los **clientes** de Cartera_C (19) y CARTERA_B (50), cada cartera con sus propios modelos. CARTERA_B Activa queda fuera a propósito (ver `cartera_config.py`). | En la carpeta del día: `telefono_manejo_scoring.csv`, `reporte_motor_<CARTERA>.txt`, `motor_importancia_<CARTERA>.png` y `modelo_*_<CARTERA>.json`. En la carpeta de la cartera: `scoring_motor_<CARTERA>.csv` y la carpeta `_cache_motor`. |
| 3 | `03_scoring_telefonos.py` (v2) | Ordena los **teléfonos** de cada cliente (19, 50 y 44): ¿en qué número contesta una persona? Usa la BD y, desde la v2, los resultados del IVR de `Reportes_Automatizados`. | En la carpeta del día: `telefono_manejo_scoring_tel.csv` (base + cuadrantes + `Score_Numero` + `Rank` + `Estado_HT`), `clientes_sin_telefono_vivo_<CARTERA>.csv` y `sustento_limpieza_<CARTERA>.csv`. En la carpeta de la cartera: `historico_telefonos_<CARTERA>.csv` e `historico_consolidado_<CARTERA>.csv`. |

Tiempos de referencia (corrida del 01-10): paso 1 ≈ 35 min (casi todo es la extracción
de Cartera_C), paso 2 ≈ 2–4 min, paso 3 ≈ 2 min. La primera corrida de la v2.1 tarda
varios minutos más porque arma `_cache_motor`; en Cartera_C el motor usa hasta ~3.6 GB
de RAM. Con `pip install pyarrow` la lectura es bastante más rápida (sin él igual funciona).
La primera corrida del 03 v2 lee todos los reportes HT de los últimos 90 días (≈1 min; más rápido
con `pip install python-calamine`) y deja la carpeta `Reportes_Automatizados\_cache_ht`; después
solo lee los reportes nuevos.

Los scripts del motor y del 03 se pueden correr solos para una cartera:
`python 00_motor_priorizacion.py CARTERA_C` y `python 03_scoring_telefonos.py CARTERA_C`
(siempre en ese orden: el 03 lee la salida del motor).

---

## 2. Qué archivo lee cada tablero

- **`dashboard_masivo`** (opción "cargar ruta"): lee `telefono_manejo_scoring_tel.csv` de la
  carpeta del día (si no existe, `telefono_manejo.csv`). Filtra por cuadrante P1–P4
  (`Cuadrante_Cobranza`, sale del paso 2) y por `Rank` del teléfono (sale del paso 3).
  Si falla el paso 3 no hay filtro de Rank; si falla el paso 2 no hay cuadrantes.
  Desde el 03-10 tiene el filtro **Resultado IVR** (columna `Estado_HT` del paso 3): IVR CONTESTO,
  SIN RESULTADO IVR, IVR INVALIDO (TUVO CONTACTO) e IVR INVALIDO. Para SMS e IVR marcar las dos
  primeras. Con una base vieja (sin `Estado_HT`) el filtro dice "Sin datos en base" y no afecta
  nada. Los formatos de exportación no cambiaron (tampoco "General (Todo)").
  Desde el 05-10 tiene el filtro **Cliente nuevo vs campaña anterior** (columna `NUEVO`, solo CARTERA_B
  Castigo): "SI" si el cliente no estaba en la campaña anterior de la 50. Lo calcula `telefonos1.py`
  y va como última columna; en otras carteras o en bases viejas dice "Sin datos en base". Los
  exports no llevan la columna (TAREA-038).
- **`Dashboard de Estrategia\dashboard_estrategias.html`**: la base se sube a mano
  (`telefono_manejo_scoring.csv` o `telefono_manejo_scoring_tel.csv` del día). Los cuadrantes
  salen de `Cuadrante_Cobranza`.

---

## 3. Scripts — qué es qué

### Diarios (los corre `run_pipeline.py`)

`master_strategy.py` (→ `alarmas.py`, `pagos.py`, `telefonos1.py`), `00_motor_priorizacion.py`,
`03_scoring_telefonos.py`.

### Configuración (no renombrar)

`cartera_config.py` (carteras, carpetas y los textos de cuadrante que lee el dashboard),
`db_config.py` y `.env` (conexión y `EMPRESA_DATA_ROOT`).

### Ocasionales, a mano

| Script | Para qué |
|---|---|
| `grafica_hora_pico.py` | Mejores horas para llamar: tasa de contacto por día y franja horaria, desde la BD. |
| `reporte_gestiones_hibrido.py` | Reporte de gestiones de herramientas alternas (IVR, predictivo, SMS, WhatsApp) para Cartera_C; deja los archivos en `Reportes_Automatizados`. **El 03 v2 lee esos reportes**: mientras se sigan generando y queden en esa carpeta (o sus subcarpetas por mes), el ranking aprende del IVR. |

### Retirados (en `_to_delete`)

- `01_eda_profiling.py` se movió a `_to_delete` el 03-10: perfil exploratorio de un archivo que no
  era parte del flujo ni lo usaba nada (último uso 27-05). Para revisar una base nueva basta abrirla
  o pedir el análisis.
- `02_time_series_model.py` se movió a `_to_delete` el 03-10: sus gráficos no medían lo que decían
  (78% de los "pares" eran dos teléfonos del mismo día y en el 98% el código no cambiaba entre
  cortes; los "días de espera" eran la distancia entre carpetas). Para horas usar `grafica_hora_pico.py`.

---

## 4. Motor v2.1 (paso 2) — qué calcula

Columnas que agrega a `telefono_manejo_scoring.csv`:

- `p_pago`, `p_negociacion`, `p_contacto`: probabilidades calibradas (no infladas).
- `valor_esperado` = p_pago × monto de campaña; `valor_negociacion` = p_negociacion × monto.
- `En_Seguimiento` = 1 si la cuenta tiene negociación activa o alarma pendiente.
- `Cuadrante_Cobranza` (mismos textos de siempre) y `Cuadrante_Motivo` (por qué cayó ahí).

Cuadrantes:

- **P1 · Gestión Manual:** 20% de mayor `valor_negociacion` + toda cuenta en seguimiento. En
  Cartera_C el P1 tiene tope de 20,000 cuentas (`P1_MAX_CUENTAS` en el motor): es la lista del
  predictivo de la semana. Ahí no hay estrategia manual; la gestión manual focalizada es solo
  para las cuentas en seguimiento (negociación o alarma), que se ven en `En_Seguimiento` y
  `Cuadrante_Motivo`. Backtest jul-set: las 20 mil de mayor valor juntan 66% de las negociaciones
  nuevas y 59% de los pagos del mes (las 10 mil, 55% y 51%; el 20% completo, 77% y 69%).
- **P2 · Gestión Mixta (Predictivo/IVR):** del 20% al 40% (en Cartera_C, desde la cuenta 20,001 hasta el 40%).
- **P3 · Barrido Automático:** del 40% al 70%.
- **P4 · Cobertura Básica:** el 30% de menor valor y las cuentas sin valor. Se gestionan igual: el banco exige
  cobertura de toda la cartera. Hasta el 07-10-2026 se llamaba "No Contactar (Efecto Negativo)".

Entrena con la foto de inicio de cada mes cerrado y los pagos del mes completo; corre cada
cartera por separado. El detalle y la validación están en la cabecera del script y en los
informes de `CARTERA_B\_Analisis_Motor_Mayo_Setiembre` y `CARTERA_C\_Analisis_Motor_Junio_Setiembre`.

`reporte_motor_<CARTERA>.txt` mide el último mes cerrado fuera de tiempo: número de eventos,
AUC con intervalo de confianza y comparación contra la regla simple por `Tipo_InicioGestion`.
Con pocos eventos el intervalo es ancho; no se reporta Accuracy (con pago < 1% engaña).

Pruebas sin tocar las carpetas del día: `MOTOR_OUT_DIR`, `MOTOR_HASTA`, `MOTOR_CACHE_DIR`,
`MOTOR_SIN_TELEFONOS` (ver la cabecera del script).

---

## 5. Scoring de teléfonos (paso 3, v2) — qué calcula

- Escalera por teléfono según `MejorEstadoContacto` de la BD: 1 titular contesta, 2 tercero
  contesta, 3 línea viva sin identificar, 6 virgen (sin dato), 4 apagado, 5 no ingresa.
  `Score_Numero` (0–100) va por bandas de esa escalera; dentro de cada banda ordena un modelo
  (`p_alcance`) entrenado solo con teléfonos ya marcados. `Rank` 1 = el número a marcar primero.
- **Nuevo en la v2 (herramientas alternas):** lee los reportes de `Reportes_Automatizados`
  (últimos 90 días) y por número:
  - Si el IVR contestó, los escalones 4–6 suben a "3. Línea viva". Backtest (reglas al 31-08,
    resultados de setiembre): en los N clientes donde ese número pasó a Rank 1, contestó el IVR
    53.6% contra 28.0% del Rank 1 anterior.
  - Si el IVR lo dio por inválido ("revisar número") y no contestó después, **no se mueve**: se anota
    en `Estado_HT`. Se probó bajarlo al fondo y empeoraba (el siguiente número del cliente contestó
    1.4% contra 5.0% del inválido). Se puede activar con `HT_ESPERA_INVALIDOS = True` en el script.
  - `Estado_HT` dice lo último del IVR: "IVR contesto 29-09", "IVR invalido 22-09 (3 dias)", etc.
  - `clientes_sin_telefono_vivo_<CARTERA>.csv`: clientes con el Rank 1 inválido por IVR y ningún
    número con señal de vida, ordenados por cuadrante y deuda. Son para buscarles número nuevo
    (al 01-10 eran N en Cartera_C, el 22%).
- Lo que funciona: la escalera. En el IVR de setiembre contestó el 68% de los teléfonos "titular
  contesta" contra 47% de los Rank 1 vírgenes; dentro de un mismo cliente, el Rank 1 contestó el
  IVR en 47.5% de los casos y el resto de sus números en 5.7%.
- Lo que casi no aporta: entre teléfonos vírgenes el modelo `p_alcance` apenas ordena
  (AUC 0.52–0.58). Sus puntajes cambian un poco entre PCs (XGBoost): en CARTERA_B 02-10 el 5% de
  los Rank salió distinto en otra máquina.
- `python 03_scoring_telefonos.py CARTERA_C --sin-ht` corre como la v1 (verificado con CARTERA_B: misma
  salida celda por celda; lo mismo pasa si no encuentra la carpeta de reportes).

---

## 6. Pendientes y limitaciones

- **Teléfonos de Cartera_C:** casi la mitad de los Rank 1 que marca el IVR salen "revisar número" y
  los demás números de esos clientes son peores. El ranking ya no puede hacer más: la mejora está en
  conseguir números nuevos para la lista `clientes_sin_telefono_vivo_CARTERA_C.csv`.
- El 03 v2 aprende del IVR solo si se siguen generando los reportes de `reporte_gestiones_hibrido.py`
  en `Reportes_Automatizados`. Sin reportes funciona igual que la v1.
- Si el motor falla en una cartera, imprime el error pero termina con código 0 (la v1 hacía lo
  mismo): `run_pipeline.py` sigue y el 03 escribe `telefono_manejo_scoring_tel.csv` sin cuadrantes
  para esa cartera. Revisar la consola si el dashboard sale sin P1–P4.
- El año de cada carpeta se infiere de su fecha de modificación (motor y 03): si se mueven carpetas
  viejas a otro año puede salir mal.
- `historico_telefonos_CARTERA_C.csv` pesa 460 MB y crece ~115 MB por mes; el 03 lo lee y lo
  reescribe completo cada día.
- Si el 03 se corre con la ruta de una carpeta en vez del nombre de la cartera, usa otro histórico
  (`historico_telefonos_CARTERA_B-Castigo.csv` en vez de `historico_telefonos_CARTERA_B.csv`).
- `Dashboard de Estrategia` todavía muestra la etiqueta "Modelo Uplift"; el motor ya no usa uplift.
