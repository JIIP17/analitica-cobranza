-- =====================================================================
-- bd_historico · ajustes de la fase 1 sobre el diseño v0.8 · ANALISIS-015 · Equipo · 26-10-2026
-- Se aplica después de 01_bd_historico_v08.sql. Se puede volver a correr sin daño.
-- =====================================================================
USE bd_historico;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 1. Decisión de Analista (26-oct-2026): «todo va ser unicamente con el modelo XBOOST». Sin grupo de control.
UPDATE cfg_cartera SET pct_control = 0.0 WHERE crm_sx = 1 AND cartera_id = 57;

-- 2. Copia de Crm_Sistema: estas columnas vienen de marcas o ids de Crm_Sistema que pueden llegar vacíos.
--    Se aceptan vacíos (vacío = sin dato en Crm_Sistema) en lugar de inventar un 0.
ALTER TABLE crm_obligacion_mes
  MODIFY tipo_inicio_gestion TINYINT NULL COMMENT '0 Ilocalizado, 1 Seguimiento, 2 Prob. pago, 3 Convenio; vacío = sin dato en Crm_Sistema (ANALISIS-015)';
ALTER TABLE crm_telefono
  MODIFY tipo_cto_busqueda INT NULL COMMENT 'Tipo de contacto (1 titular, 13…); vacío = sin dato (ANALISIS-015)',
  MODIFY origen_id INT NULL COMMENT 'Origen del número; vacío = sin dato (ANALISIS-015)',
  MODIFY proveedor_origen_id INT NULL COMMENT 'Proveedor que lo entregó; vacío = sin dato (ANALISIS-015)',
  MODIFY operador_origen_id INT NULL COMMENT 'Operador; vacío = sin dato (ANALISIS-015)',
  MODIFY timbra TINYINT NULL COMMENT 'Marca de Crm_Sistema; vacío = sin dato (ANALISIS-015)',
  MODIFY valido_call INT NULL COMMENT 'Marca de Crm_Sistema; vacío = sin dato (ANALISIS-015)',
  MODIFY nro_gest_calltel INT NULL COMMENT 'Gestiones telefónicas acumuladas; vacío = sin dato (ANALISIS-015)',
  MODIFY mejor_gestion_id INT NULL COMMENT 'Mejor gestión del número; vacío = sin dato (ANALISIS-015)',
  MODIFY fecha_registro DATETIME NULL COMMENT 'Alta en Crm_Sistema; vacío = sin dato (ANALISIS-015)';

-- 3. Cosechas de la 57 vistas en la cartera que no estaban en el linaje sembrado (origen por confirmar con Analista).
INSERT IGNORE INTO cfg_linaje (crm_sx, cartera_id, cosecha, cartera_origen_id, nombre_origen, vigente_desde, notas) VALUES
  (1, 57, 'CARTERA_E06', NULL, NULL, '2026-09-01', 'Vista desde la campaña 788 (set-2026); origen por confirmar (ANALISIS-015)'),
  (1, 57, 'COD_IB01',  NULL, NULL, '2026-10-04', 'Llegó el 4-oct-2026 a la 793; origen por confirmar (ANALISIS-015)');
