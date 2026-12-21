# Dashboard de Estrategia

Página web local (Flask) para armar la estrategia del día: carga la carpeta del día, filtra clientes y teléfonos, y exporta los archivos de cada canal. Corre en tu PC y no sale a internet.

## Abrir

Doble clic en **`Lanzar_Dashboard.bat`**, o en el acceso «Control Strategy - GO» del escritorio que crea `INSTALAR.bat`. Se abre en **http://localhost:5000**. Para cerrarlo, cierra la ventana negra de la consola.

## Uso

1. **Cargar ruta:** elige la carpeta del día, `C:\EMPRESA_EQUIPO\<cartera>\ESTRATEGIA_DIARIA\AAAA-MM\Estrategia DD-MM (...)`. Quita sola a los clientes de `Alarmas.csv` y `Pagos.csv`.
2. **Filtros:** cartera, cosecha, etapa y, por canal, cuadrante (P1–P4) y ranking de teléfonos (Rank 1, 1-2…).
3. **Exportar** por canal. Cada pestaña baja un CSV:

| Pestaña | Archivo |
|---|---|
| General (Todo) | Todo lo filtrado |
| Manual_Crm_Sistema | Clientes para gestión manual en Crm_Sistema |
| Predictivo · IVR | Números para el marcador y el IVR |
| **SMS corto** · SMS largo | Documento, Teléfono y Speech: el mensaje armado con el **tenor**. El corto sale en CSV y el largo en Excel. |

Los correos para el envío masivo se generan aparte, con `master_strategy` PASOS 3 (`correos.csv`).

4. **Reporte:** el resumen del día (Plazo, Producto, cuadrantes…) y el avance.

## Tenores (mensajes de SMS)

- Los tenores fijos (1 a 16) están en `app.py`. En la lista del navegador también están escritos a mano en `static\js\main.js`: un tenor nuevo hay que agregarlo en los dos.
- **Tenor propio:** se escribe en la pantalla con campos como `{banco}`, `{nombre_deudor}` y `{nro_operador}`. El dashboard revisa que los campos existan y el largo.
- **Tenores guardados:** «💾 Guardar este tenor» los deja en `tenores_guardados.json`, junto a `app.py`. Cada PC tiene los suyos y el archivo no se sube. Para borrar uno hay que confirmar dos veces, y lo borrado pasa a `papelera` en el mismo archivo.

## Números de las asesoras (SMS)

El número que va al final del SMS sale de **`asesoras_sms.json`**, junto a `app.py`. Desde el 2026-11-26 **va en el repositorio** con los números reales (son corporativos, Analista): al copiar esta carpeta ya viene. Para cambiar un número, edita ese archivo y reinicia el dashboard. Sin ese archivo, el dashboard no exporta SMS y lo avisa.

Formato v2 (2026-11-26). Por cartera, dentro de `carteras`:

| Clave | Qué es |
|---|---|
| `default` | Número de la bolsa de la cartera. Vacío = el de Asesora_Principal (`nro_asesora_principal`) |
| `personas` | `{idPersona: número}`. Es el «ID» que sale en «Asesoras para el SMS» con la BD Crm_Sistema conectada. El número sigue a la persona aunque cambie de operador_id. Es lo que usan CARTERA_A y las asesoras nuevas |
| `operadores` | `{operador_id: número}`, como en v1. Es lo único que se usa sin conexión a la BD |
| `por_nombre` | Opcional: `{primer nombre: número}` |

Con la BD conectada, el número de cada asesora activa se busca en `personas`, luego en `operadores` y luego en `por_nombre`; si no tiene, va con el de Asesora_Principal. Además: `nombres` = `{número: nombre}` para el Resumen de estrategia, y `cartera_g_asesoras` = `{Gestor_id: {nombre, nro}}` para la pestaña de Cartera_G. Un `asesoras_sms.json` v1 (solo `operadores`) sigue funcionando. El archivo se puede guardar con el Bloc de notas (con o sin BOM).

## SMS diario sin abrir el dashboard

`sms_diario.py` (en la carpeta de arriba) usa este mismo dashboard por dentro y genera el CSV de «SMS corto» en un solo paso. Ver el `LEEME.md` de la carpeta de arriba, sección «SMS diario».

## Archivos

| Archivo | Qué es |
|---|---|
| `app.py` | El servidor: carga, filtros, exportes, tenores y reportes |
| `templates\` · `static\` | La página (HTML) y su código del navegador (`static\js\main.js`, `cartera_g.js`) |
| `query_db.py` | Consulta suelta de prueba: cuenta las obligaciones por campaña. El dashboard no la usa. |
| `Lanzar_Dashboard.bat` | Abre el dashboard |
| `asesoras_sms.ejemplo.json` | Plantilla del archivo de números de asesoras, con números falsos |
