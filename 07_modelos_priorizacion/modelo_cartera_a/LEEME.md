# Modelo de recaudo de Cartera_A (cartera 57) · app en Docker · manual de operación

**Orden:** ANALISIS-010 (despliegue; cronograma P1-E4) y ANALISIS-012 (escritura en `obligacion`). **Autor:** Equipo. **Fecha:** 20-oct-2026. **Versión:** 1.1.0.
**Estado:** lista para construir y probar en la PC de Analista. Puntaje **simple provisional** hasta que Analista apruebe el modelo.

## Qué hace cada noche
1. Busca en `bd_crm` la campaña vigente de la cartera 57 (solo `SELECT`).
2. Lee las obligaciones de la campaña, la carga del mes (`obligaciontemporal`), las gestiones, los pagos, los
   compromisos y las negociaciones de sus clientes.
3. Arma las 36 variables con las mismas reglas del panel A1 v2. Con el corte del día 1 dan exactamente lo mismo que
   `panel_Equipo\panel_dia1_v2.csv`: lo comprueba `pruebas\prueba_consistencia_panel.py`.
4. Puntúa a cada cliente que todavía no pagó en el mes:
   - **simple (hoy):** el puntaje de la simulación v2. Ordena por nivel (PP o CPP del mes, CPP en M-1, CPP en M-6..M-2,
     contacto directo, indirecto, resto) y dentro de cada nivel por capital. No es una probabilidad.
   - **modelo (cuando Analista lo apruebe):** probabilidad de pago, con `modelo\modelo_cartera_a.joblib`.
5. Ordena y reparte prioridades: P1 = 500 primeros, P2 = siguiente 20 %, P3 = siguiente 30 %, P4 = resto. Los que ya
   pagaron en el mes quedan como `PAGO_EN_EL_MES`.
6. Fija el grupo del piloto de cada cliente la primera noche que aparece, hasta el día 5 (`MODELO`, `CONTROL`, `AZAR`; hoy
   todos `MODELO` hasta que Analista apruebe el diseño del piloto). Los que llegan después del día 5 quedan `alta_tardia`.
7. Revisa controles. Si un control falla, **no publica la lista** y termina con código 4.
8. Guarda la lista, el detalle por obligación, la foto de la noche (nunca se sobrescribe) y `result.json`.

## Dos corridas al día (desde la versión 1.1.0)
| Corrida | Hora | Corte | Para qué | Escribe en la base |
|---|---|---|---|---|
| **Tarde** (`-Turno tarde`) | 16:15 | 16:00 del mismo día | Lista operativa: a las 17:00 Supervisor corre `master_strategy` y arma la estrategia del día siguiente con P1–P4 | **Sí**: `obligacion.prioridad` y `obligacion.Score`, solo la campaña vigente de la 57 |
| **Noche** (`-Turno noche`, la de siempre) | 23:00 | 23:59:59 | Registro para evaluar el modelo (mismo corte con el que se entrenó y se prueba octubre) | No |
Carpetas: la tarde guarda en `salidas\<modo>\<fecha>_tarde\` y la noche en `salidas\<modo>\<fecha>\`. Los grupos del piloto son
los mismos para las dos (`salidas\<modo>\estado\`).

## Escritura en `obligacion` (ANALISIS-012)
- Valores: `prioridad` = `P1`, `P2`, `P3`, `P4` o `PAGO_EN_EL_MES`; `Score` = 100 para el primero de la lista y baja hasta
  ~0 para el último (dos decimales; los que ya pagaron van sin Score). Todas las operaciones de un cliente llevan lo mismo.
- Usuario propio `cartera_a_escritura` (solo puede cambiar esas dos columnas). En el `.env`: `CARTERA_A_ESCRIBIR_OBLIGACION=si`,
  `DB_ESCRITURA_HOST` (servidor **principal**, el de la conexión `admin`: el `DB_HOST` de lectura es una réplica de solo
  lectura y rechaza escrituras con el error 1290), `DB_ESCRITURA_USER`, `DB_ESCRITURA_PASSWORD`.
- Cada vez: (1) comprueba que la campaña sea de la cartera 57; (2) guarda un respaldo de lo que había
  (`respaldo_obligacion_<campaña>_<fecha_hora>.csv` en la carpeta de la corrida; «None» = vacío); (3) en una sola
  transacción, vacía `prioridad`/`Score` de esa campaña, escribe los valores nuevos y verifica cuántos clientes quedaron
  en cada prioridad. Si no cuadra, **deshace todo** y la base queda como estaba (código 6).
- El código solo deja pasar `UPDATE obligacion SET prioridad … WHERE Campana_id = :c`; cualquier otra orden se rechaza.
- Comprobar en la base: `SELECT prioridad, COUNT(*) FROM obligacion WHERE Campana_id = <campaña> GROUP BY prioridad;`

## Qué NO hace
- No escribe en `bd_crm`, salvo `prioridad` y `Score` de la campaña vigente de la 57 en la corrida de la tarde con
  `-EscribirObligacion`. Todo lo demás es `SELECT`: el código rechaza cualquier otra consulta.
- No escribe la tabla `scoring_cod_ax`: está apagada hasta que Analista lo autorice (ver abajo).
- No manda mensajes ni cambia la estrategia de Crm_Sistema. No entrena modelos.

## Requisitos
- Docker Desktop (el mismo que usa `cargador-cartera_b-activa`).
- Red con IP autorizada para leer `bd_crm` (la de la oficina; no hace falta VPN).
- Un archivo `.env` en esta carpeta: copiar `.env.ejemplo` y completar con el **usuario de solo lectura** (mismas claves
  que `Scripts\db_config.py`). El `.env` nunca entra a la imagen (`.dockerignore`) ni se comparte.

## Primera vez (paso a paso)
En PowerShell, dentro de esta carpeta (`C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\app_modelo_cartera_a`):
1. **En seco, sin base:** `.\correr_modelo_cartera_a.ps1 -Modo prueba -Fuente csv -Corte 2026-10-18`. La primera vez
   construye la imagen (unos minutos). Debe terminar con código 0: N clientes (P1 500, P2 N, P3 N,
   P4 N, N que ya pagaron) y 2 alertas (N capitales en dólares distintos de la carga y N operaciones con un
   valor no válido en la casilla de moneda).
2. **Consistencia con el panel, dentro de la imagen:**
   `docker run --rm -v "C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A:/proyecto:ro" --entrypoint python cartera_a-modelo:v1 -B pruebas/prueba_consistencia_panel.py /proyecto`
   Debe terminar con «Consistente».
3. **En seco contra la base (solo lectura):** `.\correr_modelo_cartera_a.ps1 -Modo prueba -Corte 2026-10-18`. Comparar con
   el paso 1: clientes y prioridades deben ser parecidos (la base tiene datos más nuevos que los CSV de Agente_Ejecutor).
4. **Noche de ayer:** `.\correr_modelo_cartera_a.ps1 -Modo prueba`.

## Corrida diaria (con el OK de Analista)
Se programa a las 23:00 (Analista, 20-oct: a esa hora la PC está prendida). Si corre desde las 20:00 puntúa ese mismo día
(lo registrado hasta la hora de la corrida; lo de la última hora entra en la corrida siguiente); si corre antes, puntúa el
día anterior. El día 1 del mes se puntúa esa misma noche. Programarla en el Programador de tareas de Windows:
```
schtasks /Create /TN "Modelo Cartera_A diario" /SC DAILY /ST 23:00 /TR "powershell -NoProfile -ExecutionPolicy Bypass -File \"C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\app_modelo_cartera_a\correr_modelo_cartera_a.ps1\" -Modo oficial"
```
La PC tiene que estar encendida, con la sesión iniciada, Docker Desktop abierto y conectada a una red cuya IP acepte la
base (la de la oficina; no hace falta VPN). Desde otra red la corrida puede fallar con código 5 sin tocar la base.

**Corrida de la tarde (ANALISIS-012, Analista 20-oct):**
```
schtasks /Create /TN "Modelo Cartera_A tarde" /SC DAILY /ST 16:15 /TR "powershell -NoProfile -ExecutionPolicy Bypass -File \"C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\app_modelo_cartera_a\correr_modelo_cartera_a.ps1\" -Modo oficial -Turno tarde -EscribirObligacion"
```
Prueba a mano antes de programarla: `.\correr_modelo_cartera_a.ps1 -Modo prueba -Turno tarde` (solo archivos) y luego
`.\correr_modelo_cartera_a.ps1 -Modo prueba -Turno tarde -EscribirObligacion` (escribe en la base; en modo prueba no guarda grupos).

**Configurar o rehacer las tareas (otra laptop, o si alguien las borra) — 21-oct:**
`& "<ruta>\app_modelo_cartera_a\programar_tareas.ps1"` crea o actualiza las dos tareas ya bien configuradas (usa la ruta
donde está guardado, sirve en cualquier PC); `... -Revisar` solo muestra cómo están. **Ojo:** Windows crea toda tarea
nueva (con `schtasks`, «Crear tarea» o PowerShell sin ajustes) con «Iniciar solo si el equipo está conectado a la
corriente alterna» y «Detener si empieza a usar la batería» marcadas. Con la laptop a batería la tarea se salta
(resultado `2147946720` = 0x800710E0, «solicitud rechazada»; pasó la noche del 20-oct). El script las deja: corre con
batería, no se detiene y, si se perdió la hora, corre apenas se pueda. Si las creas con `schtasks` (arriba), corre
después `programar_tareas.ps1` o desmarca esas casillas a mano (Condiciones → Energía; Configuración → «Ejecutar la tarea
lo antes posible…»). Si el modelo pasa algún día a un servidor o a la nube, esto se reemplaza por el programador de ese
servidor y la laptop deja de importar; la lógica (horas 16:15/23:00 y argumentos) es la misma.

## Dónde mirar
| Qué | Dónde (dentro de `salidas\`) |
|---|---|
| Lista del día por cliente (CSV y Excel) | `oficial\<fecha>\lista_prioridades_<campaña>_<fecha>.csv` y `.xlsx` |
| Prioridad por obligación | `oficial\<fecha>\detalle_obligaciones_<campaña>_<fecha>.csv` |
| Estado, alertas y errores | `oficial\<fecha>\result.json` y `log.txt` |
| Foto de cada noche (variables y puntaje) | `oficial\fotos\foto_<campaña>_<fecha>.csv` (nunca se sobrescribe) |
| Grupo de cada cliente en el mes | `oficial\estado\grupos_<campaña>.csv` |
| Historial de corridas | `historial_corridas.csv` (una línea por corrida) |
Power BI puede leer directo la carpeta `salidas\oficial`.

## Códigos de salida
| Código | Qué pasó | Qué hacer |
|---|---|---|
| 0 | OK (revisar las alertas) | Nada |
| 1 | Error inesperado | Ver `errores` y `traza` en `result.json` |
| 3 | No hay campaña vigente de la 57 en esa fecha | Revisar si la campaña del mes ya está creada en Crm_Sistema |
| 4 | Falló un control: **no se publicó la lista** | Ver `errores` en `result.json` |
| 5 | No se pudo leer la base | VPN, `.env` o servidor |
| 6 | La lista salió en archivos, pero **no se escribió en `obligacion`** (la base quedó como estaba) | Ver `errores` en `result.json`: `.env` de escritura, permisos o verificación |
| 7 | El archivo del modelo no es válido | Revisar `modelo\modelo_cartera_a.joblib` |

## Columnas de la lista
`fecha_corte`, `campana_id`, `deudor_id` (id interno de Crm_Sistema), `grupo`, `prioridad`, `posicion`, `tipo_puntaje`,
`puntaje`, `probabilidad_pago` (vacía con el puntaje simple), `nivel_simple`, `ya_pago_mes`, `n_obligaciones`,
`capital_soles` (carga del mes; TC 3.5), `tramo_capital`, `cosecha_principal`, `llegada`, `version_codigo`,
`modelo_sha`. Sin nombres, DNI, teléfonos ni números de operación.

## Cómo actualizar
- **Código:** al correr el `.ps1`, si el código cambió, la imagen se reconstruye sola (compara la huella del código con
  la etiqueta de la imagen). `-Reconstruir` la fuerza.
- **Modelo:** copiar el `modelo_cartera_a.joblib` aprobado a `modelo\` y correr con `-Puntaje modelo`. El archivo debe
  traer la lista cerrada de 36 variables (A2 v1); si no, la corrida termina con código 7.
- **Piloto:** las proporciones de `CONTROL` y `AZAR` están en `cartera_a\config.py` (cronograma: diseño del piloto, 23-oct).

## Tabla `scoring_cod_ax` (apagada)
Crear la tabla y escribir en una base requiere la autorización de Analista y saber en qué base va. Pasos cuando se autorice:
ejecutar `sql\crear_scoring_cod_ax.sql` en esa base; poner en `.env` las claves `DB_WRITE_*` (un usuario de escritura propio) y
`CARTERA_A_PERMITIR_ESCRITURA=si`; correr con `-EscribirMySQL`. Solo agrega filas, una por cliente y noche; si esa noche ya
estaba, no escribe de nuevo.

## Archivos
`docker\Dockerfile`, `requirements.txt` (versiones fijas), `.dockerignore`, `.env.ejemplo`, `correr_modelo_cartera_a.ps1`,
`cartera_a\` (código), `pruebas\prueba_consistencia_panel.py`, `sql\crear_scoring_cod_ax.sql`, `modelo\`.

## Cambio del 22-oct-2026 (Analista): ordena el modelo XGBoost v2
- `modelo\modelo_cartera_a.joblib` = **A2v2-XGB-20261022**: XGBoost (profundidad 3, tasa 0.03, 200 árboles, min_child 5,
  submuestreo 0.9/0.9) sin calibrar, entrenado con mayo–setiembre; orden probabilidad × max(capital,1)^0.25 (opción B,
  parámetros congelados). Respaldos del v1 en la misma carpeta y en `Proyecto_Cartera_A\modelo_Equipo\v2\`.
- Las tareas corren con `-Puntaje modelo` (`programar_tareas.ps1`). La columna `prioridad_reglas` de la foto guarda lo que
  habría dado el puntaje simple (comparativo; no se escribe en la base).
- Nuevo archivo diario `lista_ilocalizados_<campaña>_<fecha>.csv`: Ilocalizados (Tipo_InicioGestion = 0) ordenados por
  22 criterios (`cartera_a\ilocalizados.py`, pesos en `cartera_a\pesos_ilocalizados.json`). Solo archivo; no toca P1–P4.
- Auditoría AS (22-oct): el modelo no tiene superioridad demostrada sobre las reglas; piloto 50/50 desde noviembre.
- Volver atrás: copiar `modelo_cartera_a_A2v1_prob_x_capital_respaldo.joblib` sobre `modelo_cartera_a.joblib` y quitar
  `-Puntaje modelo` en `programar_tareas.ps1` (luego correrlo).

## 22-oct-2026 · Arranque de Docker y registro de errores
`correr_modelo_cartera_a.ps1` ahora: si Docker Desktop está cerrado lo abre y espera hasta 3 minutos; y registra en `salidas\historial_corridas.csv` también los errores del arranque (`ERROR_DOCKER`, `ERROR_ENV`, `ERROR_IMAGEN`, código 1). El script no entra en la huella de la imagen, así que no provoca reconstrucción. Respaldo: `correr_modelo_cartera_a.ps1.bak_20261022_docker`.

## 24-oct-2026 · Corrida nocturna con ventana 20:00–06:00
`correr_nocturno.ps1` (lo llama la tarea «Modelo Cartera_A diario» cada 30 min de 20:00 a 06:00 y al iniciar sesión): corre la noche una sola vez apenas la laptop esté prendida (20:00–23:59 → noche de hoy; 00:00–19:59 → noche de ayer; se pasa -Corte). Si la laptop estuvo apagada toda la noche, recupera la de ayer al prenderla, aunque sea de día; no recupera noches más antiguas. Si ya hay `salidas\oficial\<noche>\result.json` con estado OK*, no repite. Si falla, reintenta a la media hora siguiente, máximo 6 intentos fallidos por noche. Para aplicarlo hay que volver a ejecutar `programar_tareas.ps1`. Respaldo: `programar_tareas.ps1.bak_20261024_ventana`.

## 26-oct-2026 · Domingo sin corridas, ruta de Docker y sin piloto
- **Decisión de Analista:** «todo va ser unicamente con el modelo XBOOST». No hay piloto 50/50 en noviembre: el XGBoost ordena toda la cartera; `prioridad_reglas` y la lista de Ilocalizados quedan solo como registro.
- **Domingo (Analista: nadie gestiona):** las dos tareas corren de lunes a sábado. Si se pierde la del sábado, Windows la recupera al prender la laptop (aunque sea domingo). `correr_nocturno.ps1`: si la noche que toca es domingo, mira el sábado (si ya corrió no hace nada; si no, lo recupera). El inicio de sesión sigue disparando la noche cualquier día. Para aplicarlo hay que ejecutar `programar_tareas.ps1`. Respaldos `*.bak_20261026_domingo`.
- **Docker:** `correr_modelo_cartera_a.ps1` busca Docker Desktop también en `%LOCALAPPDATA%\Programs\DockerDesktop\` (instalación por usuario, la de la laptop de Analista; Analista lo confirmó con `Test-Path`). Antes no lo encontraba y no lo abría. Respaldo `correr_modelo_cartera_a.ps1.bak_20261026_docker`.
