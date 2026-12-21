# Flujo completo: de `Activa_20260804.xlsx` a los 5 archivos de salida

> **Cómo se dispara hoy:** `asignacion_activa.ps1` (Ctrl+Shift+B en VS Code).
> Este documento explica qué pasa después, dentro del contenedor.
> Al terminar, revisa en el JSON: `row_errors` = 0 y que `oblig_retired` sea
> razonable frente al total.

Corrida analizada: `run_id 20260805T053500145192Z`, campaña 784.

---

## Mapa general

```
Activa_20260804.xlsx  (3 hojas: ASIGNACION, TELEFONO, CORREO)
        │
        ▼
[1] excel_reader.py ........... abre y desencripta con <OCULTO>
        │
        ▼
[2] formats_loader + asignacion.yaml ... traduce encabezados a nombres canónicos
        │
        ▼
[3] asignacion_rules.py ....... aplica reglas de negocio (TIPO_DOC_CRM_SX, MONEDA_CRM_SX, etc.)
        │
        ├──► [4] upsert_deudor.py ......... escribe tabla Deudor      → devuelve IdDeudor
        ├──► [5] upsert_obligacion.py ..... escribe tabla Obligacion  → devuelve idObligacion
        │                                   + retira las que ya no vienen
        ├──► [6] upsert_telefono.py ....... escribe tabla telefono
        └──► [7] upsert_correo.py ......... escribe tabla correo
        │
        ▼
[8] ivr_proveedor_ivr1.py ............ CONSULTA la BD (no el Excel) y arma el archivo de marcación
        │
        ▼
/out  →  C:\Users\usuario\Downloads\out
```

Punto clave: **los primeros 4 archivos salen del Excel; el quinto sale de la base de datos.**

---

## Paso a paso, con el código exacto

### [1] Abrir el Excel — `app/io/excel_reader.py`

Función `open_excel()`. Intenta primero abrirlo sin contraseña; como está cifrado, falla, y entonces llama a `resolve_password()`:

```python
env_pwd = os.getenv("EXCEL_PASSWORD")   # ← tu <OCULTO> gana aquí
if env_pwd: return env_pwd
```

Con esa clave, `_read_encrypted()` usa `msoffcrypto` para desencriptar **en memoria** (`io.BytesIO`) — nunca escribe un Excel descifrado al disco. Por eso en el JSON salió `"pwd_from": "env"`.

### [2] Traducir encabezados — `configs/defaults/formats/asignacion.yaml`

El Excel de CARTERA_B trae encabezados como `"Nro Documento"`, `"Segmento SBS (Tipo De Crédito)"`, `"Días Mora"`. El YAML define alias para cada uno:

```yaml
nro_documento: ["Nro Documento"]
dias_mora: ["Días Mora", "DIAS MORA"]
```

`header_normalizer.normalize()` quita tildes, mayúsculas y espacios antes de comparar, así que `"DÍAS MORA"` y `"dias mora"` matchean igual. Todo se lee con `dtype=str` **a propósito**: para no perder los ceros a la izquierda de los DNI.

### [3] Reglas de negocio — `app/business/asignacion_rules.py`

`transform_asignacion_deudor()` agrega 5 columnas calculadas:

| Columna nueva | Regla |
|---|---|
| `TIPO_DOCUMENTO_CRM_SX` | "DNI"→`DNI`, "Carné Extranjería"→`CEX`, "Pasaporte"→`PAS` |
| `MONEDA_CRM_SX` | "Soles"→`S`, "Dólares Americanos"→`D` |
| `Genero` | empieza con M→`M`, con F→`F` |
| `DEUDA_VENCIDA_CRM_SX` | si el monto < 2 → redondea arriba; **si ≥ 2 → suma 2 y redondea arriba** |
| `NROOPERACION_CRM_SX` | `operacion` + `_` + moneda. Ej: `1234567_S` |

`NROOPERACION_CRM_SX` es la **llave única** de toda la carga: identifica una deuda concreta y es lo que decide si una obligación se inserta, se actualiza o se retira.

### [4] Tabla `Deudor` — `app/db/upsert_deudor.py`

Aquí está la respuesta a tu duda de 100 vs 98:

```python
df = df.drop_duplicates(subset=["documento"], keep="last")
```

El Excel traía 100 filas, pero **98 documentos distintos**. Dos clientes aparecían dos veces porque tienen dos créditos. Un deudor = una persona, así que se colapsan. Como `oblig_upserted` sí dio 100, se confirma: 98 personas, 100 deudas. Comportamiento correcto, no es un error.

El SQL usa `INSERT ... ON DUPLICATE KEY UPDATE` en lotes de 300 — eso es el "upsert": si el DNI ya existe lo actualiza, si no lo crea. Luego un `SELECT ... WHERE documento IN (...)` recupera los `IdDeudor` para enlazarlos.

### [5] Tabla `Obligacion` — `app/db/upsert_obligacion.py`

Mismo patrón de upsert, con dos matices:

- `fecha_asignacion` y `Gestor_id` se marcan como **no actualizables** — si la obligación ya existía, conserva su fecha original y su gestor asignado.
- Después del upsert crea una tabla temporal `tmp_present` con todos los `nrooperacion` del Excel de hoy, y hace:

```sql
UPDATE Obligacion o LEFT JOIN tmp_present p ...
SET o.activo=0, o.retirado=1
WHERE o.Campana_id=784 AND o.activo=1 AND p.nrooperacion IS NULL
```

Traducción: *toda deuda activa de la campaña 784 que **no** vino en el archivo de hoy, se marca como retirada.* Tu resultado dio `oblig_retired: 0`, o sea que ninguna deuda desapareció respecto de la carga anterior.

**Cuidado con esto:** si un día cargas un archivo parcial por error, este bloque retira masivamente todo lo que falte.

### [6] y [7] Teléfonos y correos — `app/processors/asignacion.py`

Cada hoja se cruza contra `df_full` por `nro_documento` para conseguir el `IdDeudor`, y luego se parte en tres grupos:

```python
tel_valid   = IdDeudor existe  Y  número válido      → va a la BD
tel_missing = IdDeudor es nulo                       → telefonos_sin_deudor.xlsx
tel_invalid = IdDeudor existe  PERO número inválido  → telefonos_invalidos.xlsx
```

Validación de celular (`normaliza_celular`): quita todo lo que no sea dígito y exige **exactamente 9 dígitos empezando en 9**. Un fijo de Lima (`000000001`) o un número con código de país (`51000000002`) se rechaza.

Validación de correo (`normaliza_email`): pasa a minúsculas y aplica un regex estándar.

### [8] IVR Proveedor_Ivr1 — `app/processors/ivr_proveedor_ivr1.py`

**Este no lee el Excel.** Se disparó porque pusiste `IVR_PROVEEDOR_IVR1_AUTO=1`, y consulta la base de datos que acabas de actualizar. Su query trae los celulares de la campaña 784 y **excluye** a quien:

- pagó en los últimos 7 días (`tabla pago`)
- ya fue gestionado hoy con resultado 1–5 (`tabla gestion`, cartera 44)
- tiene un pago por aplicar de los últimos 7 días

Y solo incluye obligaciones activas, no retiradas, con `dias_mora >= 1`, y teléfonos tipo CELULAR activos.

O sea: **la lista de a quién llamar hoy, ya depurada.**

---

## Los 5 archivos, uno por uno

Todos en `C:\Users\usuario\Downloads\out`

### `asignacion_upsert.xlsx`
**Qué es:** el Excel original completo + las 5 columnas calculadas + `IdDeudor` + `idObligacion` al final.
**Generado por:** `asignacion.py` → `_save_excel(df_full, ...)`
**Para qué sirve:** auditoría. Es tu trazabilidad de qué fila del archivo del banco terminó en qué registro de la base. Si mañana alguien pregunta "¿por qué este cliente aparece con esta deuda?", este archivo lo responde.

### `ivr_proveedor_ivr1_784.xlsx`
**Qué es:** el entregable operativo. Columnas `doc, tel, var1..var9`, donde `var1` = idTelefono y `var2` = campaña.
**Generado por:** `ivr_proveedor_ivr1.py` → consulta SQL sobre la BD
**Para qué sirve:** es el archivo que se sube al marcador automático. **Este es el producto final del proceso**; los demás son soporte.

### `telefonos_invalidos.xlsx`
**Qué es:** teléfonos de clientes que sí existen, pero cuyo número no pasó la validación de celular peruano.
**Generado por:** `asignacion.py`, rama `tel_invalid`
**Para qué sirve:** son contactos que estás perdiendo. Revísalo — si ves fijos de Lima o números con `+51` adelante, no es que el dato esté mal, es que el filtro solo acepta celulares de 9 dígitos. Vale la pena discutirlo con tu equipo.

### `result.json`
**Qué es:** el mismo JSON que se imprimió en pantalla, guardado.
**Generado por:** `core/results.py` → `write_result_json()`
**Para qué sirve:** bitácora de la corrida. Cuando esto se automatice en AWS, es lo que una máquina lee para saber si el proceso salió bien.

### `errors.csv`
**Qué es:** vacío, solo con encabezados.
**Generado por:** `core/results.py` → `write_errors_csv()`, que crea el archivo **incluso sin errores** para que nada aguas abajo falle buscándolo.
**Para qué sirve:** nada esta vez. `row_errors: 0` = ninguna fila rechazada.

### Los que NO aparecieron (y es buena señal)
`telefonos_sin_deudor.xlsx`, `correos_sin_deudor.xlsx`, `correos_invalidos.xlsx` — solo se crean si hay registros en esa categoría. Su ausencia significa que todos los teléfonos y correos hicieron match con un deudor, y que los 95 correos eran válidos.

---

## Tus números leídos en conjunto

| Métrica | Valor | Lectura |
|---|---|---|
| `deudor_transform` | 100 | filas en la hoja ASIGNACION |
| `deudor_upserted` | 98 | personas distintas (2 con doble crédito) |
| `oblig_upserted` | 100 | deudas distintas — cuadra con las 100 filas |
| `oblig_retired` | 0 | ninguna deuda salió respecto de la carga previa |
| `tel_upserted` | 110 | celulares válidos cargados (varios por cliente) |
| `mail_upserted` | 95 | correos válidos |
| `row_errors` | 0 | ninguna fila rechazada |

---

## Tres cosas que conviene revisar con tu equipo

1. **La regla `+2` en `deuda_vencida_crm_sx`.** A todo monto ≥ 2 le suma 2 unidades y redondea hacia arriba antes de guardarlo en `Obligacion.deuda_vencida`. Presumiblemente son gastos administrativos, pero es una regla dura escrita en el código, sin configuración ni comentario que la explique.

2. **El retiro masivo.** Si algún día el archivo llega incompleto, `oblig_retired` va a dispararse y se desactivarán deudas vigentes. Vale la pena agregar un tope de seguridad (ej: abortar si se retiraría más del 20%).

3. **`telefonos_invalidos.xlsx`.** Revisa qué hay ahí antes de asumir que son datos basura.
