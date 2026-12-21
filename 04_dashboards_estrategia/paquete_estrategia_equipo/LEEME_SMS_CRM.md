# sms_crm_sistema.py — qué es y cómo funciona

*Explicación técnica breve. Cómo se usa en el día a día: `LEEME.md`, sección «SMS diario».*

## ¿Qué es?

**Automatización de navegador, también llamada RPA web.** No es web scraping.

Es una automatización hecha con **Python y Playwright**. El script abre Crm_Sistema en Chrome y hace los mismos pasos que haría una persona:
1. elige la cartera y la campaña;
2. sube el CSV;
3. confirma las ventanas de envío.

En cada paso comprueba que lo que muestra Crm_Sistema cuadre con el archivo, y **solo envía con confirmación**.

| | |
|---|---|
| **Objetivo** | Hacer una tarea en la página, como la haría una persona |
| **Qué hace** | Elige opciones, sube un archivo, da clics y lee mensajes para comprobar |
| **Ejemplo** | Llenar el formulario de Crm_Sistema y apretar «Enviar» |

**Diferencia con el web scraping:** el scraping *saca* datos de una página. Este script *hace una tarea* en ella y solo lee la página para verificar, por ejemplo que diga «120 registros», «Sin errores» o «PROVEEDOR_SMS1».

## Detalles importantes

- **No usa la API de Crm_Sistema.** El script no llama directo al servidor. Da los clics en la página real, y el propio JavaScript de Crm_Sistema hace el envío (`AjaxEnviarMasivo`). Así pasa por todas las validaciones de Crm_Sistema, igual que si lo hicieras a mano.
- **Inicio de sesión.** Si la página pide iniciar sesión, el script espera hasta 5 minutos a que la persona entre en la ventana. Nunca escribe ni guarda la clave. La sesión queda en el perfil `%LOCALAPPDATA%\EMPRESA\crm_sistema_perfil`, como en un Chrome normal.
- **Selectores HTML.** Para saber dónde hacer clic, el script usa el `id` de cada elemento de la página. Por eso el código se ve casi todo como HTML:

| Selector | Qué es en la página |
|---|---|
| `#sel-cartera` · `#sel-campana` | Listas de cartera y campaña |
| `#fileInput` | Recuadro para subir el archivo |
| `#total-registros` | Total de la vista previa |
| `#btnEnviarSms` | Botón «Enviar SMS» |
| `#smsapi-modal` · `#smsapi-mtitle` | Ventanas emergentes y su título |

Los ids y el orden de las ventanas salieron de revisar la página y su JavaScript (`sms.api.js`). **Si Crm_Sistema cambia su página, puede que haya que actualizarlos.**

## El flujo, paso a paso

```
CSV ─► 1. revisar el archivo ─► 2. abrir Chrome ─► 3. login (lo hace la persona, si lo pide)
    ─► 4. elegir cartera y campaña, y cruzarlas con Cartera_id / Campana_id del CSV
    ─► 5. subir el archivo ─► 6. comprobar la vista previa (mismo total, sin advertencias)
    ─► 7. ventanas de envío: Vista previa · Configurar envío · Confirmar envío masivo
    ─► 8. pide ENVIAR ─► «Sí, enviar» y «Sí, confirmar» ─► «¡Envío completado!» (#proceso)
    ─► 9. una línea en sms_crm_sistema_log.txt
```

Si algo no cuadra en los pasos 1, 4, 6 o 7, **se detiene sin enviar**.

## Las partes del código (dentro de `main()`)

1. **Revisar el archivo:** columnas `Documento`, `Telefono` y `Speech`, y de 1 a 5,000 filas (el límite de la página). Esto pasa antes de abrir el navegador.
2. **Abrir Chrome:** `launch_persistent_context(PERFIL, channel="chrome", headless=False, slow_mo=250)`. El navegador queda visible y va un poco lento para que se pueda seguir.
3. **Login:** si la dirección contiene «login», el script espera a la persona.
4. **Cartera y campaña:** `page.select_option("#sel-cartera", …)`. Si el CSV es de otra cartera o campaña, no sube nada.
5. **Subir:** `page.set_input_files("#fileInput", ruta)`.
6. **Vista previa:** `page.evaluate(…)` lee el total, las advertencias y las alertas dentro de la página.
7. **Envío:** recorre las ventanas comprobando cada una (N registros, «Sin errores», PROVEEDOR_SMS1, Texto normal).
   - Se detiene a pedir **ENVIAR**, o lo toma de `--confirmar ENVIAR`.
   - Cualquier otra respuesta cancela y vuelve atrás.
8. **Resultado:** espera «¡Envío completado!» y lee el número de proceso.
9. **Registro (`anotar`):** fecha, archivo, cantidad, cartera, campaña y resultado, **sin datos de clientes**.

## Cómo se corre

```
python sms_crm_sistema.py                                    # el CSV de Cartera_A de hoy, solo hasta la vista previa
python sms_crm_sistema.py --enviar                           # pide ENVIAR antes de mandar
python sms_crm_sistema.py --csv "<ruta>" --cartera 19 --campana "Noviembre 2026" --enviar
```

Cartera: 57 = Cartera_A (por defecto), 19 = Cartera_C Masiva, 50 = CARTERA_B.
Necesita Playwright (`pip install playwright`) y Google Chrome.
Con Claude Code, la skill `enviar-sms` hace todo esto con «enviar SMS <archivo>»; antes da un resumen (desde el 27-11-2026 ya no agrega un SMS de control).

## En resumen

- **Lenguaje:** Python.
- **Herramienta:** Playwright, una librería de Microsoft para controlar navegadores (también se usa para probar páginas web).
- **Técnica:** automatización de navegador (RPA web) con selectores HTML y comprobaciones en cada paso.
- **Seguridad:**
  - el login lo hace una persona;
  - no usa la API por detrás;
  - no envía si algo no cuadra;
  - pide confirmación;
  - el registro no lleva datos de clientes.

*Analista, 25-nov-2026. Primer envío real: 24-11 (#640, N SMS de Cartera_A).*
