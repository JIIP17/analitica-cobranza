# Corrida nocturna de prioridades

Cada noche calcula la **prioridad (P1–P4) y el Score** de cada cliente, y el **ranking de sus teléfonos**, para Cartera_A (57), Cartera_C (19) y CARTERA_B Castigo (50). Lo escribe en `bd_crm` y guarda la foto del día en OneDrive (`BD_HISTORICO_<cartera>\ESTRATEGIA_DIARIA\AAAA-MM\Estrategia DD-MM (<id>-<nombre>)\`). El equipo de datos no corre nada de esta carpeta: usa lo que la noche deja en la base y en los archivos.

## Cómo corre

La tarea programada de Windows **«Prioridades noche»** (la instala `programar_prioridades_noche.ps1`) lanza `correr_prioridades_noche.py` cada 30 minutos y al iniciar sesión. En cada vuelta:

1. **Calcula qué noche toca:** de 20:00 a 23:59 es la de hoy; de 00:00 a 19:59, la de ayer. El domingo no se gestiona: la noche del domingo es la del sábado.
2. **Toma el candado.** Si otra corrida ya lo tiene, sale sin hacer nada. Un candado de más de 4 horas, o de un proceso que ya no existe, se da por abandonado.
3. **Corre en fila lo que falte de esa noche**, una sola vez por cartera:

| Cartera | Pasos |
|---|---|
| **Cartera_A (57)** | `correr_nocturno.ps1` del modelo de Cartera_A (ver `modelos\cartera_a\LEEME.md`) |
| **Cartera_A · teléfonos (`CARTERA_A_TEL`)** | Solo si el modelo de Cartera_A quedó OK: `master_strategy.py 57 2` → `03_scoring_telefonos.py CARTERA_A` → `05_escribir_score_telefono.py CARTERA_A --carpeta <la de la noche>`. Máximo 2 intentos por noche; no repite el modelo. Se apaga con `EMPRESA_NOCHE_SCORE_CARTERA_A=no` (TAREA-090 B') |
| **Cartera_C (19)** | `master_strategy.py 19 2` → `00_motor_priorizacion.py` → `03_scoring_telefonos.py` → `04_escribir_prioridades.py` → `05_escribir_score_telefono.py` |
| **CARTERA_B Castigo (50)** | Lo mismo, con `master_strategy.py 50 3`, que rehace la base de teléfonos cada noche |

Si una cartera falla, las demás siguen y la que falló se reintenta en la vuelta siguiente, hasta 6 veces por noche. Avisa al 2.º fallo, al 6.º y cuando se recupera. Si el `05` falla, la cartera igual queda bien y se avisa.

Estado, candado y registro: `%LOCALAPPDATA%\EMPRESA\prioridades_noche\`, fuera de la carpeta de código y de OneDrive.

## Qué hace cada archivo

| Archivo | Qué hace |
|---|---|
| `correr_prioridades_noche.py` | El orquestador de arriba: noche, candado, fila de carteras, reintentos y avisos. |
| `programar_prioridades_noche.ps1` | Instala o actualiza la tarea «Prioridades noche». |
| `master_strategy.py` | Crea la carpeta del día y corre `alarmas.py`, `pagos.py` y `telefonos1.py`. PASOS: 1 = solo alarmas y pagos; 2 = diario (lo normal); 3 = completo, vuelve a bajar la base de teléfonos. |
| `alarmas.py` · `pagos.py` | `Alarmas.csv` y `Pagos.csv` del día. |
| `telefonos1.py` | `telefono_manejo.csv`: obligaciones y teléfonos de la campaña, con su mejor gestión, inbound y estado del día. Con `EMPRESA_FECHA_NOCHE`, solo entra lo registrado hasta las 23:59:59 de esa noche. |
| `00_motor_priorizacion.py` | **Motor v2.2** (XGBoost): `p_pago`, `p_contacto`, `p_negociacion` y valor esperado, de donde sale el cuadrante P1–P4. Cada cartera se entrena con sus propios modelos y con la foto de inicio de cada mes. |
| `03_scoring_telefonos.py` | **Ranking de teléfonos** (alcanzabilidad): un escalón por la mejor respuesta del número (titular, tercero, línea viva, virgen, apagado…), su orden dentro del escalón y los reportes del IVR. Sale `Score_Numero` y `Rank` (1 = mejor). |
| `04_escribir_prioridades.py` | Escribe `prioridad` (P1–P4 o `PAGO_EN_EL_MES`) y `Score` en `obligacion`. |
| `05_escribir_score_telefono.py` | Escribe en `telefono.Score` el score y el Rank de cada teléfono, codificados como 1,000,000 + score×1000 + (100 − Rank); el equipo los lee sin correr el 03. |
| `cartera_config.py` | Configuración por cartera (carpetas, variables del motor, códigos de tipificación). |
| `db_config.py` | Conexión a la BD, leída del `.env`. |
| `_sin_freno\sitecustomize.py` | Evita que Windows frene los procesos de la tarea (ahorro de energía, hasta 4 veces más lentos). Se apaga con `EMPRESA_NOCHE_SIN_FRENO=no`. |

## Escritura en la BD (04 y 05)

Las dos escrituras siguen el mismo esquema seguro:

1. Solo escriben si la cartera tiene **una** campaña vigente del mes y el archivo es de esa noche.
2. Antes de tocar nada, guardan un respaldo de lo que había.
3. Solo ejecutan el `UPDATE` previsto, y por lotes. De día, con `--pausa`, esperan entre lotes porque las tablas son MyISAM y cada lote las bloquea.
4. Verifican lo que quedó escrito; si algo no cuadra, restauran el respaldo.

Usan un usuario de escritura propio, que va en el `.env` (`DB_ESCRITURA_*`). Sin `EMPRESA_ESCRIBIR_PRIORIDADES=si`, corren en seco: arman todo y dejan una vista previa, sin escribir.

## Configuración

`.env` junto a los scripts: copiar `.env.ejemplo` y completar los valores. **Nunca se sube.**

## Si algo falla

- El registro de cada noche está en `%LOCALAPPDATA%\EMPRESA\prioridades_noche\`.
- Para volver a correr una noche que falló entera, hace falta el «sí» de Analista: respaldar el `estado_<noche>.json`, poner `intentos` en 0 y lanzar la tarea `Start-ScheduledTask 'Prioridades noche'`.
- Evitar consultas pesadas a la BD de 19:30 a 21:00 y durante la noche.
