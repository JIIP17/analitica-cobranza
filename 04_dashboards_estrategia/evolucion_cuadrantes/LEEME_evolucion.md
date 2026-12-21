# Evolución de pagos por cuadrante (página local)

Equipo, 2-nov-2026, pedido de Analista (diseño renovado el mismo día: JIIP © 2026). Muestra DNI: **no compartir esta carpeta** (para el equipo está `KPI_Gestiones_diaria`).

## Cómo se abre
- Doble clic en **Abrir_Evolucion.vbs**, o en el acceso directo «Evolucion de pagos» (se crea con `Crear_Acceso_Directo_Evolucion.bat`). Abre `http://127.0.0.1:5004/`.
- Si algo falla y se quiere ver el detalle: **Lanzar_Evolucion.bat** (ventana negra a la vista).
- Se apaga sola al cerrar la pestaña del navegador.

## Qué hace
- Arriba se elige la **cartera** (Cartera_A, Cartera_C o CARTERA_B Castigo) y la **campaña** (el mes sale de la campaña; solo se escribe a mano si la BD no responde); **Actualizar** consulta los pagos en la BD en ese momento (solo SELECT).
- **Imprimir**: imprime lo que se ve (o se guarda como PDF desde la ventana de impresión); en papel sale siempre en claro.
- **Exportar**: guarda las cifras de lo que se ve en `salida\` (JSON sin DNI; en Desempeño, también la página) para pasárselas a Equipo.
- **Tema** (arriba a la derecha): se abre siempre en **Claro**; **Oscuro** solo si se elige, y dura mientras se navega en la página.
- **Evolución de pagos por cuadrante:** cada cliente que pagó, con la prioridad P1–P4 que tenía en cada estrategia diaria hasta su pago; tasa de pago por prioridad; cambios de prioridad; tabla con DNI y buscador.
  - Fotos: Cartera_A = `telefono_manejo.csv` de `OneDrive\BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA` (columna `prioridad`, filas de la 57) + `Alarmas.csv`; Cartera_C = `telefono_manejo_scoring_tel.csv` de `OneDrive\BD_HISTORICO_Cartera_C` (`Cuadrante_Cobranza`).
  - Cada foto se lee una sola vez y se guarda en `cache\<cartera>\<AAAA-MM>\` (la primera vez copia las que ya leyeron los tableros de OneDrive).
  - Si la BD no responde, usa el `Pagos.csv` más reciente del mes y lo avisa arriba.
- **Desempeño del Modelo** (Cartera_A, Cartera_C y CARTERA_B Castigo): informe técnico para evaluar el modelo cada día.
  1. Dictamen con criterios y umbrales (cumple / aceptable / no cumple) para la lista inicial del mes y la última lista evaluable: AUC, concentración del monto en P1, lift del decil 1, orden de los deciles (Spearman), estabilidad del AUC en el mes; en Cartera_A, ventaja sobre el puntaje simple; en Cartera_C y CARTERA_B, validación del motor y calibración. Umbrales: `UMBRAL` en `desempeno_modelo.py`.
  2. AUC (por mes y por lista). En Cartera_C y CARTERA_B, además, el histórico diario de validación de `reporte_motor_<CARTERA>.txt` desde junio (v1 → v2.1 → v2.2).
  3. Matriz de confusión P1–P4 contra pagó / no pagó y métricas de clasificación (precisión, sensibilidad, especificidad, F1, lift) con corte en P1 y en P1+P2.
  4. Curva de ganancia (P1, P1+P2, P1–P3). 5. Pago real por decil. 6. Pago por rango de capital (RangoCapital / tramo_capital de la base). 7. Importancia de variables. 8. Detalle por mes.
  - Fuentes: Cartera_A = fotos de la tarde del modelo (`app_modelo_cartera_a\salidas\oficial\fotos`) y prueba de Revision para julio–setiembre; Cartera_C y CARTERA_B = `telefono_manejo_scoring_tel.csv` de cada estrategia (p_pago, Cuadrante_Cobranza, RangoCapital) y `modelo_pago_<CARTERA>.json` para la importancia. Pagos: BD.
  - Cartera_C: sus fotos pesan ~1,2 GB; se leen la inicial, una por semana y la última, una sola vez (quedan en `cache\19\<AAAA-MM>\desempeno\`). La primera consulta del mes tarda ~1–2 min.
  - `importancia_variables.csv`: importancia del modelo de Cartera_A instalado (`A2v2-XGB-20261022`). Rehacerla si se reentrena.

## Ajustes
`config_evolucion.json` (se crea la primera vez): rutas, pagos en cuarentena (360622) y, por cartera y mes, la foto base y los eventos.
Para un mes nuevo no hace falta tocar nada; solo si se quiere otra foto base o anotar eventos.

## Requisitos
pandas, pymysql y flask (los mismos del informe de gestiones). El `.env` es el mismo del informe de gestiones.
