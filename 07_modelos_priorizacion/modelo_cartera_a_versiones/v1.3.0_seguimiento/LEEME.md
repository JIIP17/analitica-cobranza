# Modelo Cartera_A v1.3.0 · seguimiento a P1 (Analista, 2-nov-2026) · CANDIDATO para instalar hoy antes de las 16:15

**Orden:** ANALISIS-038 (TAREA-049) · **Código y pruebas:** Equipo · **Instala y prueba:** Agente_Ejecutor · **Decide:** Analista
Analista (2-nov): «tendríamos que probarlo en producción en sí … una vez lo simule pásale a Agente_Ejecutor y que entre desde el día de hoy, en la subida de hoy si la simulación sale exitosa, pues que sea el modelo estándar … si requiere más análisis vamos modificándolo en la marcha».
Sin revisión de Revision por decisión de Analista (queda pendiente después de instalar).

## Qué cambia (4 archivos, `cambios.diff`)
- `cartera_a/config.py`: `SEGUIMIENTO_A_P1 = True` y `COLS_SEGUIMIENTO = ("s_mes_pp", "s_mes_cpp")`.
- `cartera_a/prioridades.py`: `en_seguimiento()` y `orden_con_seguimiento()`.
- `cartera_a/main.py`: con el puntaje «modelo», el orden para P1–P4 pone primero a quien tiene en el mes, hasta el corte, gestión de promesa (1114–1117) o de CPP (1118–1119); dentro de cada grupo ordena el modelo. Escribe en el log «Seguimiento a P1: N clientes…» y `en_seguimiento` en `result.json`.
- `cartera_a/__init__.py`: versión 1.3.0.

**No cambia:** el modelo (`modelo_cartera_a.joblib`), las variables, el puntaje guardado (`puntaje`, `probabilidad_pago`), los cortes 500 / 20 % / 30 %, las columnas de salida, la escritura, la regla de campaña ni las tareas programadas. Con el puntaje «simple» no cambia nada.

## Por qué
El modelo se entrenó con la foto del día 1 y casi no pesa lo que pasa en el mes (importancia de «mejor resultado en el mes»: 0,9 %). Cartera_C y CARTERA_B ya tienen esta capa (`Scripts\00_motor_priorizacion.py`, `SEGUIMIENTO_A_P1`). Simulación con los 31 cortes de la ANALISIS-035 (`analisis_Equipo\2026-11-02_simulacion_R\`): monto en P1 en octubre (prueba honesta) 52,0 % contra 33,2 % del modelo solo y 49,0 % del puntaje simple; bootstrap: +18,3 pp sobre el modelo [10,1; 25,7], +3,1 pp sobre el simple [0,1; 6,9]. Las gestiones no se editan después, así que no tiene la fuga de los compromisos (ANALISIS-037).

## Pruebas de Equipo (2-nov, VM de la laptop, sin BD ni Docker; `prueba_seguimiento.py`, `resultado_prueba.txt`): 11 de 11 pasan
- Sin seguimiento reproduce las prioridades actuales de la 802 del 2-nov: 0 diferencias. Con seguimiento: mismo reparto (N / N / N / N), N clientes en seguimiento, todos en P1; cambian N clientes (entran a P1 tantos como salen). El efecto crece en el mes (octubre: cada vez más clientes en seguimiento).
- Con el código candidato se reproducen las 5 cifras de octubre de la simulación.
- `import cartera_a.main` funciona; versión 1.3.0+8d6245979ee2.
**No probado:** Docker, BD real, escritura, corrida oficial.

## Instalación (Agente_Ejecutor, hoy antes de las 16:15)
1. Que no esté corriendo ninguna tarea del modelo. Respaldar en `app_modelo_cartera_a\cartera_a\` los 4 archivos como `<nombre>.bak_20261102_seguimiento`.
2. Copiar los 4 archivos de `cartera_a\` de esta carpeta y comprobar el SHA-256 contra la tabla.
3. `.\correr_modelo_cartera_a.ps1 -Modo prueba -Turno tarde -Puntaje modelo` (reconstruye la imagen). Debe salir código 0, versión 1.3.0+8d6245979ee2, la línea «Seguimiento a P1» en el log y P1 = 500.
4. Si algo falla: volver los 4 respaldos y avisar; la tarde de hoy corre con la 1.2.0.
5. **Vuelta atrás después:** poner `SEGUIMIENTO_A_P1 = False` en `config.py` o volver los respaldos; la siguiente corrida reconstruye la imagen.

## SHA-256
| Archivo | Candidato | Original (1.2.0) |
|---|---|---|
| __init__.py | afc916af836f1c38f31e9c668194452b3b00ccebdf5027a73ad7487937b14ec8 | 5be268311b7b1ed05e45719fb433c251919afdd2f33ddf523bf4d46f953e6ba6 |
| config.py | e1fbd70b0383d8f291e0e44c3b3026d20b8c0b345ad2f1c235d72b9c20b17fa9 | 874e67e49fee33ff904b09f5513f11ee27b9c27dd49f455803af392b71ea0254 |
| main.py | 27415b44bfecdaf2a25db3e94b9e7f93fdca04016dca1a46cafbc35faa6ee7f5 | 50c52b158b05f5bb700a4bf434b1e6603685896bf27ac85c1fd1f1caae540c1d |
| prioridades.py | db42a1249df6837f5dc6b97c44498d9cd08fae0b7d4960ea8fe5b06783e4624d | efdaa0442910f987fda2cdc71c49eb8ae8256c8d3591dd84e9077505d9499a96 |

## Auditoría de sesgo (Analista: «analiza la posibilidad de que sea un sesgo», 2-nov; `analisis_Equipo\2026-11-02_simulacion_R\sesgo.py`)
- **Fuga de tiempo:** las gestiones cuentan solo si `max(fecha y hora de gestión, fecha_registro) <= corte` (`variables.py` L104–108); AS no halló gestiones modificadas después del corte (`auditoria_externa\INFORME.md` §A). No verificado: gestiones eliminadas después del corte.
- **«Avisan cuando ya van a pagar»:** entre los que pagan después del corte, los de seguimiento pagan a la mediana de 8 días (el resto, 13); solo 14 % en 2 días o menos. Hay tiempo para gestionarlos.
- **Punto ciego del modelo, no sesgo:** los de seguimiento que el modelo dejó fuera de P1 pagan 5,0 % (octubre 7,0 %) cuando el modelo les da 1,4 % (1,6 %); los que el modelo sí puso en P1 sin seguimiento pagan 5,1 % (4,2 %).
- **Consistencia:** R ≥ simple en 30 de 30 cortes (mayor en 21) y ≥ modelo en 28 de 30.
- **Límite que no se descarta:** la simulación mide quién pagó, no si la llamada causó el pago (pudieron pagar igual). Afecta por igual al modelo, al simple y a R. Para medirlo hace falta un grupo de control (`PROP_CONTROL`, hoy 0).
- **Elección de R:** no tiene parámetros ajustados (es la regla del motor de Cartera_C y CARTERA_B), pero se propuso después de mirar octubre.
