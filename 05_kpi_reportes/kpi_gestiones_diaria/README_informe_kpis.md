# Informe de KPIs de gestiones diarias

Genera, por grupo de ejecutivos («Etapa de formación» y «Fabricación»), un informe HTML (para pegar en un correo) y un Excel con tres tablas de KPIs de cierre: **Fecha › Ejecutivo › Origen**, **Entidad › Rango** y **Ejecutivo › Rango**. Se usa desde una página en el navegador: eliges la cartera y las fechas, **Actualizar** y **Exportar**. Los datos salen directamente de la base (solo lectura).

## Instalación (una sola vez por PC)
1. Tener Python 3.12 o más nuevo, y que `python` funcione en una consola.
2. Doble clic en `Instalar_Requisitos.bat`: instala pandas, openpyxl, pymysql y flask, crea el `.env` a partir de `.env.ejemplo` y lo abre en el Bloc de notas. Completa ahí los datos de conexión a la base (pídeselos a Analista) y guárdalo. El `.env` lleva la contraseña: no lo compartas ni lo subas a ningún lado.
3. Opcional: doble clic en `Crear_Acceso_Directo_Informe.bat` para crear el acceso directo «Informe de KPIs» (se puede copiar al escritorio).

## Uso
- Doble clic en `Abrir_Informe_KPIs.vbs` (o en el acceso directo): se abre la página en el navegador, sin ventana negra.
- Elige la cartera, la campaña y las fechas, y pulsa **Actualizar**. F5 vuelve a consultar la base.
- **Campaña:** «Campaña activa» es lo de siempre. Para ver una campaña pasada (por ejemplo octubre), elígela en la lista: las fechas pasan solas a su periodo (hasta hoy si sigue en curso) y deben quedar dentro de esa campaña. La lista trae las 12 últimas campañas de la cartera. Cartera_G solo usa sus campañas activas.
- **Exportar a salida** guarda el HTML y el Excel en la carpeta `salida` (`informe_<grupo>_<CARTERA>.html` y `.xlsx`).
- En el HTML, antes de copiar al correo, pulsa «Expandir todo» en cada tabla para que se copie completo.
- Al cerrar la pestaña, el programa se apaga solo en unos 15 s. Si el navegador se cae sin avisar, se apaga a los 5 minutos.

## Si algo falla
- Si la página no arranca, sale una ventanita con el error. `Lanzar_Informe_KPIs.bat` abre lo mismo con la ventana negra a la vista, para ver todo el detalle (y si falta flask, lo instala).
- `app_informe_kpis.log` guarda lo que hace el programa: pestañas que se abren y se cierran, consultas y errores. Para verlo en vivo, en PowerShell dentro de esta carpeta: `Get-Content .\app_informe_kpis.log -Wait -Tail 30 -Encoding UTF8`. El estado del momento: http://127.0.0.1:5003/estado
- Para apagarlo al instante: Administrador de tareas → **Python** → **Finalizar tarea**.
- Si Windows abre los `.pyw` con el Python de la Microsoft Store, ese Python no ve los paquetes del Python de la consola: por eso se abre con el `.vbs`, y el `.pyw` por sí solo le pide al Explorador abrir el `.vbs`.
- El acceso directo guarda rutas fijas: si mueves la carpeta o actualizas Python, vuelve a correr `Crear_Acceso_Directo_Informe.bat`.
- La página solo funciona en la misma PC (127.0.0.1:5003).

## Archivos
| Archivo | Para qué |
|---|---|
| `generar_informe_kpis.py` | El informe: consultas, cálculos, HTML y Excel. También se puede correr solo: `python generar_informe_kpis.py` |
| `app_informe_kpis.py` | La página local (127.0.0.1:5003) |
| `Abrir_Informe_KPIs.vbs` | Abre la página sin ventana (doble clic) |
| `Abrir_Informe_KPIs.pyw` | El lanzador que usan el `.vbs` y el acceso directo |
| `Crear_Acceso_Directo_Informe.bat` | Crea o rehace el acceso directo «Informe de KPIs» |
| `Lanzar_Informe_KPIs.bat` | Abre la página con la ventana negra a la vista (para ver errores) |
| `Instalar_Requisitos.bat`, `requirements.txt` | Instalan los paquetes de Python |
| `.env.ejemplo` | Plantilla del `.env` (datos de conexión) |
| `salida\` | Donde quedan los informes exportados |

## Detalle técnico

### Configuración (cabecera de `generar_informe_kpis.py`)
- `DESDE` / `HASTA`: período (inclusive). Con `None` se preguntan al ejecutar (Enter = día 1 del mes y hoy).
- `CARTERAS`: carteras disponibles (57 COD_AX-Cartera_A, 50 CARTERA_B Castigo, 39 Cartera_O, 19 Cartera_C y Cartera_G) y cómo se arman sus grupos.
- `FORMACION` y `FABRICACION`: grupos de Cartera_A, agentes `{ID: nombre}` (el orden es el de las filas).
- `TIPOS_GESTION`, `TIPO_CAMBIO_USD`: filtros de las consultas.
- `SALIDA`: carpeta de salida.
- Conexión: archivo `.env` junto al script (`DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`; Cartera_G: `DB_NAME_CARTERA_G`, `CARTERA_G_CAMPANA_ID`, `CARTERA_G_GESTOR_IDS` y, opcionales, `DB_HOST_CARTERA_G`, `DB_PORT_CARTERA_G`, `DB_USER_CARTERA_G`, `DB_PASSWORD_CARTERA_G`). Una variable de entorno con el mismo nombre tiene prioridad.

### Por consola
`python generar_informe_kpis.py` pregunta la cartera y las fechas. Parámetros opcionales (tienen prioridad sobre la cabecera): `--cartera` (57, 50, 39, 19 o CARTERA_G), `--formacion "310:Nombre,313"`, `--fabricacion ...`, `--nombre-formacion`, `--nombre-fabricacion`, `--desde`, `--hasta`, `--salida`, `--config grupos.json`. Si indicas un grupo por línea de comandos o con `--config`, el otro grupo no se toma de la cabecera.

### Consultas
Gestiones, Compromisos (por fecha de la gestión en que se registró), Pagos y Agentes, con las fechas como parámetros; después, Clientes (capital en soles y cosecha, por `Deudor_id`) solo de los deudores con gestiones, promesas o pagos en el período, sumando todas sus obligaciones de las campañas activas (Cartera_G mantiene su propia consulta). Gestiones y Compromisos llevan `STRAIGHT_JOIN` para que MySQL arranque por la fecha de la gestión. El rango de capital: vacío → «Sin rango»; ≤500 → R1; ≤1000 → R2; ≤3000 → R3; ≤5000 → R4; ≤15000 → R5; mayor → R6.

Cartera_C (19): la tabla por entidad va por cosecha, cada una tal cual (COS1, COS2, COS3, COS4, COS5, COD_IB9, CARTERA_E XII; vacía = «Sin cosecha»); primero las cosechas con más gestiones del grupo, luego las que solo tienen promesas o pagos y al final «Sin cosecha» y «Otros». En las demás carteras las cosechas se agrupan por prefijos (CARTERA_E, COD_DQP, COD_IB, COD_FP, CARTERA_G) y el resto va a «Otros» (`ENT_PREFIJOS`).

### Reglas principales
- Las fechas deben estar dentro de la campaña activa de la cartera (inicio y fin en Crm_Sistema), y la cartera debe tener una sola campaña activa; si no, se avisa y no se genera el informe. Si se elige una campaña (página: lista «Campaña»; consola: `--campana <id>`), se usa esa, activa o pasada, siempre que sea de la cartera y no esté eliminada; las fechas deben caer dentro de ella (Analista, 2026-11-02). En Cartera_A los grupos Formación y Fabricación son listas fijas de ejecutivos: en una campaña pasada solo salen los de esas listas. Cartera_G (otra base) usa todas sus campañas activas en la página y pregunta cuál en la consola.
- Un ID no puede estar en los dos grupos. Si solo hay un grupo, solo se genera ese informe.
- Gestiones se atribuyen al `Agente_id` de Gestiones, promesas al de Compromisos y pagos al de Pagos.
- Los clientes distintos se cuentan dentro de cada fila; las subfilas no suman la fila principal. Solo se muestran filas con actividad; los agentes sin actividad se listan en la nota al pie.
- Si la fecha final supera el último día con datos, solo se muestran los días con datos y la nota al pie indica el último día disponible.
- En la tabla por fecha y ejecutivo, Cierre usa promesa y pago del mismo día (también en su fila Total).
- Origen (tercer nivel de la primera tabla, `gestion.origenCrm_Sistema_id`): cada asesor de cada día se abre por el módulo de Crm_Sistema de donde vino la gestión: Marcador (predictivo), Estrategia, Segmentación, Alarmas, Búsqueda, Inbounds, Negociación y Sin origen. Los orígenes suman las gestiones y el monto prometido del asesor; pagos, recaudo, cierre y ticket van en «—» porque un pago no está ligado a una gestión. Cartera_G no tiene origen: su tabla queda en dos niveles.
- Una gestión cuyo cliente no está en las obligaciones de las campañas se mantiene y se clasifica como «Otros» / «Sin rango».

### Validación
Por cada grupo se comprueban las gestiones por entidad contra el total y el recaudo contra la suma de pagos del período; la página muestra «Comprobaciones: OK» o «FALLA». En la consola, si una comprobación falla, el código de salida es 1.

### HTML y Excel
HTML con estilos en línea y sin librerías externas; al abrirlo, el JavaScript contrae las subfilas (sin JavaScript todo se ve expandido). Excel con una hoja por tabla más una hoja «Notas»; las subfilas usan agrupación de Excel (+/−) y la primera hoja tiene tres niveles.

### La página
`app_informe_kpis.py` (Flask, un solo hilo, solo en 127.0.0.1:5003). La pestaña avisa cada 10 s que sigue abierta y se despide al cerrarse; sin pestañas ni consultas en curso, el programa se apaga a los 15 s (5 min sin señales si el navegador se cayó). Las pestañas de una vez anterior del programa no lo mantienen encendido. Una consulta en curso nunca se corta.
