# Aviso de fallos del modelo Cartera_A · CANDIDATO, NO INSTALADO · Equipo · 26-oct-2026 17:30

**Pedido de Analista (26-oct):** «SI ESTA BIEN AL SEGUNDO INTENTO Q AVISE, PERO Q REINTENTE».
**Estado:** candidato. Lo que corre en `app_modelo_cartera_a` no cambió.
**Cuándo se instala:** después de la v1.2.0 (regla de campaña) y de su prueba, por separado, con el OK de Analista.

## Qué hace
- **Noche** (`correr_nocturno.ps1`): sigue reintentando cada 30 minutos, hasta 6 intentos.
  - **Al 2.º fallo** de la misma noche: avisa y sigue reintentando.
  - **Al 6.º fallo:** avisa que ya no se reintenta y da el comando para correrla a mano.
  - **Si se recupera** después de avisar: avisa que salió bien.
- **Tarde oficial** (`correr_modelo_cartera_a.ps1`, 16:15; no reintenta y de ella salen las prioridades de Supervisor): avisa siempre que no escribe.
  - Código 8: regla del cambio de mes (v1.2.0).
  - Código 3: no hay campaña.
  - Cualquier otro error: Docker, .env, la base, etc.
  - El aviso recuerda que en la base siguen las prioridades de la última corrida buena.
- **Cómo avisa** (`aviso.ps1`; no lleva datos de clientes ni claves):
  - deja `ALERTA_MODELO_CARTERA_A.txt` en el Escritorio (se reemplaza con cada aviso);
  - agrega una línea a `salidas\avisos.log`;
  - intenta mostrar una notificación de Windows. Si no se puede, sigue sin error: un aviso nunca detiene una corrida.
- **Extra:** si `correr_modelo_cartera_a.ps1` termina sin dejar una fila en el historial (por ejemplo, por un error de sintaxis), la noche lo anota como `ERROR_SCRIPT`, de modo que cuenta para los reintentos y los avisos.
- **No toca:** `cartera_a\*.py` (no reconstruye la imagen), la base ni las tareas de Windows.

## Pruebas (Equipo, nube, PowerShell 7.4.6 con un docker falso; sin base)
- Sintaxis: 0 errores en los 3 archivos.
- **A) Noche con Docker caído, 7 intentos:** avisa en el 2.º y en el 6.º. El 7.º no corre («ya hubo 6») y no vuelve a avisar.
- **B) 2 fallos y después sale bien:** aviso en el 2.º y aviso de «se recuperó». El intento siguiente («ya corrida») no avisa.
- **C) Tarde oficial:**
  - OK: no avisa;
  - código 8, código 3 y Docker caído: avisan, cada uno con su motivo;
  - modo prueba con error: no avisa.
- **D) Sin `aviso.ps1`:** la noche y la tarde corren igual que hoy, sin avisos ni errores.
- **E) `correr_modelo_cartera_a.ps1` con un error de sintaxis:** la noche anota `ERROR_SCRIPT` con código 1 y avisa al 2.º intento.

**No probado:**
- Windows PowerShell 5.1 real.
- La notificación de Windows (solo se probó que, si falla, no rompe nada).
- El Escritorio con OneDrive.

**Límite:** si `correr_modelo_cartera_a.ps1` tuviera un error de sintaxis, la tarde no avisaría, porque la tarea lo llama directo. Por eso la instalación exige un chequeo de sintaxis.

## Instalación (con el OK de Analista, después de la v1.2.0)
1. Comprobar que los archivos actuales son los de siempre: `correr_modelo_cartera_a.ps1` `aef644064878fb51…` y `correr_nocturno.ps1` `30153456d6c15911…`. Si cambiaron, no instalar y avisar.
2. Respaldarlos como `.bak_20261027_aviso`.
3. Copiar los 3 archivos a `app_modelo_cartera_a\` y comprobar el SHA-256 contra la tabla.
4. En la laptop (Agente_Ejecutor):
   - chequeo de sintaxis con Windows PowerShell 5.1 (`[System.Management.Automation.Language.Parser]::ParseFile`), con 0 errores en los 3;
   - prueba del aviso, que no corre el modelo: `. .\aviso.ps1; Avisar-Analista "Prueba" "Prueba del aviso del modelo Cartera_A"`. Debe aparecer el archivo en el Escritorio y, si Windows lo permite, la notificación.

## SHA-256
| Archivo | SHA-256 |
|---|---|
| `aviso.ps1` (nuevo) | `5435b0d5ab634e8bef0eca05df016aa0ab2b9b6508194de9004de57fc141f8fe` |
| `correr_modelo_cartera_a.ps1` | `3ea595c53094c40db4458fc457c415394526a9d65ed118b38b294bde6e0bb1e2` |
| `correr_nocturno.ps1` | `aee694118849636b1b5c2127e8e30ae09130f5c503b96044bc9a27cc56849abe` |
| `cambios.diff` | `048ac241b72ee6d471160537935337f0f8e90f77fbe5ecee8681073918b94c54` |
