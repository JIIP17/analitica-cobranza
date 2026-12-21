# Base HT (bd_historico) · Cartera_A (cartera 57) · fase 1: IVR

**ANALISIS-015 / TAREA-057 · Equipo · 26-oct-2026.** Diseño: ANALISIS-008 v0.8 (`docs\Scripts\reviews\ANALISIS-008_modelo\`).
Decisión de Analista (J1, 20-oct-2026): MySQL en Docker en su laptop. Seguridad y cifrado, después.

## Para qué
El IVR, el marcador y los SMS no quedan en Crm_Sistema: en agosto y setiembre la 57 tuvo N llamadas de IVR y ninguna
está en `gestion` (ANALISIS-011). Esta base las guarda, una por una, para el modelo y los reportes. La fase 1 carga solo el IVR.

## Qué hay aquí
| Archivo | Qué es |
|---|---|
| `instalar_base_ht.ps1` | Crea o actualiza la base (se puede volver a correr). `-Revisar` solo muestra cómo está. |
| `cargar_ivr.ps1` | Carga los reportes de IVR de una carpeta. Un archivo ya cargado se omite. |
| `docker-compose.yml` | El contenedor `bd_historico-mysql` (MySQL 8.0, solo en 127.0.0.1:3307) y el cargador. |
| `sql\01_bd_historico_v08.sql` | Esquema y semillas del diseño v0.8 (44 tablas, 5 vistas), sin las cargas de ejemplo. |
| `sql\02_ajustes_fase1.sql` | Ajustes de la fase 1: sin grupo de control (Analista, 26-oct); vacíos aceptados en la copia de Crm_Sistema; cosechas CARTERA_E06 e COD_IB01. |
| `cargador\` | El programa del cargador (Python, corre dentro de Docker). |
| `pruebas\prueba_cargador.py` | La prueba con datos falsos que pasó Equipo. **Solo para un MySQL desechable**; no correrla contra esta base. |
| `.env` | Claves (lo crea el instalador; no se comparte ni se sube a ningún lado). `plantilla_env.txt` muestra lo que lleva. |
| `salidas\` | Resúmenes de instalación y de cada carga (sin claves, DNI, nombres ni números). |

## Cómo se usa
```powershell
# 1. Instalar (una vez; repetirlo no daña nada)
& "C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\base_ht\instalar_base_ht.ps1"
# 2. Cargar los IVR de una carpeta (busca en subcarpetas; nunca en «Errores»)
& "C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\base_ht\cargar_ivr.ps1" -Carpeta "<carpeta con los reportes>"
# 3. Ver cómo está
& "C:\Users\usuario\Desktop\EMPRESA\Analista\CARTERA_A\Proyecto_Cartera_A\base_ht\instalar_base_ht.ps1" -Revisar
```
El instalador debe terminar en `[OK] Base HT: MySQL … · 44 tablas · 5 vistas · 12 reglas IVR · control 57 = 0.0 · usuarios 2 · escucha en 127.0.0.1:3307`.

## Qué hace la carga (por archivo, todo o nada)
1. **Copia de Crm_Sistema (solo SELECT):** campañas de la 57, sus obligaciones, sus deudores (solo id y documento) y sus
   teléfonos. El usuario es el de solo lectura del `.env` del modelo; de ese archivo se leen solo `DB_HOST`, `DB_PORT`,
   `DB_USER`, `DB_PASSWORD` y `DB_NAME`.
2. **Huella:** si el mismo contenido ya se cargó (aunque tenga otro nombre), se omite.
3. **Cabecera:** se busca en las 15 primeras líneas; acepta coma, punto y coma o tabulador, UTF-8 o Windows-1252, y Excel.
4. **Cruda (`raw_ivr`):** cada fila tal cual, en texto, con la huella de la línea.
5. **Evento (`ht_evento`):**
   - El DNI se guarda como texto; si llegó con 7 dígitos o menos, se repara el cero (nunca se recorta).
   - El número queda solo con dígitos y sin 51.
   - La fecha y la hora se juntan en un solo campo.
   - El código HT sale de la primera regla de `map_tipif_ht` que calza.
6. **Rechazos (`ht_archivo_rechazo`):** fecha ilegible, número inválido, columnas de más o de menos, o una llamada
   repetida (mismo id, número y hora). La fila no se pierde: sigue en la cruda.
7. **Atribución (en este orden):**
   - Por obligación: «Codigo cliente» es el idObligacion.
   - Si no, por documento y número, en la campaña vigente en la fecha.
   - Si calza con dos campañas, no se adivina y queda `SIN_ATRIBUIR`.

## Cuidados
- Nunca toca `bd_crm` ni el RDS más allá de leer. No toca el Docker del modelo ni sus tareas.
- La base guarda DNI y teléfonos. Solo escucha en 127.0.0.1 (no se abre a la red) y las claves se generan en la laptop.
- Los datos viven en el volumen `bd_historico_datos`: sobreviven a apagar la laptop o reiniciar Docker. **`docker compose down -v`
  los borra**: no usarlo.
- Una causa Q.850 que no está en `cat_q850` queda vacía, con la marca `Q850_NO_CATALOGADA`, y el evento sale con el código
  4999 «Sin regla (revisar)». Si aparecen, hay que agregar la causa y su regla (lo decide Analista).
- Un estado del IVR que ninguna regla conoce también sale como 4999. Debe quedar en 0; si no, falta una regla.

## Probado (Equipo, 26-oct-2026; nube, MySQL 8.0.46 desechable, datos falsos)
- Instalador con un docker de prueba: base vacía → crea 44 tablas y 5 vistas; segunda vez → no cambia nada;
  `-Revisar` funciona. Las claves no aparecen en la línea de comandos ni en las salidas.
- Cargador: 24 comprobaciones OK.
  - Tipificación de las 15 combinaciones de estado, dígito y Q.850.
  - DNI con su cero; número sin 51.
  - Atribución por obligación y por documento y número.
  - Archivo Windows-1252 con la cabecera en la línea 3; Excel con una celda de fecha.
  - Rechazos con su motivo; duplicados dentro del archivo y entre archivos.
  - La copia de Crm_Sistema trae solo la 57 y sin nombres.
  - Una segunda carga no agrega nada.
  - Los resúmenes no traen DNI, nombres ni números.
- 96,000 filas en 40 archivos: 63 s.

## No probado
- En Windows con Docker Desktop real (lo hace Agente_Ejecutor en la Parte 2 de ANALISIS-015).
- Los nombres de columna de Crm_Sistema para la copia: salen del diseño (ANALISIS-008, `fuente\spec.py`); Agente_Ejecutor los confirma.
- Los reportes reales de IVR: los formatos y valores los trae el inventario de Agente_Ejecutor (Parte 1).

## Tipificación IVR v2 (ANALISIS-022, Equipo, 29-oct-2026)
Decisión de Analista (29-oct, «si») con la prueba ANALISIS-021: el colgó (−1) pasa a **4104, N4** (persona); el dígito 0 pasa a
**4202** junto con el vacío (N5). Lo demás igual. Criterios en `21vo_Criterios_Evaluacion_Tipificacion_HT.md`.
- `sql\03_tipificacion_ivr_v2.sql`: código 4104, 4203 inactivo (histórico) y reglas IVR versión 2. Se puede repetir.
  Desde que se instala, las cargas nuevas usan la v2.
- `retipificar_ivr.ps1`: reclasifica los eventos ya cargados (sin recargar). `-InstalarReglas` instala 03 y calcula sin
  escribir; `-Aplicar -EsperadoCambios N` escribe en una sola transacción y deshace todo si algo no cuadra.
- Cargador 1.1.0 (`python -m cargador retipificar`); validador 1.3.0 (V3 compara contra la versión vigente de las reglas).
- Probado en la nube (MySQL 8.0.46 desechable, datos falsos): `pruebas\prueba_tipificacion_v2.py`, 33 comprobaciones OK,
  más la prueba del deshacer (conteo forzado a no cuadrar → no cambió nada). `prueba_cargador.py` sigue 24/24 OK.
  No probado: en Windows con Docker Desktop ni sobre los N eventos reales (lo hace Agente_Ejecutor).
