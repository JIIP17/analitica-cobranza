# Cargador-cartera_b

Automatiza las tareas del analista de control de producción para el banco CARTERA_B.
Fase 1: procesar **Asignación** y **Pagos** desde Excel, validar y preparar salida.

## Qué hace (Fase 1)
- Recibe `type` = Asignacion | Pagos.
- Leerá un Excel (con o sin contraseña).
- Validará encabezados y producirá un resultado estándar.

## Cómo se probará (luego)
Se ejecutará en local con Docker pasándole un `STEP_INPUT` por variable de entorno.
