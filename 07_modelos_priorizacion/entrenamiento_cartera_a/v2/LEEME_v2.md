# modelo_Equipo\v2 · XGBoost A2v2-XGB-20261022 (en producción desde el 22-oct-2026)

- `p.pkl`: panel de entrenamiento (N filas, campañas 754–788, 63 columnas). Pandas pickle. **Sin generador todavía** (observación B4 de la auditoría): se armó en la nube a partir de datos_Agente_Ejecutor. Pendiente: script que lo reconstruya.
- `entrenar_a2_v2.py`: entrena el modelo de producción (todas las campañas may–set). `busqueda.py`, `rolling.py`: búsqueda y evaluación móvil (OJO: rolling entrena sin respetar M−2; las cifras correctas están en `auditoria_externa\INFORME.md`).
- `modelo_cartera_a_A2v2-XGB-20261022.joblib`: copia del modelo instalado en `app_modelo_cartera_a\modelo\modelo_cartera_a.joblib`.
- `analisis014\`: prueba de las variables de contactabilidad de Agente_Ejecutor (p14.pkl = p.pkl + variables ANALISIS-014 + etiquetas). Resultado en `docs\Scripts\reviews\ANALISIS-014.md` §2.
- Entorno usado: Python 3, xgboost 2.1.3, scikit-learn 1.5.2, pandas 3.0.5. Los scripts esperan la carpeta `cartera_a\` de la app al lado (para `preparar_X` y `config`).
