# Panel del día 1 · versión de trabajo v2 · diccionario

**Archivo:** `panel_dia1_v2.csv` (una fila por campaña y deudor; N filas y 57 columnas; mayo a octubre de 2026).
**Scripts:** `panel_a1_lib.py` (armado y validación), `armar_panel_a1_v2.py` (arma, valida y guarda solo si no hay fallas)
y `pruebas_contrato_panel_v2.py` (17 casos que deben fallar o pasar). **Controles:** `controles_panel_v2.txt` y
`pruebas_contrato_panel_v2.txt`. **Roles y lista cerrada:** `roles_panel_v2.csv` y `lista_variables_A2_v1.txt`.
**Estado:** versión de trabajo de la fase A1. No se entrenó ningún modelo. Las versiones v0 y v1 se conservan.
**Reglas:** manifiesto v0.5 (`7mo_Manifiesto_Variables_Dia1.md`). Cada valor usa solo lo ocurrido y registrado hasta el
`corte` de su fila. **Datos personales:** ninguno; `deudor_id` es el id interno de Crm_Sistema.

## Qué cambia frente a la v1 (respuesta a RS4 y AS4, `reviews/ANALISIS-009.md` §19)
- **Capital de las altas sin carga** (N de octubre): sale del archivo de compra del banco, que no cambia, y ya no del
  valor actual de `obligacion` (R4-02). Para estas N el valor es el mismo salvo 1 centavo en una fila.
- **Antecedentes de pago** solo por fecha de registro: ya no dependen de la fecha de pago ni de la campaña actuales
  (R4-05, RS4-04). `pago_registrado_mes_hasta_corte` ahora es «registró un pago desde el día 1 del mes hasta el corte»
  (cambia en 2 filas).
- **Cuarentena explícita** (R4-01): pagos y operaciones en cuarentena salen de la etiqueta y de los antecedentes, y su
  monto queda aparte. Hoy solo el pago 360622. Las N operaciones que parecían cambiar de moneda tienen un dígito en la
  casilla de moneda en un mes; no cambian de moneda (ver §19 y la sensibilidad en `controles_panel_v2.txt`).
- **Desempate fijo** del último código de M-1: hora y luego `idGestion` (R4-08, RS4-06). No cambia ninguna fila.
- **Roles y lista cerrada** (RS4-05, R4-04): solo las 36 columnas de `lista_variables_A2_v1.txt` pueden entrar como
  variables en A2 v1.

## Roles
| Rol | Columnas | Uso |
|---|---|---|
| id | `campana_id`, `mes`, `deudor_id` | Identifican la fila; nunca son variables |
| corte | `corte` | Fin del día 1, o del día de llegada para las altas de los días 2–5 |
| segmento | `tipo_entrada` | `dia1` o `alta_dias_2_5`. Solo para informar resultados: en los meses de entrenamiento todos son del día 1 |
| filtro | `en_universo_eval`, `etiqueta_cerrada`, `tiene_op_cuarentena` | Qué filas se evalúan o entrenan |
| etiqueta | `recaudo_objetivo_soles` (principal), `pago_objetivo` (secundaria) | Resultado del mes (reglas de Analista) |
| control | `recaudo_antes_lista_soles`, `recaudo_cuarentena_soles`, `capital_desde_compra`, `capital_sin_fuente`, `lm_sin_dato` | Cuadres y cobertura; nunca son variables |
| en estudio | `descuento_texto_principal`, columnas `lm_` | Fuera de A2 v1: el descuento es texto sin regla de lectura; la variable 25 espera su rediseño (plan §12.14) |
| variable | las 36 de `lista_variables_A2_v1.txt` | Únicas que entran en X en A2 v1 |

## Columnas
| Columna | Qué es | Variable del manifiesto |
|---|---|---|
| `n_obligaciones`, `capital_soles`, `tramo_capital` | Obligaciones visibles al corte y su capital: carga del mes; para las altas sin carga, archivo de compra. Tramo de `telefonos1.py` | 1, 2, 3 |
| `capital_desde_compra`, `capital_sin_fuente` | Cuántas obligaciones tomaron el capital de la compra, y cuántas no tienen fuente con versión (hoy 0) | control |
| `cosecha_principal` | Cosecha de la obligación de mayor capital (empate: `op_key`) | 3 |
| `antiguedad_meses` | Meses desde la primera campaña (linaje incluido) de sus operaciones | 4 |
| `deuda_total_carga`, `deuda_vencida_carga`, `oferta_carga`, `oferta_min_carga`, `mora_max_carga` | Valores de la carga de inicio de mes; vacíos solo para las altas | 22 |
| `descuento_texto_principal` | Texto del descuento de la obligación principal (en estudio) | 22 |
| `mejor_cod_m1`, `mejor_cod_m2_m6`, `mejor_cod_hist` | Mejor código humano por período (1157 = sin gestión) | 6 |
| `fue_cpp_m1`, `fue_cpp_m2_m6` | Fue CPP (1113–1119) | 7 |
| `cd_m1`, `meses_con_cd_6m`, `dias_desde_ultimo_cd` | Contacto directo (1113–1124) | 8 |
| `intentos_m1`, `contactos_cd_m1`, `tasa_contacto_m1`, `intentos_3m` | Intentos y contactabilidad | 9 |
| `ultimo_cod_m1` | Último código del mes anterior (empate: `idGestion`) | 10 |
| `gestiones_mes_hasta_corte`, `mejor_cod_mes_hasta_corte` | Actividad del mes hasta el corte | 11 |
| `pago_alguna_vez`, `n_pagos_hist`, `dias_desde_ultimo_registro_pago`, `pago_registrado_m1`, `pago_registrado_mes_hasta_corte` | Pagos registrados hasta el corte (sin montos ni fecha de pago; los borrados cuentan mientras existieron; sin cuarentena) | 12, 13 |
| `n_compromisos_hist`, `n_compromisos_m1`, `dias_desde_ultimo_compromiso` | Compromisos: solo existencia y registro | 14 |
| `n_negociaciones_hist`, `n_negociaciones_m1`, `dias_desde_ultima_negociacion` | Negociaciones: solo existencia y registro | 17 |
| `lm_sin_dato`, `lm_listas_previas`, `lm_listas_m1`, `lm_listas_gestionado`, `lm_intentos_previos`, `lm_dias_desde_ultima_lista` | Listas manuales de campañas anteriores (en estudio; mismas reglas que la v1) | 25 |
| `tiene_op_cuarentena` | 1 si alguna obligación visible al corte está en cuarentena (hoy 0 en todas) | filtro |
| `recaudo_objetivo_soles`, `pago_objetivo` | **Etiqueta:** pagos de la campaña en Crm_Sistema posteriores al corte, registrados hasta la foto del día 5 del mes siguiente (TC 3.5), sin pagos en cuarentena | §4 |
| `recaudo_antes_lista_soles` | Pagos de la campaña anteriores al corte (aparte; usa registros posteriores al corte: nunca es variable) | §4, regla 3 |
| `recaudo_cuarentena_soles` | Pagos en cuarentena posteriores al corte (aparte) | §4, regla 5 |
| `etiqueta_cerrada` | 1 si la foto del día 5 ya pasó (octubre: 0) | §4 |

## Faltantes (para A2)
Los vacíos de `dias_desde_*` significan «nunca»; el de `tasa_contacto_m1`, «sin intentos en M-1». Las variables de la
carga solo faltan en las altas (octubre), que no están en los meses de entrenamiento. XGBoost usa su manejo de
vacíos; la regresión logística agrega un indicador y rellena con un valor fijado solo con los meses de entrenamiento.
Las categorías (`cosecha_principal`, códigos, `tramo_capital`) que no se vieron al entrenar van a «otra».
