-- =====================================================================
-- bd_historico · Tipificación IVR v2 · ANALISIS-022 · Equipo · 29-10-2026
-- Decisión de Analista (29-oct-2026, «si»), con la prueba ANALISIS-021 (datos_Agente_Ejecutor\analisis021\):
--   * Colgó (dígito −1): se comporta como persona (contacto directo en 30 días 13.1 %, cerca de la tecla 1 con 16.0 %;
--     el vacío y el 0 tienen 4.4 %). Pasa a N4 con un código NUEVO (4104); 4203 queda en el catálogo como histórico.
--   * Dígito 0: se comporta igual que el vacío. Pasa de 4201 «otra tecla» a 4202 (N5).
--   * Todo lo demás, igual que la v1.
-- Se aplica después de 01 y 02. Se puede volver a correr sin daño (no duplica nada).
-- NO reclasifica los eventos ya cargados: eso lo hace «python -m cargador retipificar» (retipificar_ivr.ps1).
-- Las cargas nuevas usan la v2 desde el día en que se corra este archivo (el cargador toma la versión vigente más alta).
-- =====================================================================
USE bd_historico;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 1. Catálogo: código nuevo para el colgó (un código no cambia de significado: se crea otro y el viejo queda inactivo)
INSERT IGNORE INTO cat_tipif_ht (codigo, nombre, grupo, nivel, senal_vida, persona, es_gestion, equivalente_crm_sistema, nota_equivalencia, activo) VALUES
  (4104, 'IVR: colgó tras contestar', 'PERSONA', 'N4', 1, 'SIN_CONFIRMAR', 1, '1157',
   'v2 (ANALISIS-022): nivel por comportamiento, cd 30 d 13.1 % (ANALISIS-021); antes 4203', 1);

UPDATE cat_tipif_ht
   SET activo = 0,
       nota_equivalencia = 'Histórico v1. Desde la v2 (ANALISIS-022) el colgó es 4104 (N4)'
 WHERE codigo = 4203;

UPDATE cat_tipif_ht
   SET nombre = 'IVR: conectó sin interacción (vacío o 0)',
       nota_equivalencia = 'v2 (ANALISIS-022): incluye el dígito 0; vacío y 0 se comportan igual (ANALISIS-021). Ver 4102'
 WHERE codigo = 4202;

UPDATE cat_tipif_ht
   SET nombre = 'IVR: marcó una tecla sin función (2–9)'
 WHERE codigo = 4201;

UPDATE cat_nivel SET descripcion = 'HT 4101–4104, 4622; CRM 1142, 1148, 1149 (el titular escribió o respondió; 4104 = colgó del IVR, v2)'
 WHERE nivel = 'N4';
UPDATE cat_nivel SET descripcion = 'HT 4201–4202 (4203 histórico v1), 4614; CRM 1131, 1151, 1157 (IVR contestado, J12)'
 WHERE nivel = 'N5';

-- 2. Reglas IVR versión 2: copia exacta de la v1 con dos cambios. Solo se inserta si todavía no existe la v2 del IVR.
INSERT INTO map_tipif_ht (version, canal, proveedor_id, formato_id, estado_crudo, causa_q850, digito, intento_cero,
                          prioridad, codigo_ht, vigente_desde, aprobado_por, comentario)
SELECT 2, r.canal, r.proveedor_id, r.formato_id, r.estado_crudo, r.causa_q850, r.digito, r.intento_cero, r.prioridad,
       CASE WHEN r.digito = '-1' THEN 4104 ELSE r.codigo_ht END,
       CURDATE(), 'Analista 2026-10-29',
       CASE WHEN r.digito = '-1' THEN 'v2: −1 = colgó tras contestar → 4104 (N4), ANALISIS-021/022'
            WHEN r.prioridad = 40 THEN 'v2: otra tecla (2–9); el 0 tiene regla propia (prioridad 25)'
            ELSE r.comentario END
  FROM map_tipif_ht r
 WHERE r.canal = 'IVR' AND r.version = 1
   AND NOT EXISTS (SELECT 1 FROM map_tipif_ht x WHERE x.canal = 'IVR' AND x.version = 2);

INSERT INTO map_tipif_ht (version, canal, proveedor_id, formato_id, estado_crudo, causa_q850, digito, intento_cero,
                          prioridad, codigo_ht, vigente_desde, aprobado_por, comentario)
SELECT 2, 'IVR', NULL, NULL, 'Llamada contestada', NULL, '0', NULL, 25, 4202, CURDATE(), 'Analista 2026-10-29',
       'v2: 0 = conectó sin interacción, igual que el vacío (ANALISIS-021/022)'
  FROM DUAL
 WHERE NOT EXISTS (SELECT 1 FROM map_tipif_ht x WHERE x.canal = 'IVR' AND x.version = 2 AND x.digito = '0');

-- 3. Comprobación (solo lectura): debe mostrar 1 fila v1 y 1 fila v2 con el mismo total de reglas + 1
SELECT version, COUNT(*) AS reglas, SUM(codigo_ht = 4104) AS con_4104, SUM(digito = '0') AS regla_cero, MIN(vigente_desde) AS desde
  FROM map_tipif_ht WHERE canal = 'IVR' GROUP BY version ORDER BY version;
