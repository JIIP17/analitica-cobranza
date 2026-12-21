# Composición de cartera y estrategia

Página local que responde **qué composición tiene una estrategia** (el pred o el gen del día) y **qué composición tiene
cada cartera completa** (CARTERA_B - Castigo, Cartera_C Masiva): prioridad y su motivo, descuento, castigo, deuda, gestión,
producto y más, contando **por deuda** (cada `idObligacion`) o **por cliente** (cada DOC).

Se actualiza sola: un servidor local (`app.py`) vuelve a armar las bases cuando el pipeline deja una carpeta del día
nueva, consultando la BD para los montos.

## Cómo se usa

1. Doble clic en **`Iniciar_Composicion.bat`**. Se abre el navegador en `http://127.0.0.1:5002`.
   No cierres la ventana negra mientras uses la página (es el servidor).
2. La página empieza en la pestaña **Cargar estrategia**, sin ningún archivo:
   - Suelta ahí el archivo de estrategia (CSV con la columna `DOC`; puedes soltar varios) o usa «Elegir archivo».
     La página lo cruza con la base del día de su cartera (elige sola la de más coincidencias) y muestra la composición.
     El archivo se lee en el navegador: no se sube al servidor ni a ningún lado.
3. Las pestañas **CARTERA_B - Castigo** y **Cartera_C Masiva** muestran la cartera completa con la misma lectura.
4. **¿Por qué un cliente está en su prioridad?** Escribe su DNI o DOC y pulsa «Ver cliente»: muestra su prioridad, el
   motivo, su puesto por valor de negociación, su probabilidad de negociar y sus deudas. «Volver» deja todo como estaba.
5. Arriba a la derecha:
   - **BD conectada / sin conexión**: prueba la conexión a la BD (un `SELECT 1`).
   - **Actualizar**: vuelve a armar la base de la pestaña que estás viendo (en «Cargar estrategia», todas) leyendo otra
     vez la carpeta del día y consultando la BD. Cartera_C tarda unos 20-60 segundos.
   - Si llega una base nueva mientras miras una pestaña, aparece un aviso con el botón para ver los datos nuevos (la
     página no cambia los números sola mientras los estás leyendo).
6. **Exportar esta vista (HTML)** (botón junto a la etiqueta de la base): descarga la pestaña que estás viendo, tal
   como la ves (filtros, deudas o clientes, cruce de variables), en un archivo `.html` para enviarlo a quien lo vaya a
   revisar. Se abre con doble clic en Chrome o Edge, sin servidor ni BD, y se ve igual que aquí. Es una foto: se puede
   filtrar y cambiar entre deudas y clientes, pero no se actualiza ni carga archivos. No trae nombres, teléfonos ni DNI
   (solo el DNI del cliente buscado, si exportas una búsqueda) ni la lista de DOC del archivo que no cruzaron.
   Tamaño aproximado: una vista de CARTERA_B, 0.2 MB; Cartera_C completa, 5 MB.

Puerto 5002: 5000 es `dashboard_masivo` y 5001 el dashboard del predictivo. Solo responde en esta PC (127.0.0.1).

## Cómo se actualiza

- **Sola, mientras el servidor está abierto:** al arrancar y cada 5 minutos revisa, por cartera, la carpeta
  `Estrategia DD-MM (...)` más reciente que ya tenga `telefono_manejo_scoring_tel.csv`. Si la carpeta es nueva, o si
  cambiaron ese archivo, `Alarmas.csv` o `Pagos.csv`, vuelve a armar esa cartera (y consulta la BD). Mientras arma, la
  página sigue mostrando la base anterior; la pestaña muestra un punto amarillo.
- **Con el botón «Actualizar»** de la página, en cualquier momento.
- **Sin abrir la página** (opcional): `Actualizar_Composicion.bat` arma todas las carteras de una vez. Para dejarlas
  listas antes de abrir la página, se puede correr `python composicion_datos.py` al final del pipeline o con el
  Programador de tareas de Windows (solo arma lo que cambió; `--forzar` rehace todo).

Cada mes no hay que tocar nada: la campaña sale del archivo del día (`campana_id`) y la carpeta se busca por fecha.

## De dónde sale cada dato

| Dato | Fuente |
|---|---|
| Clientes y deudas de la base del día | `telefono_manejo_scoring_tel.csv` de la última carpeta `Estrategia DD-MM` de la cartera: el mismo archivo del que `dashboard_masivo` exporta el pred y el gen. Una fila por (`Doc_Cartera`, `idObligacion`). Solo trae clientes con al menos un celular válido (así lo arma `telefonos1.py`). |
| Prioridad (P1-P4), motivo, probabilidad de negociar, valor de negociación, seguimiento | Columnas del motor en ese archivo (`Cuadrante_Cobranza`, `Cuadrante_Motivo`, `p_negociacion`, `valor_negociacion`, `En_Seguimiento`). **No están en la BD**: las calcula `00_motor_priorizacion.py` cada día. |
| Deuda y monto de campaña de cada obligación | **BD**, tabla `obligacion`, una vez por obligación (consulta de abajo). Si la BD no responde, los del archivo, con aviso en la página. |
| Clientes y obligaciones de la campaña en la BD | La misma consulta (sirve para decir cuántos clientes quedan fuera por no tener celular válido). |
| Gestión del mes (`NroGestiones`, `MejorCodigo`, `FechaUltimaGestion`, `Tipo_InicioGestion`), operador, sueldo, producto, moneda, descuento, año de castigo, `NUEVO` | El archivo del día. |
| Alarma y pago | `Alarmas.csv` (columna `Documento`) y `Pagos.csv` (columna `documento`) de la misma carpeta. `dashboard_masivo` saca a esos clientes de sus exports. |
| Nombres de las prioridades | `cartera_config.CUADRANTES` (P4 = "Cobertura Básica (Automático/IVR)" desde el 07-10-2026). |
| Tope de P1 por cartera | `P1_MAX_CUENTAS` de `00_motor_priorizacion.py` (Cartera_C 20,000), leído del texto del script. |
| Catálogo de tipificación | `OTROS\Código de Tipificación Prejudicial 2019 V 3.0.2.xlsx`; si no está, `catalogo_tipificacion.json` (copia). |

### Consulta a la BD (solo lectura)

```sql
SELECT o.idObligacion, d.documento, o.moneda, o.monto_campania, o.deuda_total
FROM obligacion o
INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
WHERE o.campana_id = :campana
  AND o.eliminado  = 0
  AND o.activo     = 1
```

Sin `JOIN` a `obligacioncartera`: así cada obligación sale una sola vez (ese `JOIN` multiplicaba la deuda de
Cartera_C, TAREA-041). La conexión es la de siempre: `db_config.get_engine()` con el `.env` de la carpeta `Scripts`.

## Algoritmo (`composicion_datos.py`)

Por cada cartera de `cartera_config.CARTERAS` que tenga motor (se salta `CARTERA_B_ACTIVA`) y carpeta del día de los
últimos 15 días:

1. **Carpeta del día:** la `Estrategia DD-MM (...)` más reciente que ya tenga `telefono_manejo_scoring_tel.csv`
   (el año se deduce: una carpeta de diciembre vista en enero es del año anterior).
2. **Lectura:** el archivo por lotes de 250 mil filas y solo 24 columnas; se queda con una fila por
   (`Doc_Cartera`, `idObligacion`). Cartera_C (millones de filas) tarda unos 20 segundos.
3. **BD:** trae las obligaciones de la campaña (`campana_id` del archivo) y reemplaza deuda, monto de campaña y
   moneda de cada obligación por los de la BD.
4. **Soles:** los montos en dólares se pasan a soles con TC 3.5 (convención EMPRESA).
5. **Cliente:** los datos del cliente salen de su primera fila; de sus deudas salen producto y descuento (los de la
   deuda más grande), año de castigo (el más antiguo), monedas, suma de deuda y cantidad de deudas.
6. **Puesto:** cada cliente se ordena por `valor_negociacion` de mayor a menor dentro de la base del día (como ordena
   el motor) y se guarda su puesto, junto con su `p_negociacion`.
7. **Guardado:** `datos\<CARTERA>.json`, comprimido (gzip + base64, formato columnar). El DOC se guarda codificado
   (clave de 48 bits); la página codifica igual los DOC del archivo de estrategia para cruzarlos. Va con la «firma»
   de los archivos usados (carpeta, tamaño y hora del archivo del día, de Alarmas y de Pagos) para saber si hay que
   rehacerlo.

### Cómo reparte el motor las prioridades (lo que explica la página)

`valor de negociación = p_negociacion × monto de campaña` (o la deuda total si no hay monto de campaña). El motor
ordena a los clientes de la cartera de mayor a menor valor:

| Prioridad | Quiénes | Motivo (`Cuadrante_Motivo`) |
|---|---|---|
| P1 · Gestión manual | El 20 % de mayor valor; en Cartera_C, solo los 20,000 de mayor valor (contando a los de seguimiento). Más todos los que están **en seguimiento** (negociación activa o alarma pendiente), sin importar su valor. | `valor de negociacion alto` / `en seguimiento` |
| P2 · Gestión mixta | Los que siguen, hasta el 40 % de mayor valor. | `valor medio-alto` |
| P3 · Barrido automático | Del 40 % al 70 %. | `valor medio (40-70%)` |
| P4 · Cobertura básica | El 30 % de menor valor y los que no tienen valor (monto en cero). **Se gestionan igual**: el banco exige cobertura de toda la cartera. | `valor bajo` / `sin valor` |

Todas las deudas de un cliente van en la misma prioridad. La página muestra, para cada grupo y para cada cliente
buscado, cuál de estos motivos lo puso ahí.

## Definiciones de la página

- **Por deuda / por cliente:** por deuda, producto, moneda, castigo, descuento y monto son los de cada obligación;
  prioridad, gestión, alarma, pago, operador y sueldo son del cliente y los heredan sus deudas.
- **Cobertura:** deudas (o clientes) de la estrategia sobre las de la base del día en ese mismo grupo.
- **Con contacto:** mejor código del mes con contacto directo o indirecto según el catálogo (1111-1129).
- **Sin gestión:** 0 gestiones en el mes (1157 = sin gestión).

## Archivos

| Archivo | Para qué |
|---|---|
| `Iniciar_Composicion.bat` | Abre el servidor y la página. |
| `Actualizar_Composicion.bat` | Arma todas las bases sin abrir la página. |
| `app.py` | Servidor local (Flask): página, bases, estado de la BD, actualización sola y botón «Actualizar». |
| `composicion_datos.py` | El algoritmo: lee la carpeta del día, consulta la BD y arma `datos\<CARTERA>.json`. |
| `pagina\composicion.html` | La página (todo el análisis corre en el navegador). |
| `catalogo_tipificacion.json` | Copia del catálogo oficial de tipificación, por si el Excel no está. |
| `datos\` | Bases armadas. Tienen datos de clientes: **no van al repositorio** (`.gitignore`). Se pueden borrar: se rehacen solas. |

Requisitos: los mismos del pipeline y de los dashboards (Python con pandas, numpy, flask, sqlalchemy, pymysql,
python-dotenv y openpyxl) y `EMPRESA_DATA_ROOT` definido (igual que para el motor).

## Si algo falla

- **"BD sin conexión"**: la página funciona igual con la base ya armada; al rehacerla usa los montos del archivo y lo
  avisa. Revisa la VPN y el `.env` de `Scripts`.
- **Una pestaña dice que se está armando**: espera (Cartera_C ~20-60 s). Si dice «no se pudo armar», el mensaje dice
  por qué (por ejemplo, la carpeta del día todavía no tiene `telefono_manejo_scoring_tel.csv` porque el pipeline no
  terminó).
- **"Sin servidor"**: se cerró la ventana negra. Vuelve a abrir `Iniciar_Composicion.bat`.
- **Puerto ocupado**: ya hay otra ventana del servidor abierta; usa esa o ciérrala.
- **Para empezar de cero**: borra la carpeta `datos\` y vuelve a abrir el servidor.

## Agregar una cartera

Si la cartera está en `cartera_config.CARTERAS`, corre el motor y tiene carpeta del día reciente, aparece sola como
pestaña. El nombre de la pestaña sale de `ETIQUETAS` en `composicion_datos.py` (o del nombre de la cartera).

## Historial

- 2026-10-07 · v1.1 (Equipo, pedido de Analista): botón «Exportar esta vista (HTML)».
- 2026-10-07 · v1.0 (Equipo, pedido de Analista): primera versión. Reemplaza a la página publicada con datos fijos del 07-10
  (`Composicion_Estrategia_Pred.html`): ahora no trae ningún archivo precargado, tiene pestañas y se actualiza sola
  desde la carpeta del día y la BD.
