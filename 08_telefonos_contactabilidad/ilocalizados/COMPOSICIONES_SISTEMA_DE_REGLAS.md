# Composiciones del sistema de reglas · Proyecto Cartera_A (cartera 57)

Registro de versiones del sistema de reglas (comparativo del XGBoost). Para modificar las reglas, crear una **Composición 3** abajo, sin borrar las anteriores.

Desde el 22-oct-2026 **ordena el XGBoost A2v2-XGB-20261022** (columna `prioridad`, la que se escribe en `obligacion`). Las reglas son solo comparativas.

**Decisión de Analista (26-oct-2026):** «todo va ser unicamente con el modelo XBOOST». No hay piloto 50/50 en noviembre. Las reglas siguen calculándose solo como registro (columna `prioridad_reglas` y `lista_ilocalizados_*.csv`): no ordenan ni eligen a nadie. Los 30 mejores Ilocalizados se eligen con el XGBoost: en el dashboard de Supervisor, «Tipo Inicio Gestión» = Ilocalizado y «Top N» = 30.

---

## Composición 1 · Puntaje simple (19–21 oct 2026) — columna `prioridad_reglas`
Ordenó P1–P4 del 20 al 21-oct. Desde el 22-oct es solo comparativo, en la lista de prioridades y la foto diaria.
- Escalera de 8 niveles por mejor resultado: (1) promesa de pago del mes, códigos 1114–1117; (2) 1118–1119; (3) CPP mes anterior; (4) CPP M-6..M-2; (5) contacto directo 1113–1124; (6) indirecto 1125–1132; (7) ≥1133 sin contacto; (8) 1157 sin gestión.
- Dentro de cada nivel se ordena por capital × 0.8^k.
- Cortes: P1 = 500, P2 = 20 % del total, P3 = 30 %, el resto P4. Score = 100·(1 − (posición − 1)/n).
- Código: `app_modelo_cartera_a\cartera_a\puntaje.py` (`puntaje_simple`, `prioridades`).
- Crítica de Analista (22-oct): demasiado básico, solo reordena lo que Crm_Sistema ya sabe y casi no distingue a los Ilocalizados.

## Composición 2 · Regla de Ilocalizados (desde el 22-oct-2026) — archivo `lista_ilocalizados_<campaña>_<fecha>.csv`
**Universo:** clientes con `Tipo_InicioGestion = 0` (según su operación de mayor capital) que no pagaron en el mes.

**Puntaje:** suma de pesos de pago de los criterios que cumple + 0.5 × suma de pesos de contacto. Se ordena de mayor a menor.

**Pesos:** log(razón de tasas), suavizado 0.5 y recortado a ±2. Pago entrenado con may–set 2026 y contacto con may–ago 2026; N Ilocalizados, N pagadores.

| # | Criterio | Pago | Contacto |
|---|---|---|---|
| 1 | Entró a la cartera hace 3 meses o menos | +1.480 | +0.118 |
| 2 | Antigüedad mayor a 12 meses | −1.170 | −0.227 |
| 3 | Hubo contacto directo alguna vez (mejor código ≤ 1124) | +0.496 | +1.611 |
| 4 | Solo contacto indirecto alguna vez (1125–1132) | +0.055 | +0.335 |
| 5 | Nunca gestionado (sin código o 1157) | +0.044 | −1.001 |
| 6 | Contacto directo en los últimos 6 meses | +0.624 | +1.674 |
| 7 | Último contacto directo hace 90 días o menos | +0.683 | +1.732 |
| 8 | Contacto indirecto el mes pasado | +0.402 | +1.041 |
| 9 | Intentado el mes pasado de 1 a 5 veces | +0.493 | +0.733 |
| 10 | Intentado más de 10 veces el mes pasado | −1.148 | +1.260 |
| 11 | Sin intentos en los últimos 3 meses | −0.319 | −1.188 |
| 12 | Ya gestionado este mes | +1.151 | +1.286 |
| 13 | Cosecha de alto pago (COD_DQ03, COD_FP02, CARTERA_E03, CARTERA_E04, CARTERA_E05) | +1.648 | +0.229 |
| 14 | Cosecha de bajo pago (COD_DQ01, COD_DQ02, CARTERA_G01, CARTERA_E01, CARTERA_E02) | −1.648 | −0.229 |
| 15 | Mora de 181 a 730 días | +1.016 | +0.526 |
| 16 | Mora mayor a 1,460 días | −0.850 | −0.339 |
| 17 | Capital S/ 1,001 a 15,000 | +0.635 | +0.179 |
| 18 | Capital mayor a S/ 15,000 | −0.598 | +0.497 |
| 19 | Capital hasta S/ 1,000 | −0.388 | −1.453 |
| 20 | Oferta de pago ≤ 30 % de la deuda | −0.702 | −0.559 |
| 21 | Más de una operación | +0.206 | +0.308 |
| 22 | Tuvo negociación alguna vez | +1.170 | +0.878 |

**Dónde se cambia:**
- Criterios: `app_modelo_cartera_a\cartera_a\ilocalizados.py`, función `criterios`.
- Pesos y factor de contacto (0.5): `app_modelo_cartera_a\cartera_a\pesos_ilocalizados.json`.
- Cualquier cambio altera la huella del código, y la imagen Docker se reconstruye sola en la siguiente corrida.
- Versión de análisis: `Proyecto_Cartera_A\ilocalizados_Equipo\regla_iloc.py` y `pesos_regla_ilocalizados.csv`.

**Salida por cliente:** posición, puntos de pago, puntos de contacto, criterios que suman, prioridad del XGBoost, probabilidad, capital, tramo y cosecha.

**Limitaciones conocidas (auditoría AS, 22-oct):**
- Mejora modesta y no concluyente: AUC de pago en set 0.65, frente a 0.62 del XGBoost; muestra chica.
- El peso de contacto mide contacto en el mismo mes, no la localización real. Hay que rehacerlo.
- Se quitó un criterio duplicado (compromiso/negociación).
- Las variables de contactabilidad de Agente_Ejecutor (ANALISIS-014) no mejoran la localización, y los conteos de teléfonos están en revisión por posible fuga (ANALISIS-014b).
- Candidato a sumar: el IVR, cuando tenga 3 meses de historial (hacia enero de 2027).

## Composición 3 · (pendiente)
**En pausa desde el 26-oct-2026** (decisión de Analista: todo con el XGBoost). Se conservan las ideas por si se retoma.

Ideas: rehacer la etiqueta de localización (contacto directo el mes siguiente, sin filtro de supervivencia), sumar el IVR y los teléfonos si ANALISIS-014b los valida, y recalcular los pesos con la regla M−2.
