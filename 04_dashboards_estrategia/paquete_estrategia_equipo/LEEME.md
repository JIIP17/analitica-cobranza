# Estrategia diaria del equipo · versión 24-nov-2026

**Empieza aquí.** Esta carpeta es todo lo que necesitas para armar tu estrategia del día en tu PC, con tus propias carpetas, sin tocar la foto del día de Analista y sin cargar la base de datos.

## Instalar (una vez, unos 5 minutos)

1. **Copia esta carpeta** a tu PC, fuera de OneDrive y en una ruta fija. Lo normal es `C:\EMPRESA_DATA`. No uses `C:\EMPRESA_SCRIPTS`: esa es la carpeta de la corrida nocturna.
2. **Doble clic en `INSTALAR.bat`.** Hace todo solo:
   - busca Python 3.13 o 3.12 (si no lo tienes, te dice cómo instalarlo);
   - crea el entorno `.venv` e instala las librerías (pandas 2.3.3);
   - crea tus carpetas en **`C:\EMPRESA_EQUIPO`** (te pregunta; ENTER acepta), una por cartera con su `ESTRATEGIA_DIARIA`;
   - busca en tu OneDrive la carpeta de Analista `BD_HISTORICO_Cartera_C` (base de Cartera_R, solo lectura) y arma tu `.env`. Te pide los datos de la BD si faltan; la clave no se ve al escribirla;
   - prueba la conexión a la BD;
   - crea en el escritorio **«Estrategia diaria»** y **«Control Strategy - GO»** (dashboard).
3. **Cartera_R (19):** necesitas agregar a tu OneDrive la carpeta de Analista `BD_HISTORICO_Cartera_C`. Sigue **`LEEME_CARTERA_C.md`** y vuelve a correr `INSTALAR.bat`.

`INSTALAR.bat` se puede volver a correr cuando quieras, por ejemplo después de conectar la base o al cambiar de PC. No borra nada y guarda un respaldo del `.env`.

## Usar (cada día)

Doble clic en **«Estrategia diaria»** (o `EJECUTAR.bat`): eliges las carteras y los PASOS.

| PASOS | Qué hace | Cuándo |
|---|---|---|
| **1** | Solo Alarmas y Pagos (segundos) | A media jornada, cuando alguien paga |
| **2** | Alarmas, Pagos y `telefono_manejo.csv` | **Lo normal**, en la mañana |
| **3** | Solo correos (`correos.csv`), con el `telefono_manejo.csv` de hoy | Solo cuando los pidan (antes, la 2) |

- **Cartera_R (19)** usa la base de teléfonos que arma la noche de Analista (en `BD_HISTORICO_Cartera_C`, solo lectura) y vuelve a bajar los teléfonos de los clientes gestionados desde que se armó (segundos). El ranking de teléfonos lo deja la noche en un archivo junto a la base y se lee en segundos (TAREA-079; antes, 6–7 minutos desde la BD). Cada paso muestra su tiempo.
- **Las demás carteras** (CARTERA_B Castigo, Cartera_A, Cartera_H, CARTERA_B Activa, Cartera_O, Cartera_G) bajan sus teléfonos directo de la BD. Son chicas y corren rápido.
- La **prioridad (P1–P4) y el Score** de Cartera_R, CARTERA_B Castigo y Cartera_A vienen de la corrida nocturna de Analista (salen en `telefono_manejo.csv`). En Cartera_R y CARTERA_B Castigo también el **ranking de cada teléfono** (`Score_Numero` y `Rank`): no se corre el 03.
- Nadie del equipo descarga ni reemplaza bases.

Tus archivos quedan en:
```
C:\EMPRESA_EQUIPO\<cartera>\ESTRATEGIA_DIARIA\AAAA-MM\Estrategia DD-MM (<id>-<nombre>)\
    Alarmas.csv · Pagos.csv · telefono_manejo.csv · correos.csv (solo con PASOS 3) · telefono_manejo_scoring_tel.csv
```
En el dashboard, «cargar ruta» → esa carpeta.

## SMS diario (Cartera_A) · desde el 24-nov-2026

Dos scripts hacen todo el SMS del día, sin abrir el dashboard ni subir el archivo a mano:

1. **`sms_diario.py`** arma el CSV de «SMS corto»: corre `master_strategy` (PASOS 2), el `03`, y el Dashboard por dentro (quita Alarmas y Pagos, cosechas CARTERA_E01 a CARTERA_E06, **1 teléfono por cliente**, el mejor según el Rank). Deja `AAAAMMDD_SMSC_CRA.csv` y su `_resumen.txt` en la carpeta del día y revisa las reglas de Crm_Sistema: documento de 8 o más, teléfono de 9 dígitos que empieza en 9 y mensaje de hasta 160 caracteres. **No envía nada.**
   ```powershell
   python sms_diario.py                                   # tenor 1
   python sms_diario.py --plantilla "{banco}: {nombre_deudor}, … al {nro_operador}."   # tenor propio
   ```
2. **`sms_crm_sistema.py`** abre Crm_Sistema en un Chrome visible (Digital > Enviar SMS), elige la cartera y la campaña del mes, sube el CSV y comprueba la vista previa. **Sin `--enviar` no envía nada.** Con `--enviar` recorre las ventanas de Crm_Sistema comprobando cada una y **se detiene a pedir ENVIAR**; solo entonces confirma el envío.
   ```powershell
   python sms_crm_sistema.py              # hasta la vista previa
   python sms_crm_sistema.py --enviar     # pide ENVIAR antes de mandar
   ```
   La primera vez, Crm_Sistema pide iniciar sesión **en la ventana que se abre**: entras tú. El script no guarda ni escribe tu clave, y la sesión queda en `%LOCALAPPDATA%\EMPRESA\crm_sistema_perfil`. Necesita Playwright (`pip install playwright`) y Google Chrome. Cada corrida deja una línea en `sms_crm_sistema_log.txt`, en la carpeta del día, sin datos de clientes.

**Regla del envío (Analista):** antes de enviar se revisa el resumen; justo antes se vuelve a correr `sms_diario.py` completo, para quitar a quien pagó o tiene una alarma nueva, y al terminar se revisa el resumen otra vez.

**Con Claude Code (desde el 25-nov-2026):** abre este repositorio y di «enviar SMS <archivo>» (por ejemplo «enviar SMS el de Cartera_A de hoy»). La skill `.claude/skills/enviar-sms/SKILL.md` da el resumen y solo envía con tu «sí» (desde el 27-11-2026 sin fila de control); sirve para cualquier cartera (toma `Cartera_id` del archivo).

**Cómo funciona por dentro `sms_crm_sistema.py`** (automatización de navegador con Playwright, no scraping): ver `LEEME_SMS_CRM_SISTEMA.md`.

## Reglas

- **Nunca** pongas tu carpeta de datos (`EMPRESA_DATA_ROOT` o un `EMPRESA_DIR_*` de cartera) en las carpetas de Analista (`BD_HISTORICO_*`): el script se detiene si lo haces. Esa es la foto del día de Analista. La única excepción es `EMPRESA_DIR_BASE_TELEFONOS`, que pone `INSTALAR.bat` y solo se lee.
- Evita correr de **19:30 a 21:00**: a las 20:00 corre la carga nocturna y la BD está ocupada.
- Cierra los CSV en Excel antes de correr; si están abiertos, el script espera.
- El `.env` tiene la clave de la BD: es solo de tu PC, no lo compartas ni lo subas a OneDrive.

## Si algo falla

| Mensaje | Qué hacer |
|---|---|
| «No encontré Python 3.13 ni 3.12» | `py install 3.13` (o python.org) y otra vez `INSTALAR.bat` |
| «La carpeta .venv es de otra versión» | Borra la carpeta `.venv` y otra vez `INSTALAR.bat` |
| «No está la base de teléfonos de la campaña…» (Cartera_R) | Ver `LEEME_CARTERA_C.md`. Mientras tanto PASOS 1 funciona |
| «… apunta a una carpeta de Analista (BD_HISTORICO_*)» | Otra vez `INSTALAR.bat` (desactiva esa línea del `.env`) |
| «TERMINÓ CON ERRORES en …» | Lee el detalle de esa cartera; las demás sí se generaron |
| No conecta a la BD | Revisa `DB_HOST`, `DB_USER` y `DB_PASSWORD` del `.env` y tu internet/VPN; pregunta a Analista si el servidor permite tu red |

## Archivos

| Archivo | Qué es |
|---|---|
| `INSTALAR.bat` · `preparar_equipo.py` | Instalación y carpetas (se puede repetir) |
| `EJECUTAR.bat` · `run_pipeline.py` | Menú diario |
| `master_strategy.py` | Crea la carpeta del día y corre `alarmas`, `pagos` y `telefonos1` (PASOS 3: solo `correos`) |
| `telefonos1.py` | `telefono_manejo.csv` (Cartera_R con la base de Analista y el refresco de lo gestionado; las demás, directo). En Cartera_R y CARTERA_B Castigo agrega `Score_Numero` y `Rank` de la noche |
| `03_scoring_telefonos.py` | Orden de los teléfonos (`Rank`) de las demás carteras; no usa la BD. Cartera_R y CARTERA_B Castigo traen el de la noche |
| `score_telefono_bd.py` | Ya no se corre (TAREA-077: el ranking lo trae `telefonos1.py`); queda de respaldo |
| `Cartera_G_telefonos_2.py` | Cartera_G desde su BD |
| `sms_diario.py` · `sms_crm_sistema.py` | SMS diario de Cartera_A: arma el CSV y lo sube y envía en Crm_Sistema (ver «SMS diario») |
| `cartera_config.py` · `db_config.py` · `.env` | Configuración. `CARTERAS_CON_BASE` dice qué carteras usan la base de Analista |
| `Dashboard de Estrategia\` | Dashboard «Control Strategy - GO» (antes `dashboard_masivo\`); ver su `LEEME.md` |
| `CAMBIOS.md` | Qué cambió respecto a VERSION_EQUIPO_V3 |
| `_PARA_Analista\` | Ya no se usa (TAREA-075: publicar la base; Analista decidió el 5-nov no publicarla). No lo copies |
