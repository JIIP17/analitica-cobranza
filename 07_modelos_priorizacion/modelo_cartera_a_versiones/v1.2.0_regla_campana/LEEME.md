# Modelo Cartera_A v1.2.0 · regla de campaña (Analista, 26-oct-2026) · CANDIDATO, NO INSTALADO

**Estado:** candidato para la revisión de Revision. **No está instalado:** el modelo que corre sigue siendo el 1.1.0+ce879ba0a4de.
**No copiarlo a `app_modelo_cartera_a` sin el OK de Analista:** la siguiente corrida reconstruye la imagen con el código que encuentre ahí.
Revisión: `docs\Scripts\reviews\REV-Equipo-2026-10-26-modelo-v1.2.0-regla-campana.md`.

## Por qué
Analista (26-oct): «en caso no haya campaña nueva no debe sobrescribir nada pues no tienen sentido» · «y q tal esta vigente la campaña anterior ? en ese caso tampoco debe sobrescribirla pues» · «excato , esas prioridades deben quedar de octubre iguales , y empezar en noviembre , seria un error graver sobreescribir para octubre en ese caso tener cuidado OJO importante».
Hoy, sin campaña vigente el modelo no escribe (código 3). Pero si la campaña anterior sigue vigente en el mes nuevo, la elige y escribe encima.

## Qué cambia (4 archivos; detalle en `cambios.diff`)
- `cartera_a/extraer.py`: `campanas_candidatas()` aplica el mismo filtro con que se elige la campaña (cartera 57, no eliminada, inicio ≤ corte ≤ fin + 23:59:59), y `campana_de_la_noche()` lo usa, así que elige igual que antes.
- `cartera_a/main.py`: si se pidió escribir (`--escribir-obligacion` o `--escribir-mysql`), escribe solo si hay **una** campaña vigente y esa campaña empezó en el mes del corte. Si no, no calcula ni escribe nada: el estado queda `SIN_ESCRITURA_CAMPANA` con código 8 y el motivo en `result.json`.
- `cartera_a/config.py`: código de salida 8 (`SALIDA_CAMPANA_NO_NUEVA`).
- `cartera_a/__init__.py`: versión 1.2.0.

La corrida de la noche, que no escribe en la base, no cambia.

**Pruebas** (Equipo, 26-oct, en la VM de la laptop con una copia aparte del código; sin base: la lectura de la base, el cálculo y la escritura se reemplazan por dobles):

1. **Elección de campaña:** 0 diferencias con el código actual. Se comparó cada día del 1-abr al 31-dic de 2026, a las 16:00 y a las 23:59:59, con el `campanas.csv` real de `datos_Agente_Ejecutor` y con los 8 escenarios de abajo.
2. **La regla**, con `main()` completo:

| Caso (turno tarde, con escritura) | Resultado |
|---|---|
| S1 sábado 31-oct, solo la 793 (octubre) | pasa la regla (escribiría) |
| S2 lunes 2-nov, sin campaña vigente | código 3, no escribe (igual que hoy) |
| S3 lunes 2-nov, solo la 793 vigente (fin en noviembre) | **código 8, no escribe** |
| S4 lunes 2-nov, solo la 801 (noviembre) | pasa la regla (escribiría) |
| S5 lunes 2-nov, la 793 y la 801 vigentes | **código 8, no escribe** («hay 2 campañas vigentes») |
| S6 domingo 1-nov, tarde recuperada con la 793 vigente | **código 8, no escribe** |
| S7 lunes 2-nov, solo la 793, sin pedir escritura | sigue: la regla es solo para escribir |
| S8 lunes 2-nov, la 801 eliminada y la 793 vigente | **código 8, no escribe** |

   En los 8 casos hubo 0 llamadas a la escritura.
3. **Nada más cambia.** Corrida en seco de la tarde del 20-oct, sin escritura, con el código actual y con el nuevo:
   - salen los mismos 6 archivos;
   - la lista de prioridades (N filas) es igual, salvo la columna de versión (1.1.0+ce879ba0a4de → 1.2.0+09117b884762);
   - `result.json` es igual, salvo la duración.

**No probado:**
- En Docker real (la imagen se reconstruye al instalar).
- Con la base real.
- El 2-nov real.
- Cómo anota `correr_modelo_cartera_a.ps1` el estado y el código 8 en el historial (los toma de `result.json`).

**Cómo repetir las pruebas:**
1. Copiar `app_modelo_cartera_a\cartera_a` a una carpeta temporal y reemplazar ahí los 4 archivos.
2. Correr `python prueba_regla_campana.py <app actual> <copia con el cambio> <datos_Agente_Ejecutor> <carpeta temporal>`.

## Prueba v2 (26-oct, 16:49; pedida por AS en la §2)
`prueba_regla_campana.py` v2: ruta completa de `main()` con los dos códigos, escritores dobles y comprobaciones que fallan solas. **21 de 21 pasan** (`resultado_prueba_v2.txt`); el detalle está en la §1b de la revisión. La v1 queda como `prueba_regla_campana_v1.py`.

## Instalación (solo con el OK de Analista, después de la revisión de Revision)
1. Respaldar los 4 archivos actuales (`.bak_<fecha>_campana`).
2. Copiar los 4 archivos a `app_modelo_cartera_a\cartera_a\` y comprobar su SHA-256 contra la tabla.
3. Agente_Ejecutor corre una prueba sin escritura (`correr_modelo_cartera_a.ps1 -Modo prueba -Turno tarde`), que reconstruye la imagen. Debe salir OK y con la versión 1.2.0.
4. Momento: después de una corrida de la noche y antes de las 16:15 del día siguiente.

## SHA-256
| Archivo | SHA-256 |
|---|---|
| `cartera_a/__init__.py` | `5be268311b7b1ed05e45719fb433c251919afdd2f33ddf523bf4d46f953e6ba6` |
| `cartera_a/config.py` | `874e67e49fee33ff904b09f5513f11ee27b9c27dd49f455803af392b71ea0254` |
| `cartera_a/extraer.py` | `1cbeceefce6a89c6a02601665fc8720d31199b6a3580bb48dbd393647a90e602` |
| `cartera_a/main.py` | `50c52b158b05f5bb700a4bf434b1e6603685896bf27ac85c1fd1f1caae540c1d` |
| `cambios.diff` | `ff26f4f50e20e075a8b940828dd5f297afaeb15251c3bb769f9aef2f48c99860` |
| `prueba_regla_campana.py` | `49e20647af307bbc5199de51634a6ae93dedde2f6834ecd8c955d3d0ee79daed` |
| `prueba_regla_campana_v1.py` | `cc70920c4c51b533dba714bc6a7e1311fba48c9ad3edc86bc79bc46efe5a7e19` |
| `resultado_prueba_v2.txt` | `de0173489634cd0b39165765c8ce4abd5a7df76e608161244809953ad53c6e01` |
