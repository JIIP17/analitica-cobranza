# Guía Docker — cargador-cartera_b (desde cero)

> **Uso diario: no necesitas nada de esta guía.**
> Abre Docker Desktop, deja el Excel en `Downloads`, y en VS Code:
>
> | Acción | Cómo |
> |---|---|
> | Cargar asignación del día | **Ctrl+Shift+B** |
> | Elegir otro archivo / campaña | Ctrl+Shift+P → `run task` |
> | Solo regenerar el IVR | Ctrl+Shift+P → `run task` → *Generar solo el IVR* |
>
> Los scripts `asignacion_activa.ps1` e `ivr_activa.ps1` arman el `docker run`,
> validan que Docker esté prendido y calculan la contraseña del Excel.
> Lo de abajo es para entender qué hacen por dentro.

---

## 1. ¿Qué es Docker?

Tu proyecto es Python. Para correrlo necesitas: Python 3.11, pandas, openpyxl,
msoffcrypto, sqlalchemy, mysql-connector... instalados en las versiones correctas.
Si instalas eso a mano en tu Windows, funciona en tu PC y falla en la del compañero
("en mi máquina sí funciona").

Docker resuelve eso empaquetando **el sistema operativo mínimo + Python + las
librerías + tu código** en un solo bloque. Tres conceptos:

| Concepto | Analogía | En tu proyecto |
|---|---|---|
| **Dockerfile** | La receta | `docker/Dockerfile` |
| **Imagen** | El plato ya cocinado y congelado | `cargador-cartera_b:dev` |
| **Contenedor** | El plato servido y calentado ahora | lo que crea `docker run` |

El contenedor está **aislado**: no ve tu disco C: ni tus archivos, salvo lo que le
"prestes" explícitamente. Eso es lo que hacen los `-v`.

### El Dockerfile de tu proyecto, línea por línea

```dockerfile
FROM python:3.11-slim        # base: Linux mínimo con Python 3.11
WORKDIR /app                 # carpeta de trabajo DENTRO del contenedor
COPY requirements.txt .      # copia la lista de librerías
RUN pip install -r requirements.txt   # las instala (queda grabado en la imagen)
COPY app/ ./app/             # copia tu código
COPY configs/ ./configs/     # copia los YAML de formatos
COPY docker/start.sh /app/start.sh
CMD ["/app/start.sh"]        # comando por defecto (lo vas a sobreescribir)
```

Importante: `COPY app/` significa que **el código queda congelado dentro de la
imagen**. Si editas un `.py`, tienes que reconstruir la imagen o el contenedor
seguirá usando el código viejo.

---

## 2. Instalación (una sola vez)

1. Descarga **Docker Desktop for Windows** desde docker.com.
2. Instálalo. Si te pide habilitar **WSL 2**, acepta (es el Linux que Docker usa por debajo).
3. Reinicia la PC.
4. Abre Docker Desktop y espera a que el ícono de la ballena diga "Engine running".
5. Verifica en PowerShell:

```powershell
docker --version
docker run --rm hello-world
```

Si `hello-world` imprime un mensaje de bienvenida, ya está listo.

---

## 3. Paso que te falta: CONSTRUIR la imagen

El comando que te dieron dice `cargador-cartera_b:dev`. Esa imagen **no existe todavía en
tu PC** — hay que crearla. Sin esto, `docker run` falla con
`Unable to find image 'cargador-cartera_b:dev' locally`.

```powershell
cd "C:\Users\usuario\Downloads\cargador-cartera_b"
docker build -f docker/Dockerfile -t cargador-cartera_b:dev .
```

- `-f docker/Dockerfile` → dónde está la receta
- `-t cargador-cartera_b:dev` → el nombre (`cargador-cartera_b`) y la etiqueta/versión (`dev`)
- `.` → el "contexto": la carpeta que Docker le manda al constructor (el punto final es obligatorio)

Tarda 1–3 minutos la primera vez. Verifica con `docker images`.

**Reconstruye cada vez que cambies código en `app/` o `configs/`.**

---

## 4. El comando de ejecución, pieza por pieza

Versión corregida para tu PC (tu usuario es `Analista`, no `User`):

```powershell
cd "C:\Users\usuario\Downloads\cargador-cartera_b"
mkdir "C:\Users\usuario\Downloads\out" -Force

docker run --rm `
  -v "C:\Users\usuario\Downloads:/data" `
  -v "C:\Users\usuario\Downloads\out:/out" `
  --env-file .\.env.local `
  -e EXCEL_PASSWORD="<OCULTO>" `
  -e CAMPANA_ID=784 `
  -e IVR_PROVEEDOR_IVR1_AUTO=1 `
  cargador-cartera_b:dev python -m app.tools.run_local --type Asignacion --file /data/Activa_20260804.xlsx --out-dir /out
```

### Desglose

| Parte | Qué significa |
|---|---|
| `` ` `` al final de línea | Continuación de línea **de PowerShell** (en CMD sería `^`, en Linux `\`). No es de Docker. Nada puede ir después del backtick, ni un espacio. |
| `docker run` | Crea y arranca un contenedor |
| `--rm` | Al terminar, borra el contenedor. Sin esto se te acumula basura. Los archivos en `/out` **sí sobreviven** porque están montados a tu disco. |
| `-v "C:\...\Downloads:/data"` | **Volumen**: monta tu carpeta Downloads dentro del contenedor como `/data`. Es una ventana bidireccional: el contenedor lee tu Excel real. |
| `-v "C:\...\Downloads\out:/out"` | Monta la carpeta de salida. Lo que el programa escriba en `/out` aparece en tu Windows. **Sin esto, los resultados se pierden al terminar.** |
| `--env-file .\.env.local` | Carga variables de entorno desde ese archivo (las credenciales de la BD). Es ruta **relativa**: tienes que estar parado en la carpeta del proyecto. |
| `-e VAR="valor"` | Define una variable suelta. Estas **pisan** a las del `--env-file`. |
| `cargador-cartera_b:dev` | La imagen a usar. Todo lo que va **antes** es config de Docker; todo lo que va **después** es el comando dentro del contenedor. |
| `python -m app.tools.run_local ...` | El comando real. Reemplaza al `CMD` del Dockerfile. |

### Las variables de entorno

| Variable | De dónde sale | Para qué |
|---|---|---|
| `DB_WRITE_URL` / `DB_READ_URL` | `.env.local` | Conexión MySQL a los RDS de AWS. Ahí escribe deudores, obligaciones, teléfonos y correos. |
| `AWS_DEFAULT_REGION` | `.env.local` | Región AWS (`us-east-1`) |
| `EXCEL_PASSWORD` | `-e` | Contraseña del Excel de CARTERA_B. <OCULTO> = `<OCULTO>` para agosto 2026. |
| `CAMPANA_ID` | `-e` | ID de campaña en la BD. **Obligatorio** para Asignación; si falta, sale con código 2. |
| `IVR_PROVEEDOR_IVR1_AUTO` | `-e` | Si vale `1`, después de cargar la asignación ejecuta automáticamente el export IVR/Proveedor_Ivr1. |

### Los argumentos del script

| Argumento | Significado |
|---|---|
| `--type Asignacion` | Proceso a correr. Opciones: `Asignacion`, `Pagos`, `IVR_PROVEEDOR_IVR1`, `DatasetDeudas`, `CorreoMasivo`. Los últimos tres no necesitan archivo, solo `CAMPANA_ID`. |
| `--file /data/Activa_20260804.xlsx` | Ruta **dentro del contenedor**. Como montaste Downloads en `/data`, esto apunta a `C:\Users\usuario\Downloads\Activa_20260804.xlsx`. Nunca pongas rutas de Windows aquí. |
| `--out-dir /out` | Dónde escribe resultados (dentro del contenedor → tu carpeta `out`) |

---

## 5. Qué hace realmente el proceso

1. Abre el Excel; si está cifrado lo desencripta con `EXCEL_PASSWORD` (msoffcrypto).
2. Valida que existan las hojas requeridas contra `configs/defaults/formats/asignacion.yaml`
   (hojas ASIGNACION, TELEFONO, CORREO; normaliza encabezados con alias y fuzzy match).
3. **Escribe en la base de datos MySQL**: upsert de `deudor`, `obligacion`
   (marcando las que ya no vienen), `telefono` y `correo`.
4. Si `IVR_PROVEEDOR_IVR1_AUTO=1`, corre la query de IVR y genera un Excel con
   `doc, tel, var1..var9` para la campaña.
5. Deja en `/out`: `result.json` (resumen), `errors.csv` (filas con problema) y los Excel generados.

### Códigos de salida (`echo $LASTEXITCODE` en PowerShell)

| Código | Significado |
|---|---|
| 0 | Todo OK |
| 1 | No diste `--file` ni `--s3-uri` |
| 2 / 12 | Falta `CAMPANA_ID` |
| 3 | Falta una hoja requerida |
| 4 | No existe el archivo (revisa el montaje y el nombre) |
| 5 | Contraseña incorrecta |
| 6 | No se pudo abrir el Excel |
| 7 | Error leyendo de S3 |
| 10 | Terminó pero con filas con error → revisa `errors.csv` |

---

## 6. Checklist antes de correr

- [ ] Docker Desktop abierto y corriendo
- [ ] `docker build -f docker/Dockerfile -t cargador-cartera_b:dev .` ejecutado
- [ ] Estás parado en `C:\Users\usuario\Downloads\cargador-cartera_b` (por el `--env-file` relativo)
- [ ] Las rutas dicen `Analista`, no `User`
- [ ] El archivo `Activa_20260804.xlsx` existe en `C:\Users\usuario\Downloads\`
- [ ] La carpeta `C:\Users\usuario\Downloads\out` existe
- [ ] Tienes red hacia los RDS de AWS (VPN / IP autorizada en el security group)
- [ ] `CAMPANA_ID=784` es la campaña correcta

---

## 7. Errores que vas a ver y cómo resolverlos

**`Unable to find image 'cargador-cartera_b:dev' locally`**
No construiste la imagen. Sección 3.

**`docker: error during connect ... The system cannot find the file specified`**
Docker Desktop no está arrancado.

**`[ERROR] No existe el archivo: /data/Activa_20260804.xlsx`**
El montaje o el nombre está mal. Diagnostica listando lo que el contenedor ve:
```powershell
docker run --rm -v "C:\Users\usuario\Downloads:/data" cargador-cartera_b:dev ls -la /data
```

**`open .env.local: The system cannot find the file`**
No estás en la carpeta del proyecto. Haz `cd` primero o usa la ruta absoluta.

**`[ERROR] La contraseña es incorrecta`**
Ajusta `EXCEL_PASSWORD` al mes correspondiente (<OCULTO>).

**Se queda colgado y luego error de conexión MySQL**
No hay ruta de red al RDS. Verifica VPN y que tu IP pública esté en el security group.
Puedes probar solo la conexión:
```powershell
docker run --rm --env-file .\.env.local cargador-cartera_b:dev python -m app.tools.test_db
```

**Editaste un `.py` y no cambia nada**
El código está copiado dentro de la imagen. Reconstruye (`docker build ...`).
Para desarrollo puedes montar el código encima: agrega
`-v "C:\Users\usuario\Downloads\cargador-cartera_b\app:/app/app"`.

---

## 8. Hallazgos del análisis (cosas a corregir con tu equipo)

1. **Credenciales en texto plano.** `.env.local` tiene usuario y contraseña de dos
   RDS de producción. Está en `.gitignore` y `.dockerignore` (bien), pero conviene
   moverlas a AWS Secrets Manager — el código ya soporta `DB_WRITE_SECRET_ARN` /
   `DB_READ_SECRET_ARN`.

2. **El patrón de contraseña está roto.** `.env.local` define
   `EXCEL_PASSWORD_PATTERN=<OCULTO>{YYYYMM}` y `configs/defaults/runtime.env` define
   `CARTERA_B{YYYYMMDD}`, pero `excel_reader._render_pattern()` solo reemplaza `{YYYY}`,
   `{MM}` y `{DD}` por separado. Un patrón `{YYYYMM}` **no se sustituye nunca**.
   Por eso hay que pasar `EXCEL_PASSWORD` a mano. Arreglo: usar `<OCULTO>`
   o agregar los reemplazos combinados en la función.

3. **Esto escribe en producción.** No es un proceso de solo lectura: hace upserts
   reales en `deudor`, `obligacion`, `telefono`, `correo`. Prueba primero contra
   una BD de staging o con un archivo pequeño.

4. **Sin `.env.example`.** Un archivo plantilla ayudaría a que otros levanten el
   entorno sin pasarse credenciales por chat.
