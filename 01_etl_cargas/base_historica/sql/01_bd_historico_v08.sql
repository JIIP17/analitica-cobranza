-- =====================================================================
-- bd_historico · Base de Herramientas Alternas (HT) · esquema y semillas v0.8
-- ANALISIS-015 / TAREA-057 · instalación fase 1 (IVR de Cartera_A) · Equipo · 26-10-2026
--
-- Se ejecuta SOLO en el MySQL local de Docker de la laptop de Analista (127.0.0.1:3307),
-- con instalar_base_ht.ps1. NUNCA en bd_crm ni en el RDS (J1, Analista 20-oct-2026).
--
-- Origen: reviews/ANALISIS-008_modelo/bd_historico_propuesta.sql (v0.8, SHA-256 f695bd8ae5b559aa…),
-- líneas 14–1139: esquema, vistas y semillas. Se dejan fuera las cargas de
-- ejemplo y la asignación del grupo de control: las hace el cargador.
-- Convenciones: InnoDB · utf8mb4_unicode_ci · DATETIME en hora de Lima ·
-- dinero en DECIMAL · documentos y números como texto.
-- =====================================================================
CREATE DATABASE IF NOT EXISTS bd_historico DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE bd_historico;
SET time_zone = '-05:00';  -- Lima (y Bogotá, la zona del RDS) están en -05:00 todo el año
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;  -- el servidor usa utf8mb4_0900_ai_ci (D1): sin esto, las vistas mezclan colaciones (D29)

-- ---------------------------------------------------------------------
-- Capa 0 · Configuración, catálogos y control de carga
-- ---------------------------------------------------------------------
-- Capa 0 · De qué Crm_Sistema viene cada id · grano: un esquema Crm_Sistema
CREATE TABLE cfg_origen_crm_sistema (
  crm_sx TINYINT UNSIGNED NOT NULL COMMENT '1 = bd_crm, 2 = bd_cartera_g',
  esquema VARCHAR(30) NOT NULL COMMENT 'Nombre del esquema en el servidor',
  descripcion VARCHAR(100) NULL COMMENT 'Para qué se usa',
  PRIMARY KEY (crm_sx),
  UNIQUE KEY uq_cfg_origen_crm_sistema_esquema (esquema)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='De qué Crm_Sistema viene cada id';
-- Capa 0 · Lo propio de cada cartera (hoy solo Cartera_A), como datos y no como código · grano: una cartera
CREATE TABLE cfg_cartera (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NOT NULL COMMENT 'Id de la cartera',
  nombre VARCHAR(255) NOT NULL COMMENT 'Nombre de la cartera',
  instancia VARCHAR(45) NULL COMMENT 'castigo, comprada o temprana',
  cartera_principal VARCHAR(255) NULL COMMENT 'Grupo (p. ej. CAPAC)',
  carteras_agrupadas VARCHAR(255) NULL COMMENT 'Carteras que agrupa',
  eje_segmentacion ENUM('CAPITAL','DEUDA_VENCIDA','COSECHA') NULL COMMENT 'Eje natural de segmentación (vacío = por verificar)',
  registra_pagos TINYINT(1) NOT NULL DEFAULT 1 COMMENT '0 si Crm_Sistema no registra sus pagos (44)',
  horizonte_dias SMALLINT UNSIGNED NULL COMMENT 'Horizonte de gestión (44: 14 días)',
  tc_usd DECIMAL(6,3) NOT NULL DEFAULT 3.500 COMMENT 'Tipo de cambio para llevar a soles',
  umbral_falso_invalido DECIMAL(5,4) NOT NULL DEFAULT 0.0200 COMMENT '% de falsos inválidos aceptado al depurar números (J9)',
  max_marcaciones_mes SMALLINT UNSIGNED NULL COMMENT 'Tope de marcaciones por deudor y mes (J11); vacío = sin tope',
  tope_p1 INT UNSIGNED NULL COMMENT 'Tope de cuentas en el cuadrante P1',
  pct_control DECIMAL(4,1) NOT NULL DEFAULT 20.0 COMMENT '% de deudores que queda como grupo de control de recaudo: al azar, fijo por deudor, gestionado como hoy (J15)',
  activa_ht TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1 si la cartera ya carga HT en la base',
  modelo_cliente_id INT UNSIGNED NULL COMMENT 'Modelo de cliente vigente',
  modelo_telefono_id INT UNSIGNED NULL COMMENT 'Modelo de teléfonos vigente',
  actualizado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT 'Última modificación',
  PRIMARY KEY (crm_sx, cartera_id),
  CONSTRAINT fk_cfg_cartera_cfg_origen_crm_sistema FOREIGN KEY (crm_sx) REFERENCES cfg_origen_crm_sistema (crm_sx)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Lo propio de cada cartera (hoy solo Cartera_A), como datos y no como código';
-- Capa 0 · De qué cartera anterior viene cada cosecha · grano: cartera × cosecha
CREATE TABLE cfg_linaje (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NOT NULL COMMENT 'Cartera actual (p. ej. 57)',
  cosecha VARCHAR(50) NOT NULL COMMENT 'Cosecha (p. ej. COD_DQ01)',
  cartera_origen_id INT NULL COMMENT 'Cartera de la que vino (41, 47…); vacío si nació en la actual',
  nombre_origen VARCHAR(100) NULL COMMENT 'Nombre de la cartera de origen',
  vigente_desde DATE NULL COMMENT 'Desde cuándo está en la cartera actual',
  notas VARCHAR(255) NULL COMMENT 'Comentario',
  PRIMARY KEY (crm_sx, cartera_id, cosecha),
  CONSTRAINT fk_cfg_linaje_cfg_cartera FOREIGN KEY (crm_sx, cartera_id) REFERENCES cfg_cartera (crm_sx, cartera_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='De qué cartera anterior viene cada cosecha';
-- Capa 0 · Canales HT y su grano · grano: un canal
CREATE TABLE cat_canal (
  canal VARCHAR(12) NOT NULL COMMENT 'PREDICTIVO, IVR, SMS, CDR, CORREO, WHATSAPP',
  descripcion VARCHAR(100) NOT NULL COMMENT 'Qué es',
  grano VARCHAR(150) NOT NULL COMMENT 'Qué representa una fila del reporte',
  activo TINYINT(1) NOT NULL DEFAULT 1 COMMENT '1 si se carga',
  PRIMARY KEY (canal)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Canales HT y su grano';
-- Capa 0 · Causas de fin de llamada (estándar Q.850) · grano: una causa
CREATE TABLE cat_q850 (
  causa SMALLINT UNSIGNED NOT NULL COMMENT 'Código Q.850 (1, 16, 17, 18, 19, 21, 22, 38…)',
  nombre_en VARCHAR(60) NOT NULL COMMENT 'Nombre como lo informa el proveedor',
  descripcion VARCHAR(100) NOT NULL COMMENT 'Qué significa',
  familia ENUM('NORMAL','LINEA_VIVA','NO_RESPONDE','RECHAZO','FALLA_RED','INVALIDO') NOT NULL COMMENT 'Grupo para las reglas',
  senal_vida TINYINT(1) NOT NULL COMMENT '1 si prueba que la línea existe (16, 17, 19)',
  PRIMARY KEY (causa)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Causas de fin de llamada (estándar Q.850)';
-- Capa 0 · Nivel unificado para comparar CRM y HT en una sola escala · grano: un nivel
CREATE TABLE cat_nivel (
  nivel CHAR(2) NOT NULL COMMENT 'N1 … N9',
  nombre VARCHAR(60) NOT NULL COMMENT 'Nombre del nivel',
  orden TINYINT UNSIGNED NOT NULL COMMENT '1 = mejor',
  contacto_persona TINYINT(1) NOT NULL COMMENT '1 en N1–N4',
  descripcion VARCHAR(200) NULL COMMENT 'Qué entra',
  PRIMARY KEY (nivel)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Nivel unificado para comparar CRM y HT en una sola escala';
-- Capa 0 · Tipificación HT nueva (códigos 4xxx) · grano: un código
CREATE TABLE cat_tipif_ht (
  codigo SMALLINT UNSIGNED NOT NULL COMMENT '4101 … 4999',
  nombre VARCHAR(60) NOT NULL COMMENT 'Nombre corto',
  grupo ENUM('PERSONA','CONTESTO','LINEA_VIVA','NO_CONECTO','MENSAJE','SIN_GESTION','REVISAR') NOT NULL COMMENT 'Familia del resultado',
  nivel CHAR(2) NOT NULL COMMENT 'Nivel unificado',
  senal_vida TINYINT(1) NOT NULL COMMENT '1 si prueba que la línea existe',
  persona ENUM('SI','NO','SIN_CONFIRMAR','NO_APLICA') NOT NULL COMMENT 'Si hubo una persona',
  es_gestion TINYINT(1) NOT NULL COMMENT '0 para 4901–4902 (cargado o marcado sin resultado)',
  equivalente_crm_sistema CHAR(4) NULL COMMENT 'Código del catálogo de Crm_Sistema más cercano',
  nota_equivalencia VARCHAR(150) NULL COMMENT 'Advertencia sobre la equivalencia (p. ej. 1157)',
  activo TINYINT(1) NOT NULL DEFAULT 1 COMMENT '1 si hoy llega un reporte que lo produce; 0 = reservado: definido, sin fuente todavía (6.7, H3)',
  PRIMARY KEY (codigo),
  CONSTRAINT fk_cat_tipif_ht_cat_nivel FOREIGN KEY (nivel) REFERENCES cat_nivel (nivel)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Tipificación HT nueva (códigos 4xxx)';
-- Capa 0 · Documento de tipificación 2019 de EMPRESA, como referencia (vale el catálogo de Crm_Sistema, J12) · grano: versión × código
CREATE TABLE cat_resultado_negocio (
  version VARCHAR(10) NOT NULL COMMENT 'Versión del documento (3.0.2)',
  codigo CHAR(4) NOT NULL COMMENT 'Código (1111 … 1157)',
  tipificacion VARCHAR(150) NOT NULL COMMENT 'Nombre completo',
  resumen VARCHAR(80) NOT NULL COMMENT 'Nombre corto',
  analisis_deudor VARCHAR(60) NULL COMMENT 'Tipo de deudor según el resultado',
  sintesis_interes VARCHAR(40) NULL COMMENT 'Interés de pago (Convenios|HP, Probabilidad de pago, Seguimiento…)',
  tipo_potencial VARCHAR(20) NULL COMMENT 'Potencial 1–4',
  contactabilidad VARCHAR(30) NULL COMMENT 'Contacto Directo, Indirecto, Por Determinar, Sin Contacto, Sin Gestión',
  tipo_contacto VARCHAR(30) NULL COMMENT 'Contacto Efectivo o No Efectivo',
  canal_gestion VARCHAR(30) NULL COMMENT 'Telefónico, Campo, Email, WhatsApp, SMS, IVR, Búsqueda',
  mejor_canal VARCHAR(30) NULL COMMENT 'Canal recomendado',
  tipo_intensidad VARCHAR(30) NULL COMMENT 'Intensidad esperada',
  min_call_ce DECIMAL(6,3) NULL COMMENT 'Valor ''Min Call CE'' del documento',
  tipo_ejecucion VARCHAR(10) NULL COMMENT 'Manual o Masivo',
  gestion_valida TINYINT(1) NULL COMMENT '1 si cuenta como gestión válida',
  nivel_uso VARCHAR(20) NULL COMMENT 'Alto, Casi nunca…',
  PRIMARY KEY (version, codigo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Documento de tipificación 2019 de EMPRESA, como referencia (vale el catálogo de Crm_Sistema, J12)';
-- Capa 0 · Proveedores de HT · grano: un proveedor
CREATE TABLE ht_proveedor (
  proveedor_id SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id interno',
  nombre VARCHAR(40) NOT NULL COMMENT 'PROVEEDOR_IVR2, PROVEEDOR_IVR1, PROVEEDOR_TEL, PROVEEDOR_SMS1, PROVEEDOR_SMS2, PROVEEDOR_CORREO, OPERADOR_CDR',
  tipo_acceso ENUM('ARCHIVO','API') NOT NULL DEFAULT 'ARCHIVO' COMMENT 'Cómo entrega los datos',
  activo TINYINT(1) NOT NULL DEFAULT 1 COMMENT '1 si entrega hoy',
  notas VARCHAR(255) NULL COMMENT 'Contrato, contacto del área (sin datos personales)',
  PRIMARY KEY (proveedor_id),
  UNIQUE KEY uq_ht_proveedor_nombre (nombre)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Proveedores de HT';
-- Capa 0 · Cada versión de formato de reporte que entrega un proveedor · grano: proveedor × canal × versión
CREATE TABLE ht_formato (
  formato_id SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id interno',
  proveedor_id SMALLINT UNSIGNED NOT NULL COMMENT 'Proveedor',
  canal VARCHAR(12) NOT NULL COMMENT 'Canal',
  codigo VARCHAR(30) NOT NULL COMMENT 'Nombre de la versión (p. ej. PRED_PIVR2_DMY)',
  tipo_archivo ENUM('CSV','XLSX','API') NOT NULL COMMENT 'Tipo de archivo',
  linea_cabecera TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Línea de la cabecera (0, 1 o 3)',
  separador CHAR(1) NULL COMMENT 'Separador del CSV',
  firma_cabecera CHAR(64) NOT NULL COMMENT 'SHA-256 de la cabecera normalizada',
  columnas JSON NOT NULL COMMENT 'Columnas esperadas en orden y su columna destino',
  formato_fecha VARCHAR(40) NOT NULL COMMENT 'Formato para STR_TO_DATE (p. ej. %d/%m/%Y %H:%i)',
  formato_duracion ENUM('SEGUNDOS','H:MM:SS') NULL COMMENT 'Cómo viene la duración',
  vigente_desde DATE NOT NULL COMMENT 'Primer archivo con este formato',
  vigente_hasta DATE NULL COMMENT 'Último archivo con este formato',
  notas VARCHAR(255) NULL COMMENT 'Diferencias con la versión anterior',
  PRIMARY KEY (formato_id),
  UNIQUE KEY uq_ht_formato_codigo (codigo),
  KEY ix_ht_formato_firma_cabecera (firma_cabecera),
  CONSTRAINT fk_ht_formato_ht_proveedor FOREIGN KEY (proveedor_id) REFERENCES ht_proveedor (proveedor_id),
  CONSTRAINT fk_ht_formato_cat_canal FOREIGN KEY (canal) REFERENCES cat_canal (canal)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cada versión de formato de reporte que entrega un proveedor';
-- Capa 0 · Cada archivo recibido: nada se carga dos veces · grano: un archivo
CREATE TABLE ht_archivo (
  archivo_id INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id interno',
  formato_id SMALLINT UNSIGNED NOT NULL COMMENT 'Formato detectado',
  nombre_archivo VARCHAR(255) NOT NULL COMMENT 'Nombre del archivo',
  ruta_origen VARCHAR(500) NULL COMMENT 'Carpeta de origen',
  sha256 CHAR(64) NOT NULL COMMENT 'Huella del contenido: si ya existe, el archivo se omite',
  bytes BIGINT UNSIGNED NOT NULL COMMENT 'Tamaño',
  id_lote_proveedor VARCHAR(40) NULL COMMENT 'Id de lista o campaña sacado del nombre (p. ej. 3358)',
  fecha_nombre DATE NULL COMMENT 'Fecha que dice el nombre',
  fecha_min DATETIME NULL COMMENT 'Primera fecha del contenido',
  fecha_max DATETIME NULL COMMENT 'Última fecha del contenido',
  filas_leidas INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Filas de datos leídas',
  filas_cargadas INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Filas que pasaron a crudo',
  filas_rechazadas INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Filas rechazadas (ver ht_archivo_rechazo)',
  estado ENUM('REGISTRADO','CARGADO','RECHAZADO','REPROCESADO') NOT NULL DEFAULT 'REGISTRADO' COMMENT 'Estado de la carga',
  alerta_fechas TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1 si el contenido no calza con la fecha del nombre',
  version_cargador VARCHAR(20) NOT NULL COMMENT 'Versión del programa que lo cargó',
  cargado_por VARCHAR(40) NOT NULL COMMENT 'Usuario que lo cargó',
  creado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Registro',
  cargado_en DATETIME NULL COMMENT 'Fin de la carga',
  observacion VARCHAR(500) NULL COMMENT 'Notas de la carga',
  PRIMARY KEY (archivo_id),
  UNIQUE KEY uq_ht_archivo_sha256 (sha256),
  KEY ix_ht_archivo_formato_id_fecha_nombre (formato_id, fecha_nombre),
  CONSTRAINT fk_ht_archivo_ht_formato FOREIGN KEY (formato_id) REFERENCES ht_formato (formato_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cada archivo recibido: nada se carga dos veces';
-- Capa 0 · Filas que no se pudieron cargar y por qué · grano: archivo × fila
CREATE TABLE ht_archivo_rechazo (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de datos (1 = primera después de la cabecera)',
  motivo ENUM('FECHA_ILEGIBLE','COLUMNAS','NUMERO_INVALIDO','DOCUMENTO_INVALIDO','DUPLICADO','OTRO') NOT NULL COMMENT 'Motivo',
  detalle VARCHAR(255) NULL COMMENT 'Detalle sin datos personales',
  PRIMARY KEY (archivo_id, nro_fila),
  CONSTRAINT fk_ht_archivo_rechazo_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Filas que no se pudieron cargar y por qué';
-- Capa 0 · Control: qué días llegó archivo de cada canal y cartera · grano: día × canal × cartera
CREATE TABLE ht_cobertura_dia (
  fecha DATE NOT NULL COMMENT 'Día',
  canal VARCHAR(12) NOT NULL COMMENT 'Canal',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NOT NULL COMMENT 'Cartera',
  archivos SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Archivos con eventos ese día',
  filas INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Eventos',
  marcaciones INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Σ intentos o envíos',
  deudores INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Deudores distintos',
  estado ENUM('OK','SIN_ARCHIVO','SOLO_CARGA') NOT NULL COMMENT 'SIN_ARCHIVO en día hábil sin datos; SOLO_CARGA si nada se marcó',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (fecha, canal, crm_sx, cartera_id),
  CONSTRAINT fk_ht_cobertura_dia_cat_canal FOREIGN KEY (canal) REFERENCES cat_canal (canal)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Control: qué días llegó archivo de cada canal y cartera';
-- Capa 0 · Control de la copia incremental desde Crm_Sistema · grano: esquema × tabla de origen
CREATE TABLE ht_copia_crm (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  tabla_origen VARCHAR(40) NOT NULL COMMENT 'gestion, pago, obligacion, telefono…',
  ultimo_id BIGINT NULL COMMENT 'Último id copiado',
  ultima_fecha DATETIME NULL COMMENT 'Hasta qué fecha se re-copió la ventana (fecha_gestion, fecha_pago)',
  filas_ultima INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Filas de la última corrida',
  estado ENUM('OK','ERROR','EN_CURSO') NOT NULL COMMENT 'Resultado',
  ejecutado_en DATETIME NOT NULL COMMENT 'Inicio de la corrida',
  duracion_seg INT UNSIGNED NULL COMMENT 'Duración',
  mensaje VARCHAR(255) NULL COMMENT 'Error o nota',
  PRIMARY KEY (crm_sx, tabla_origen),
  CONSTRAINT fk_ht_copia_crm_cfg_origen_crm_sistema FOREIGN KEY (crm_sx) REFERENCES cfg_origen_crm_sistema (crm_sx)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Control de la copia incremental desde Crm_Sistema';

-- ---------------------------------------------------------------------
-- Capa 1 · Cruda: los archivos tal cual, en texto
-- ---------------------------------------------------------------------
-- Capa 1 · Reporte del predictivo tal cual · grano: una fila del archivo
CREATE TABLE raw_predictivo (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de datos dentro del archivo',
  telefono VARCHAR(20) NULL COMMENT 'Número marcado',
  estado VARCHAR(40) NULL COMMENT 'Resultado del proveedor',
  anexo VARCHAR(20) NULL COMMENT 'Anexo del asesor',
  agente_codigo VARCHAR(20) NULL COMMENT 'Solo el código inicial de ''Agente''; el nombre no se guarda (J6)',
  fecha VARCHAR(30) NULL COMMENT 'Fecha y hora del último intento, tal cual',
  duracion VARCHAR(10) NULL COMMENT 'Segundos de conversación',
  timbrado VARCHAR(10) NULL COMMENT 'Segundos de timbrado',
  intento VARCHAR(5) NULL COMMENT 'Número de intentos (0 = cargado sin marcar)',
  bloqueo VARCHAR(20) NULL COMMENT 'Bloqueo',
  uniqueid VARCHAR(40) NULL COMMENT 'Id de la llamada en el proveedor',
  codigo_isup VARCHAR(5) NULL COMMENT 'Causa Q.850',
  definicion_isup VARCHAR(60) NULL COMMENT 'Nombre de la causa',
  documento VARCHAR(20) NULL COMMENT 'Documento del deudor, como texto',
  id_telefono VARCHAR(15) NULL COMMENT 'idTelefono de Crm_Sistema',
  campana_id VARCHAR(10) NULL COMMENT 'idCampana de Crm_Sistema',
  extras JSON NULL COMMENT 'Columnas nuevas que traiga el proveedor, sin romper la carga',
  hash_fila CHAR(64) NOT NULL COMMENT 'SHA-256 de la línea original completa (prueba de integridad)',
  PRIMARY KEY (archivo_id, nro_fila),
  CONSTRAINT fk_raw_predictivo_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Reporte del predictivo tal cual';
-- Capa 1 · Reporte del IVR tal cual · grano: una fila del archivo
CREATE TABLE raw_ivr (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de datos dentro del archivo',
  id_campana_ivr VARCHAR(15) NULL COMMENT 'Id de la campaña IVR del proveedor',
  nombre_campana VARCHAR(120) NULL COMMENT 'Nombre de la campaña IVR',
  numero_marcado VARCHAR(20) NULL COMMENT 'Número',
  digito_marcado VARCHAR(5) NULL COMMENT 'Dígito (vacío = no marcó; −1 = colgó)',
  codigo_cliente VARCHAR(20) NULL COMMENT 'idObligacion que exporta dashboard_masivo',
  nombre_cliente VARCHAR(30) NULL COMMENT 'En nuestras exportaciones trae el documento',
  campo_1 VARCHAR(100) NULL COMMENT 'Libre (hoy vacío)',
  campo_2 VARCHAR(100) NULL COMMENT 'Libre (hoy vacío)',
  segundos_hablados VARCHAR(10) NULL COMMENT 'Duración (H:MM:SS o segundos)',
  estado VARCHAR(40) NULL COMMENT 'Llamada contestada / Revisar numero',
  codigo_isdn VARCHAR(5) NULL COMMENT 'Causa Q.850',
  destino VARCHAR(60) NULL COMMENT 'Operador (Peru - Mobile - Movistar…)',
  fecha_inicio VARCHAR(12) NULL COMMENT 'Fecha',
  hora_inicio VARCHAR(10) NULL COMMENT 'Hora',
  codigo_identificador VARCHAR(40) NULL COMMENT 'Id de la marcación en el proveedor',
  extras JSON NULL COMMENT 'Columnas nuevas que traiga el proveedor, sin romper la carga',
  hash_fila CHAR(64) NOT NULL COMMENT 'SHA-256 de la línea original completa (prueba de integridad)',
  PRIMARY KEY (archivo_id, nro_fila),
  CONSTRAINT fk_raw_ivr_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Reporte del IVR tal cual';
-- Capa 1 · Reporte de SMS tal cual (sin el texto) · grano: una fila del archivo
CREATE TABLE raw_sms (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de datos dentro del archivo',
  id_campana_sms VARCHAR(20) NULL COMMENT 'Id de la campaña en el proveedor',
  celular VARCHAR(20) NULL COMMENT 'Número',
  dni VARCHAR(20) NULL COMMENT 'Documento, como texto',
  fecha_envio VARCHAR(12) NULL COMMENT 'Fecha de envío (dd/mm/aa)',
  estado VARCHAR(40) NULL COMMENT 'enviado (hoy siempre)',
  salida VARCHAR(30) NULL COMMENT 'Nro. LARGO',
  usuario VARCHAR(40) NULL COMMENT 'Cuenta del proveedor',
  mensaje_largo SMALLINT UNSIGNED NULL COMMENT 'Largo del texto',
  mensaje_hash CHAR(64) NULL COMMENT 'SHA-256 del texto (para agrupar plantillas sin guardar el texto)',
  entidad_detectada VARCHAR(30) NULL COMMENT 'CARTERA_E, Cartera_D, CARTERA_G, Cartera_F',
  extras JSON NULL COMMENT 'Columnas nuevas que traiga el proveedor, sin romper la carga',
  hash_fila CHAR(64) NOT NULL COMMENT 'SHA-256 de la línea original completa (prueba de integridad)',
  PRIMARY KEY (archivo_id, nro_fila),
  CONSTRAINT fk_raw_sms_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Reporte de SMS tal cual (sin el texto)';
-- Capa 1 · CDR del operador tal cual · grano: una fila del archivo
CREATE TABLE raw_cdr (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de datos dentro del archivo',
  destino VARCHAR(60) NULL COMMENT 'Operador y tipo de línea',
  prefijo VARCHAR(10) NULL COMMENT '3220 / 3223',
  tipo VARCHAR(20) NULL COMMENT 'Predictivo',
  resultado VARCHAR(20) NULL COMMENT 'Contestado',
  numero VARCHAR(20) NULL COMMENT 'Número',
  segundos VARCHAR(12) NULL COMMENT 'Segundos facturados',
  minutos VARCHAR(25) NULL COMMENT 'Minutos',
  tarifa VARCHAR(25) NULL COMMENT 'Tarifa por minuto',
  total VARCHAR(25) NULL COMMENT 'Costo',
  fecha VARCHAR(20) NULL COMMENT 'Fecha (16 de los 20 archivos la traen)',
  hora_inicio VARCHAR(25) NULL COMMENT 'Inicio',
  hora_fin VARCHAR(25) NULL COMMENT 'Fin',
  extras JSON NULL COMMENT 'Columnas nuevas que traiga el proveedor, sin romper la carga',
  hash_fila CHAR(64) NOT NULL COMMENT 'SHA-256 de la línea original completa (prueba de integridad)',
  PRIMARY KEY (archivo_id, nro_fila),
  CONSTRAINT fk_raw_cdr_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='CDR del operador tal cual';
-- Capa 1 · Reporte de correo (cuando exista) · grano: una fila del archivo
CREATE TABLE raw_correo (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de datos dentro del archivo',
  campos JSON NOT NULL COMMENT 'Todas las columnas del reporte',
  extras JSON NULL COMMENT 'Columnas nuevas que traiga el proveedor, sin romper la carga',
  hash_fila CHAR(64) NOT NULL COMMENT 'SHA-256 de la línea original completa (prueba de integridad)',
  PRIMARY KEY (archivo_id, nro_fila),
  CONSTRAINT fk_raw_correo_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Reporte de correo (cuando exista)';

-- ---------------------------------------------------------------------
-- Capa 2 · Canónica: eventos atribuidos y tipificados, y copia del CRM
-- ---------------------------------------------------------------------
-- Capa 2 · Reglas versionadas que convierten el resultado crudo en un código 4xxx · grano: una regla
CREATE TABLE map_tipif_ht (
  regla_id INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id de la regla',
  version SMALLINT UNSIGNED NOT NULL COMMENT 'Versión del juego de reglas',
  canal VARCHAR(12) NOT NULL COMMENT 'Canal',
  proveedor_id SMALLINT UNSIGNED NULL COMMENT 'Solo este proveedor (vacío = todos)',
  formato_id SMALLINT UNSIGNED NULL COMMENT 'Solo este formato (vacío = todos)',
  estado_crudo VARCHAR(40) NULL COMMENT 'Estado del proveedor (vacío = cualquiera)',
  causa_q850 SMALLINT UNSIGNED NULL COMMENT 'Causa (vacío = cualquiera)',
  digito VARCHAR(2) NULL COMMENT 'Dígito del IVR (vacío = cualquiera)',
  intento_cero TINYINT(1) NULL COMMENT '1 = solo filas con Intento 0; 0 = solo marcadas (vacío = cualquiera)',
  prioridad SMALLINT UNSIGNED NOT NULL COMMENT 'Se aplica la primera que calza (menor número primero)',
  codigo_ht SMALLINT UNSIGNED NOT NULL COMMENT 'Código resultante',
  vigente_desde DATE NOT NULL COMMENT 'Desde',
  vigente_hasta DATE NULL COMMENT 'Hasta (vacío = vigente)',
  aprobado_por VARCHAR(40) NULL COMMENT 'Quién la aprobó',
  comentario VARCHAR(255) NULL COMMENT 'Por qué',
  PRIMARY KEY (regla_id),
  KEY ix_map_tipif_ht_canal_version_prioridad (canal, version, prioridad),
  CONSTRAINT fk_map_tipif_ht_cat_canal FOREIGN KEY (canal) REFERENCES cat_canal (canal),
  CONSTRAINT fk_map_tipif_ht_ht_proveedor FOREIGN KEY (proveedor_id) REFERENCES ht_proveedor (proveedor_id),
  CONSTRAINT fk_map_tipif_ht_ht_formato FOREIGN KEY (formato_id) REFERENCES ht_formato (formato_id),
  CONSTRAINT fk_map_tipif_ht_cat_tipif_ht FOREIGN KEY (codigo_ht) REFERENCES cat_tipif_ht (codigo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Reglas versionadas que convierten el resultado crudo en un código 4xxx';
-- Capa 2 · Cada envío a un proveedor: lista del predictivo, campaña IVR, campaña SMS · grano: un lote
CREATE TABLE ht_lote (
  lote_id INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id interno',
  canal VARCHAR(12) NOT NULL COMMENT 'Canal',
  proveedor_id SMALLINT UNSIGNED NOT NULL COMMENT 'Proveedor',
  id_lote_proveedor VARCHAR(40) NOT NULL COMMENT 'Lista 3358, ID-Campana 40062, id SMS 1074894',
  nombre VARCHAR(150) NULL COMMENT 'Nombre de la lista o campaña',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NULL COMMENT 'Cartera',
  campana_id INT NULL COMMENT 'Campaña de Crm_Sistema',
  cosecha VARCHAR(50) NULL COMMENT 'Cosecha si la lista es de una sola',
  estrategia VARCHAR(80) NULL COMMENT 'Cuadrante o estrategia con la que se armó',
  origen ENUM('REPORTE','EXPORTACION') NOT NULL COMMENT 'REPORTE = reconstruido del reporte; EXPORTACION = registrado al exportar',
  fecha_envio DATETIME NULL COMMENT 'Cuándo se envió',
  filas_enviadas INT UNSIGNED NULL COMMENT 'Filas del archivo enviado',
  archivo_exportacion VARCHAR(255) NULL COMMENT 'Nombre del archivo exportado',
  creado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Registro',
  PRIMARY KEY (lote_id),
  UNIQUE KEY uq_ht_lote_proveedor_id_canal_id_lote_proveedor (proveedor_id, canal, id_lote_proveedor),
  KEY ix_ht_lote_crm_sx_campana_id (crm_sx, campana_id),
  CONSTRAINT fk_ht_lote_cat_canal FOREIGN KEY (canal) REFERENCES cat_canal (canal),
  CONSTRAINT fk_ht_lote_ht_proveedor FOREIGN KEY (proveedor_id) REFERENCES ht_proveedor (proveedor_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cada envío a un proveedor: lista del predictivo, campaña IVR, campaña SMS';
-- Capa 2 · Lo que EMPRESA envió en cada lote (el universo de cada lista) · grano: lote × línea
CREATE TABLE ht_lote_detalle (
  lote_id INT UNSIGNED NOT NULL COMMENT 'Lote',
  linea INT UNSIGNED NOT NULL COMMENT 'Línea del archivo exportado',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  deudor_id INT NULL COMMENT 'Deudor',
  documento VARCHAR(14) NOT NULL COMMENT 'Documento, como texto',
  obligacion_id INT NULL COMMENT 'Obligación',
  telefono_id INT NULL COMMENT 'Teléfono de Crm_Sistema',
  numero VARCHAR(11) NOT NULL COMMENT 'Número enviado (normalizado)',
  prioridad SMALLINT NULL COMMENT 'Orden de marcación',
  rank_telefono TINYINT UNSIGNED NULL COMMENT 'Rank del número en el deudor',
  cuadrante CHAR(2) NULL COMMENT 'P1–P4 al exportar',
  p_pago DECIMAL(7,6) NULL COMMENT 'Probabilidad al exportar',
  modelo_id INT UNSIGNED NULL COMMENT 'Modelo usado',
  PRIMARY KEY (lote_id, linea),
  KEY ix_ht_lote_detalle_numero (numero),
  KEY ix_ht_lote_detalle_crm_sx_deudor_id (crm_sx, deudor_id),
  CONSTRAINT fk_ht_lote_detalle_ht_lote FOREIGN KEY (lote_id) REFERENCES ht_lote (lote_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Lo que EMPRESA envió en cada lote (el universo de cada lista)';
-- Capa 2 · Cada intento o envío HT, atribuido y tipificado: el corazón de la base · grano: intento o envío (predictivo: teléfono × lista con sus intentos)
CREATE TABLE ht_evento (
  evento_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id interno',
  canal VARCHAR(12) NOT NULL COMMENT 'PREDICTIVO, IVR, SMS…',
  proveedor_id SMALLINT UNSIGNED NOT NULL COMMENT 'Proveedor',
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo de origen',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila de origen (con archivo_id, enlaza 1 a 1 con la cruda)',
  lote_id INT UNSIGNED NULL COMMENT 'Lista o campaña del proveedor',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NULL COMMENT 'Cartera',
  campana_id INT NULL COMMENT 'Campaña de Crm_Sistema',
  deudor_id INT NULL COMMENT 'Deudor',
  obligacion_id INT NULL COMMENT 'Obligación',
  telefono_id INT NULL COMMENT 'Teléfono de Crm_Sistema',
  documento VARCHAR(14) NULL COMMENT 'Documento, como texto (8 dígitos si tenía 7 o menos)',
  numero VARCHAR(11) NOT NULL COMMENT 'Número normalizado: solo dígitos, sin 51; los celulares quedan en 9 dígitos',
  operador VARCHAR(12) NULL COMMENT 'MOVISTAR, CLARO, ENTEL, BITEL',
  fecha_hora DATETIME NOT NULL COMMENT 'Fecha y hora (predictivo: último intento; SMS: 00:00)',
  fecha DATE GENERATED ALWAYS AS (CAST(fecha_hora AS DATE)) STORED NOT NULL COMMENT 'Día (columna calculada, con índice)',
  n_intentos TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Intentos (predictivo); 1 en IVR y SMS; 0 = cargado sin marcar',
  estado_crudo VARCHAR(40) NOT NULL DEFAULT '' COMMENT 'Estado tal cual lo informa el proveedor ('''' si no informa)',
  causa_q850 SMALLINT UNSIGNED NULL COMMENT 'Causa de red',
  duracion_seg SMALLINT UNSIGNED NULL COMMENT 'Segundos de conversación',
  timbrado_seg SMALLINT UNSIGNED NULL COMMENT 'Segundos de timbrado',
  digito VARCHAR(2) NULL COMMENT 'IVR: ''N'' no marcó, ''-1'' colgó, ''0''–''9''; vacío en otros canales',
  anexo VARCHAR(20) NULL COMMENT 'Anexo del asesor (predictivo)',
  id_proveedor VARCHAR(40) NULL COMMENT 'Uniqueid o Codigo-identificador',
  codigo_ht SMALLINT UNSIGNED NOT NULL COMMENT 'Tipificación 4xxx',
  regla_id INT UNSIGNED NOT NULL COMMENT 'Regla que dio el código',
  metodo_atribucion ENUM('ID_DIRECTO','ID_OBLIGACION','LOTE','DOC_NUMERO','SIN_ATRIBUIR') NOT NULL COMMENT 'Cómo se atribuyó',
  gestion_id INT NULL COMMENT 'Gestión del asesor (predictivo contestado, −10/+60 min)',
  anomalia VARCHAR(40) NULL COMMENT 'Marca de calidad: ABANDONADA_INTENTO_0; CODIGO_CLIENTE_TEXTO (IVR con texto en vez del código, p. ej. «Test de audio»)',
  creado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Registro',
  actualizado_en DATETIME NULL ON UPDATE CURRENT_TIMESTAMP COMMENT 'Última reclasificación',
  PRIMARY KEY (evento_id),
  UNIQUE KEY uq_ht_evento_archivo_id_nro_fila (archivo_id, nro_fila),
  KEY ix_ht_evento_crm_sx_campana_id_fecha (crm_sx, campana_id, fecha),
  KEY ix_ht_evento_crm_sx_deudor_id_fecha (crm_sx, deudor_id, fecha),
  KEY ix_ht_evento_numero_fecha (numero, fecha),
  KEY ix_ht_evento_crm_sx_telefono_id (crm_sx, telefono_id),
  KEY ix_ht_evento_codigo_ht_fecha (codigo_ht, fecha),
  KEY ix_ht_evento_lote_id (lote_id),
  CONSTRAINT fk_ht_evento_cat_canal FOREIGN KEY (canal) REFERENCES cat_canal (canal),
  CONSTRAINT fk_ht_evento_ht_proveedor FOREIGN KEY (proveedor_id) REFERENCES ht_proveedor (proveedor_id),
  CONSTRAINT fk_ht_evento_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id),
  CONSTRAINT fk_ht_evento_ht_lote FOREIGN KEY (lote_id) REFERENCES ht_lote (lote_id),
  CONSTRAINT fk_ht_evento_cat_q850 FOREIGN KEY (causa_q850) REFERENCES cat_q850 (causa),
  CONSTRAINT fk_ht_evento_cat_tipif_ht FOREIGN KEY (codigo_ht) REFERENCES cat_tipif_ht (codigo),
  CONSTRAINT fk_ht_evento_map_tipif_ht FOREIGN KEY (regla_id) REFERENCES map_tipif_ht (regla_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cada intento o envío HT, atribuido y tipificado: el corazón de la base';
-- Capa 2 · Llamadas conectadas facturadas por el operador · grano: una llamada del CDR
CREATE TABLE ht_cdr_llamada (
  archivo_id INT UNSIGNED NOT NULL COMMENT 'Archivo',
  nro_fila INT UNSIGNED NOT NULL COMMENT 'Fila (1 a 1 con raw_cdr)',
  numero VARCHAR(11) NOT NULL COMMENT 'Número normalizado',
  operador VARCHAR(12) NULL COMMENT 'Operador',
  prefijo VARCHAR(10) NULL COMMENT '3220 / 3223',
  fecha_hora_inicio DATETIME NOT NULL COMMENT 'Inicio',
  fecha_hora_fin DATETIME NULL COMMENT 'Fin',
  fecha DATE GENERATED ALWAYS AS (CAST(fecha_hora_inicio AS DATE)) STORED NOT NULL COMMENT 'Día (calculada)',
  segundos INT UNSIGNED NOT NULL COMMENT 'Segundos facturados',
  tarifa_minuto DECIMAL(8,4) NULL COMMENT 'Tarifa por minuto',
  costo DECIMAL(12,6) NULL COMMENT 'Costo de la llamada',
  evento_id BIGINT UNSIGNED NULL COMMENT 'Evento del predictivo que coincide en número y hora',
  PRIMARY KEY (archivo_id, nro_fila),
  KEY ix_ht_cdr_llamada_numero_fecha_hora_inicio (numero, fecha_hora_inicio),
  KEY ix_ht_cdr_llamada_fecha (fecha),
  CONSTRAINT fk_ht_cdr_llamada_ht_archivo FOREIGN KEY (archivo_id) REFERENCES ht_archivo (archivo_id),
  CONSTRAINT fk_ht_cdr_llamada_ht_evento FOREIGN KEY (evento_id) REFERENCES ht_evento (evento_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Llamadas conectadas facturadas por el operador';
-- Capa 2 · Copia de las campañas de Crm_Sistema · grano: una campaña
CREATE TABLE crm_campana (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  campana_id INT NOT NULL COMMENT 'Id de la campaña',
  cartera_id INT NULL COMMENT 'Cartera',
  nombre VARCHAR(255) NOT NULL COMMENT 'Nombre',
  fecha_inicio DATE NULL COMMENT 'Inicio',
  fecha_fin DATE NULL COMMENT 'Fin',
  activo TINYINT(1) NULL COMMENT 'Activa',
  eliminado TINYINT(1) NULL COMMENT 'Eliminada',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, campana_id),
  KEY ix_crm_campana_crm_sx_cartera_id (crm_sx, cartera_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia de las campañas de Crm_Sistema';
-- Capa 2 · Copia mínima de deudores: id y documento (sin nombres) · grano: un deudor
CREATE TABLE crm_deudor (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  deudor_id INT NOT NULL COMMENT 'Id del deudor',
  documento VARCHAR(14) NOT NULL COMMENT 'Documento, como texto',
  tipo_doc VARCHAR(10) NULL COMMENT 'DNI, RUC…',
  activo TINYINT(1) NULL COMMENT 'Activo',
  fallecido TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Fallecido (sigue siendo gestionable)',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, deudor_id),
  UNIQUE KEY uq_crm_deudor_crm_sx_documento (crm_sx, documento)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia mínima de deudores: id y documento (sin nombres)';
-- Capa 2 · Copia de los teléfonos y sus atributos de origen · grano: un teléfono de Crm_Sistema
CREATE TABLE crm_telefono (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  telefono_id INT NOT NULL COMMENT 'Id del teléfono',
  deudor_id INT NULL COMMENT 'Deudor',
  numero VARCHAR(11) NOT NULL COMMENT 'Número tal cual en Crm_Sistema',
  numero_norm VARCHAR(11) NULL COMMENT 'Número normalizado como en los reportes (solo dígitos, sin 51); vacío si el número trae letras (16 en la 793, D35)',
  tipo_cto_busqueda INT NOT NULL COMMENT 'Tipo de contacto (1 titular, 13…)',
  origen_id INT NOT NULL COMMENT 'Origen del número',
  proveedor_origen_id INT NOT NULL COMMENT 'Proveedor que lo entregó (PROVEEDOR_TEL…)',
  operador_origen_id INT NOT NULL COMMENT 'Operador',
  plan_regulador VARCHAR(40) NULL COMMENT 'POSTPAGO, CONTROL, PREPAGO',
  observacion_cat VARCHAR(30) NULL COMMENT 'Categoría de ''observacion'' (el texto libre no se copia)',
  timbra TINYINT NOT NULL COMMENT 'Marca de Crm_Sistema',
  valido_call INT NOT NULL COMMENT 'Marca de Crm_Sistema',
  nro_gest_calltel INT NOT NULL COMMENT 'Gestiones telefónicas acumuladas',
  mejor_gestion_id INT NOT NULL COMMENT 'Mejor gestión del número',
  activo TINYINT(1) NULL COMMENT 'Activo',
  eliminado TINYINT(1) NULL COMMENT 'Eliminado',
  fecha_registro DATETIME NOT NULL COMMENT 'Alta en Crm_Sistema',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, telefono_id),
  UNIQUE KEY uq_crm_telefono_crm_sx_deudor_id_numero (crm_sx, deudor_id, numero),
  KEY ix_crm_telefono_numero_norm (numero_norm),
  KEY ix_crm_telefono_crm_sx_deudor_id (crm_sx, deudor_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia de los teléfonos y sus atributos de origen';
-- Capa 2 · Copia de las obligaciones: en Crm_Sistema hay una fila por obligación y campaña · grano: obligación × campaña (un idObligacion)
CREATE TABLE crm_obligacion_mes (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  obligacion_id INT NOT NULL COMMENT 'Id (cambia en cada campaña)',
  campana_id INT NOT NULL COMMENT 'Campaña',
  deudor_id INT NOT NULL COMMENT 'Deudor',
  nro_operacion VARCHAR(50) NULL COMMENT 'Número de operación (estable entre campañas)',
  producto VARCHAR(255) NULL COMMENT 'Producto (sin espacios sobrantes)',
  moneda CHAR(1) NULL COMMENT 'S o D',
  capital DECIMAL(14,2) NULL COMMENT 'Capital (en Crm_Sistema es FLOAT)',
  deuda_total DECIMAL(14,2) NULL COMMENT 'Deuda total',
  deuda_vencida DECIMAL(14,2) NULL COMMENT 'Deuda vencida',
  monto_campania DECIMAL(14,2) NULL COMMENT 'Monto de la oferta',
  desc_campania VARCHAR(100) NULL COMMENT 'Oferta tal cual; en la 793: «85%» o «S/ 50.00» (D34)',
  id_segmento INT NOT NULL DEFAULT 0 COMMENT 'Segmento',
  cosecha VARCHAR(50) NULL COMMENT 'Cosecha',
  fecha_vencimiento DATE NULL COMMENT 'Convertida a fecha (en Crm_Sistema es texto aaaa-mm-dd en la 793)',
  tipo_inicio_gestion TINYINT NOT NULL COMMENT '0 Ilocalizado, 1 Seguimiento, 2 Prob. pago, 3 Convenio',
  activo TINYINT(1) NULL COMMENT 'Activa',
  eliminado TINYINT(1) NULL COMMENT 'Eliminada',
  retirado TINYINT(1) NULL COMMENT 'Retirada',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, obligacion_id),
  UNIQUE KEY uq_crm_obligacion_mes_crm_sx_campana_id_nro_operacion (crm_sx, campana_id, nro_operacion),
  KEY ix_crm_obligacion_mes_crm_sx_campana_id (crm_sx, campana_id),
  KEY ix_crm_obligacion_mes_crm_sx_deudor_id (crm_sx, deudor_id),
  KEY ix_crm_obligacion_mes_nro_operacion (nro_operacion)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia de las obligaciones: en Crm_Sistema hay una fila por obligación y campaña';
-- Capa 2 · Datos de compra y castigo de cada operación · grano: cartera × operación
CREATE TABLE crm_obligacion_origen (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NOT NULL COMMENT 'Cartera',
  nro_operacion VARCHAR(50) NOT NULL COMMENT 'Operación',
  cosecha_fina VARCHAR(100) NULL COMMENT 'Cosecha detallada (COD_DDQP001…)',
  entidad VARCHAR(100) NULL COMMENT 'Entidad de origen',
  portafolio VARCHAR(255) NULL COMMENT 'Portafolio',
  fecha_castigo DATE NULL COMMENT 'Fecha de castigo',
  fecha_compra DATE NULL COMMENT 'Fecha de compra',
  capital_inicial DECIMAL(14,2) NULL COMMENT 'Capital inicial',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, cartera_id, nro_operacion)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Datos de compra y castigo de cada operación';
-- Capa 2 · Copia de las gestiones del CRM, con índice por teléfono · grano: una gestión
CREATE TABLE crm_gestion (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  gestion_id INT NOT NULL COMMENT 'Id',
  campana_id INT NULL COMMENT 'Campaña',
  cartera_id INT NULL COMMENT 'Cartera',
  deudor_id INT NULL COMMENT 'Deudor',
  telefono_id INT NULL COMMENT 'Teléfono',
  tipogestion_id INT NULL COMMENT 'Tipo de gestión (1 saliente, 10 predictivo…)',
  resultado_id INT NULL COMMENT 'Resultado',
  gestor_id INT NULL COMMENT 'Asesor (id, sin nombre)',
  estrategia_id INT NULL COMMENT 'Estrategia manual',
  fecha_hora DATETIME NULL COMMENT 'fecha_gestion + hora_inicio',
  fecha DATE GENERATED ALWAYS AS (CAST(fecha_hora AS DATE)) STORED NULL COMMENT 'Día (calculada)',
  eliminado TINYINT(1) NULL COMMENT 'Eliminada',
  fecha_registro DATETIME NOT NULL COMMENT 'Alta (para la copia incremental)',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, gestion_id),
  KEY ix_crm_gestion_crm_sx_campana_id_fecha (crm_sx, campana_id, fecha),
  KEY ix_crm_gestion_crm_sx_deudor_id_fecha_hora (crm_sx, deudor_id, fecha_hora),
  KEY ix_crm_gestion_crm_sx_telefono_id_fecha_hora (crm_sx, telefono_id, fecha_hora)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia de las gestiones del CRM, con índice por teléfono';
-- Capa 2 · Copia de los pagos · grano: un pago
CREATE TABLE crm_pago (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  pago_id INT NOT NULL COMMENT 'Id',
  campana_id INT NULL COMMENT 'Campaña',
  deudor_id INT NULL COMMENT 'Deudor',
  obligacion_id INT NULL COMMENT 'Obligación',
  fecha_pago DATE NULL COMMENT 'Fecha',
  moneda CHAR(1) NULL COMMENT 'S o D',
  monto DECIMAL(14,2) NULL COMMENT 'Monto (en Crm_Sistema es FLOAT)',
  tipo_cambio DECIMAL(8,4) NOT NULL COMMENT 'Tipo de cambio',
  monto_soles DECIMAL(14,2) NULL COMMENT 'Monto en soles',
  eliminado TINYINT(1) NULL COMMENT 'Eliminado',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, pago_id),
  KEY ix_crm_pago_crm_sx_campana_id_fecha_pago (crm_sx, campana_id, fecha_pago),
  KEY ix_crm_pago_crm_sx_deudor_id (crm_sx, deudor_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia de los pagos';
-- Capa 2 · Copia del catálogo de resultados, con el nivel unificado · grano: un resultado (hay una fila por código y tipo de gestión)
CREATE TABLE crm_resultado (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  resultado_id INT NOT NULL COMMENT 'Id',
  codigo CHAR(4) NOT NULL COMMENT 'Código (se repite por tipo de gestión)',
  descripcion VARCHAR(255) NULL COMMENT 'Nombre',
  instancia TINYINT NULL COMMENT '1 cobranza (11xx), 3 ventas (30xx)',
  tipogestion_id INT NULL COMMENT 'Tipo de gestión',
  contactabilidad VARCHAR(30) NULL COMMENT 'Contacto Directo, Indirecto, Por Determinar, Sin Contacto, Sin Gestión',
  tipo_contacto CHAR(3) NULL COMMENT 'CE, CNE, SG',
  cd TINYINT NULL COMMENT '1 si cuenta como contacto directo',
  analisis_id INT NULL COMMENT 'Análisis del resultado',
  analisis VARCHAR(40) NULL COMMENT 'Pagos, Promesas, Intensión de pago, Sin intensión de pago, Renuente e insolvente, Incidencia, Sin contacto o Sin Gestión',
  potencial_id INT NULL COMMENT 'Potencial (0–2; Crm_Sistema no tiene un catálogo con su nombre, D33)',
  valido TINYINT NULL COMMENT 'Gestión válida',
  pp TINYINT NULL COMMENT 'Promesa de pago',
  ranking INT NULL COMMENT 'Orden de Crm_Sistema',
  activo TINYINT(1) NULL COMMENT 'Activo',
  eliminado TINYINT(1) NULL COMMENT 'Eliminado',
  nivel CHAR(2) NULL COMMENT 'Nivel unificado (regla de 6.5; vacío fuera de cobranza)',
  version_negocio VARCHAR(10) NULL COMMENT 'Versión del documento de tipificación con la que se comparó',
  coincide_negocio TINYINT(1) NULL COMMENT '1 si el significado coincide con el documento',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, resultado_id),
  KEY ix_crm_resultado_codigo (codigo),
  CONSTRAINT fk_crm_resultado_cat_nivel FOREIGN KEY (nivel) REFERENCES cat_nivel (nivel)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia del catálogo de resultados, con el nivel unificado';
-- Capa 2 · Copia del catálogo de tipos de gestión · grano: un tipo de gestión
CREATE TABLE crm_tipogestion (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  tipogestion_id INT NOT NULL COMMENT 'Id',
  descripcion VARCHAR(255) NULL COMMENT 'Llamada saliente, Predictivo, Ivr…',
  ht TINYINT NOT NULL COMMENT '1 si Crm_Sistema lo marca como HT',
  activo TINYINT(1) NULL COMMENT 'Activo',
  copiado_en DATETIME NOT NULL COMMENT 'Cuándo se copió o actualizó la fila',
  PRIMARY KEY (crm_sx, tipogestion_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Copia del catálogo de tipos de gestión';

-- ---------------------------------------------------------------------
-- Capa 3 · Consolidada: estado de números, cliente-campaña e indicadores
-- ---------------------------------------------------------------------
-- Capa 3 · Estado de cada número con toda su evidencia · grano: un número normalizado
CREATE TABLE ht_telefono_estado (
  numero VARCHAR(11) NOT NULL COMMENT 'Número normalizado',
  marcaciones_pred INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Σ intentos del predictivo',
  marcaciones_ivr INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Marcaciones IVR',
  envios_sms INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'SMS enviados',
  llamadas_cdr INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Llamadas conectadas según el operador',
  gestiones_crm INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Gestiones del CRM con este número',
  contactos_persona INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Eventos o gestiones en N1–N4',
  senales_vida INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Eventos con señal de vida',
  rechazos_21 INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Rechazos de red (Q.850 21)',
  timbres_19 INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Timbró sin respuesta (19)',
  no_asignado INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Número no asignado o cambiado (1, 22)',
  dias_con_rechazo SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Días distintos con rechazo',
  listas_con_rechazo SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Listas distintas con rechazo',
  primera_fecha DATE NOT NULL COMMENT 'Primer evento',
  ultima_fecha DATE NOT NULL COMMENT 'Último evento',
  ultima_senal_vida DATE NULL COMMENT 'Última señal de vida',
  ultimo_contacto_persona DATE NULL COMMENT 'Último contacto con persona',
  operador VARCHAR(12) NULL COMMENT 'Último operador conocido',
  estado ENUM('VALIDO','VIVO_SIN_CONTACTO','SOSPECHOSO','INVALIDO','SIN_EVIDENCIA') NOT NULL COMMENT 'VALIDO · VIVO_SIN_CONTACTO · SOSPECHOSO · INVALIDO · SIN_EVIDENCIA',
  motivo VARCHAR(120) NULL COMMENT 'Por qué tiene ese estado',
  estado_desde DATE NOT NULL COMMENT 'Desde cuándo',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (numero),
  KEY ix_ht_telefono_estado_estado (estado)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Estado de cada número con toda su evidencia';
-- Capa 3 · Foto mensual del estado de cada número · grano: mes × número
CREATE TABLE ht_telefono_estado_hist (
  periodo CHAR(7) NOT NULL COMMENT 'AAAA-MM',
  numero VARCHAR(11) NOT NULL COMMENT 'Número',
  estado ENUM('VALIDO','VIVO_SIN_CONTACTO','SOSPECHOSO','INVALIDO','SIN_EVIDENCIA') NOT NULL COMMENT 'Estado al cierre del mes',
  marcaciones INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Marcaciones del mes',
  contactos_persona INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Contactos del mes',
  senales_vida INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Señales de vida del mes',
  rechazos_21 INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Rechazos del mes',
  PRIMARY KEY (periodo, numero)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Foto mensual del estado de cada número';
-- Capa 3 · Resumen CRM + HT por deudor y campaña: la base de la cobertura total · grano: deudor × campaña
CREATE TABLE ht_cliente_campana (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  campana_id INT NOT NULL COMMENT 'Campaña',
  deudor_id INT NOT NULL COMMENT 'Deudor',
  cartera_id INT NOT NULL COMMENT 'Cartera',
  cosecha VARCHAR(50) NULL COMMENT 'Cosecha principal',
  en_universo TINYINT(1) NOT NULL COMMENT 'Obligación activa (activo=1, eliminado=0, retirado=0)',
  cargado_pred TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Estuvo en alguna lista del predictivo',
  marcado_pred TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Se marcó al menos una vez',
  contestada_pred TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Habló con un asesor (4101)',
  intentos_pred SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Σ intentos',
  marcado_ivr TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Marcado por IVR',
  contesto_ivr TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'IVR contestado',
  marco_1_ivr TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Pidió asesor (4102)',
  marcaciones_ivr SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Marcaciones IVR',
  envio_sms TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Recibió SMS',
  envios_sms SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'SMS enviados',
  mejor_codigo_ht SMALLINT UNSIGNED NULL COMMENT 'Mejor 4xxx del mes',
  primera_fecha_ht DATE NULL COMMENT 'Primer toque HT',
  ultima_fecha_ht DATE NULL COMMENT 'Último toque HT',
  gestiones_crm SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Gestiones del CRM',
  mejor_codigo_crm CHAR(4) NULL COMMENT 'MIN(código) como hoy',
  cd TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Contacto directo (1111–1124)',
  cpp TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'CPP (1111–1119)',
  pp TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'PP (1111–1116)',
  nivel_unificado CHAR(2) NOT NULL COMMENT 'Mejor nivel entre CRM y HT',
  pago TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Pagó en el mes',
  monto_pagado_soles DECIMAL(14,2) NOT NULL DEFAULT 0 COMMENT 'Monto pagado',
  fecha_primer_pago DATE NULL COMMENT 'Primer pago del mes',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (crm_sx, campana_id, deudor_id),
  KEY ix_ht_cliente_campana_crm_sx_cartera_id_campana_id (crm_sx, cartera_id, campana_id),
  CONSTRAINT fk_ht_cliente_campana_cat_nivel FOREIGN KEY (nivel_unificado) REFERENCES cat_nivel (nivel)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Resumen CRM + HT por deudor y campaña: la base de la cobertura total';
-- Capa 3 · Indicadores diarios por campaña y canal, listos para el Power BI · grano: campaña × día × canal
CREATE TABLE agg_kpi_campana_dia (
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  campana_id INT NOT NULL COMMENT 'Campaña',
  fecha DATE NOT NULL COMMENT 'Día',
  canal VARCHAR(12) NOT NULL COMMENT 'PREDICTIVO, IVR, SMS, CRM o TOTAL',
  universo INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Deudores en el universo',
  tocados_dia INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Deudores tocados ese día',
  tocados_acum INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Tocados desde el inicio de la campaña',
  respuesta_acum INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Con respuesta (N1–N5)',
  persona_acum INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Con contacto con persona (N1–N4)',
  marcaciones INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Marcaciones o gestiones del día',
  envios INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'SMS del día',
  contestadas INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Contestadas del día',
  carga_sin_marcar INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Filas 4901 del día',
  fuga_pred INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '4101 sin gestión del asesor',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (crm_sx, campana_id, fecha, canal)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Indicadores diarios por campaña y canal, listos para el Power BI';

-- ---------------------------------------------------------------------
-- Capa 4 · Modelos: dataset, puntajes y monitoreo
-- ---------------------------------------------------------------------
-- Capa 4 · Cada modelo entrenado, con su validación · grano: un modelo y versión
CREATE TABLE mdl_modelo (
  modelo_id INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT 'Id',
  nombre VARCHAR(60) NOT NULL COMMENT 'p. ej. CARTERA_A_PAGO',
  tipo ENUM('CLIENTE_PAGO','TELEFONO_CONTACTO') NOT NULL COMMENT 'Qué predice',
  algoritmo ENUM('SCORECARD','XGBOOST','BAYES_EMPIRICO') NOT NULL COMMENT 'Método',
  version VARCHAR(20) NOT NULL COMMENT 'Versión',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  cartera_id INT NOT NULL COMMENT 'Cartera',
  objetivo VARCHAR(200) NOT NULL COMMENT 'Definición del evento (≥ 1 pago en el mes)',
  meses_entrenamiento VARCHAR(60) NOT NULL COMMENT 'p. ej. 2026-05..2026-07 + linaje',
  mes_validacion CHAR(7) NULL COMMENT 'Mes de validación',
  mes_prueba CHAR(7) NULL COMMENT 'Mes de prueba',
  version_dataset VARCHAR(20) NULL COMMENT 'Dataset usado',
  metricas JSON NULL COMMENT 'AUC, captura del 20% superior, calibración',
  variables JSON NULL COMMENT 'Variables y su peso',
  estado ENUM('BORRADOR','VALIDADO','ACTIVO','RETIRADO') NOT NULL DEFAULT 'BORRADOR' COMMENT 'Solo uno ACTIVO por cartera y tipo',
  creado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'Registro',
  aprobado_por VARCHAR(40) NULL COMMENT 'Quién lo aprobó',
  aprobado_en DATETIME NULL COMMENT 'Cuándo',
  PRIMARY KEY (modelo_id),
  UNIQUE KEY uq_mdl_modelo_nombre_version (nombre, version),
  CONSTRAINT fk_mdl_modelo_cfg_cartera FOREIGN KEY (crm_sx, cartera_id) REFERENCES cfg_cartera (crm_sx, cartera_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cada modelo entrenado, con su validación';
-- Capa 4 · Puntos por tramo de cada variable: el modelo dentro de la base · grano: modelo × variable × tramo
CREATE TABLE mdl_scorecard (
  modelo_id INT UNSIGNED NOT NULL COMMENT 'Modelo',
  variable VARCHAR(60) NOT NULL COMMENT 'Variable del dataset (''_INTERCEPTO'' para la constante)',
  tramo SMALLINT UNSIGNED NOT NULL COMMENT 'Orden del tramo',
  desde DECIMAL(16,4) NULL COMMENT 'Límite inferior (numéricas)',
  hasta DECIMAL(16,4) NULL COMMENT 'Límite superior, excluido',
  categoria VARCHAR(100) NULL COMMENT 'Valor (categóricas)',
  puntos DECIMAL(9,3) NOT NULL COMMENT 'Puntos que suma',
  woe DECIMAL(9,5) NULL COMMENT 'Peso de evidencia',
  n_entrenamiento INT UNSIGNED NULL COMMENT 'Casos en el tramo',
  tasa_evento DECIMAL(7,5) NULL COMMENT 'Tasa de pago del tramo',
  PRIMARY KEY (modelo_id, variable, tramo),
  CONSTRAINT fk_mdl_scorecard_mdl_modelo FOREIGN KEY (modelo_id) REFERENCES mdl_modelo (modelo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Puntos por tramo de cada variable: el modelo dentro de la base';
-- Capa 4 · Una fila por deudor y campaña con las variables al inicio del mes y el resultado · grano: versión × deudor × campaña
CREATE TABLE mdl_dataset_cliente_mes (
  version_dataset VARCHAR(20) NOT NULL COMMENT 'Versión del SQL que lo armó',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  campana_id INT NOT NULL COMMENT 'Campaña',
  deudor_id INT NOT NULL COMMENT 'Deudor',
  cartera_id INT NOT NULL COMMENT 'Cartera',
  periodo CHAR(7) NOT NULL COMMENT 'AAAA-MM',
  cosecha VARCHAR(50) NULL COMMENT 'Cosecha principal',
  cartera_origen_id INT NULL COMMENT 'Cartera de origen',
  entidad VARCHAR(100) NULL COMMENT 'Originador',
  producto_principal VARCHAR(100) NULL COMMENT 'Producto de mayor deuda',
  n_obligaciones SMALLINT UNSIGNED NOT NULL COMMENT 'Obligaciones activas',
  capital_soles DECIMAL(14,2) NULL COMMENT 'Capital en soles',
  deuda_soles DECIMAL(14,2) NULL COMMENT 'Deuda en soles',
  monto_campania_soles DECIMAL(14,2) NULL COMMENT 'Oferta en soles',
  descuento_tipo VARCHAR(20) NULL COMMENT 'PORCENTAJE («85%»), MONTO («S/ 50.00»), OTRO (una forma nueva, para revisar) o vacío (D34)',
  descuento_pct DECIMAL(5,2) NULL COMMENT 'El % tal cual; si es el descuento o lo que paga el cliente lo confirma J14',
  descuento_monto DECIMAL(12,2) NULL COMMENT 'Monto fijo (S/ 50, S/ 100)',
  anios_desde_castigo DECIMAL(5,2) NULL COMMENT 'Años desde el castigo',
  meses_en_cartera SMALLINT UNSIGNED NULL COMMENT 'Meses desde la compra o asignación',
  pagos_previos_3m TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Meses con pago en los 3 anteriores',
  meses_con_pago_total SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Meses con pago en toda la historia (con linaje)',
  gestiones_crm_previas_3m SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Gestiones en los 3 meses anteriores',
  mejor_nivel_previo CHAR(2) NULL COMMENT 'Mejor nivel de los 3 meses anteriores',
  n_telefonos SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Teléfonos activos',
  n_telefonos_titular SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Teléfonos del titular',
  n_telefonos_validos SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Válidos o vivos al cierre del mes anterior',
  ht_contesto_ivr_mes_ant TINYINT(1) NULL COMMENT 'Contestó el IVR el mes anterior',
  ht_marco_1_mes_ant TINYINT(1) NULL COMMENT 'Marcó 1 el mes anterior',
  ht_contactabilidad_mejor_num DECIMAL(7,6) NULL COMMENT 'p_contacto del mejor número al inicio del mes',
  ht_intentos_mes_ant SMALLINT UNSIGNED NULL COMMENT 'Intentos HT del mes anterior',
  y_pago TINYINT(1) NULL COMMENT 'Objetivo: ≥ 1 pago en el mes (vacío hasta que cierre)',
  monto_pagado_soles DECIMAL(14,2) NULL COMMENT 'Monto pagado en el mes',
  generado_en DATETIME NOT NULL COMMENT 'Cuándo se armó',
  PRIMARY KEY (version_dataset, crm_sx, campana_id, deudor_id),
  KEY ix_mdl_dataset_cliente_mes_crm_sx_cartera_id_periodo (crm_sx, cartera_id, periodo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Una fila por deudor y campaña con las variables al inicio del mes y el resultado';
-- Capa 4 · Probabilidad de pago, valor esperado y cuadrante de cada deudor · grano: modelo × deudor × campaña
CREATE TABLE mdl_score_cliente (
  modelo_id INT UNSIGNED NOT NULL COMMENT 'Modelo',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  campana_id INT NOT NULL COMMENT 'Campaña',
  deudor_id INT NOT NULL COMMENT 'Deudor',
  puntaje DECIMAL(9,3) NULL COMMENT 'Suma de puntos (scorecard)',
  p_pago DECIMAL(7,6) NOT NULL COMMENT 'Probabilidad de pago en el mes',
  valor_esperado DECIMAL(14,2) NULL COMMENT 'p_pago × monto de campaña (o deuda)',
  decil TINYINT UNSIGNED NULL COMMENT '1 = mejor',
  cuadrante CHAR(2) NULL COMMENT 'P1–P4 con las reglas del motor',
  cuadrante_motivo VARCHAR(80) NULL COMMENT 'Por qué',
  grupo ENUM('PRIORIZADO','CONTROL') NOT NULL DEFAULT 'PRIORIZADO' COMMENT 'Prueba de recaudo: CONTROL sale al azar con cfg_cartera.pct_control, fijo por deudor, y se gestiona como hoy, sin el orden del modelo',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (modelo_id, crm_sx, campana_id, deudor_id),
  KEY ix_mdl_score_cliente_crm_sx_campana_id_cuadrante (crm_sx, campana_id, cuadrante),
  KEY ix_mdl_score_cliente_crm_sx_campana_id_grupo (crm_sx, campana_id, grupo),
  CONSTRAINT fk_mdl_score_cliente_mdl_modelo FOREIGN KEY (modelo_id) REFERENCES mdl_modelo (modelo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Probabilidad de pago, valor esperado y cuadrante de cada deudor';
-- Capa 4 · Probabilidad de hablar con una persona en cada número · grano: modelo × número
CREATE TABLE mdl_score_telefono (
  modelo_id INT UNSIGNED NOT NULL COMMENT 'Modelo',
  numero VARCHAR(11) NOT NULL COMMENT 'Número',
  grupo VARCHAR(80) NULL COMMENT 'Origen × tipo × operador',
  tasa_grupo DECIMAL(7,6) NULL COMMENT 'Tasa de contacto del grupo (punto de partida)',
  n_obs INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Intentos observados (ponderados por fecha)',
  contactos INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Contactos con persona',
  p_contacto DECIMAL(7,6) NOT NULL COMMENT 'Tasa suavizada (empírico bayesiano)',
  estado_numero ENUM('VALIDO','VIVO_SIN_CONTACTO','SOSPECHOSO','INVALIDO','SIN_EVIDENCIA') NULL COMMENT 'Estado del número',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (modelo_id, numero),
  CONSTRAINT fk_mdl_score_telefono_mdl_modelo FOREIGN KEY (modelo_id) REFERENCES mdl_modelo (modelo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Probabilidad de hablar con una persona en cada número';
-- Capa 4 · Orden de los números de cada deudor para marcar · grano: modelo × deudor × campaña × número
CREATE TABLE mdl_rank_telefono (
  modelo_id INT UNSIGNED NOT NULL COMMENT 'Modelo',
  crm_sx TINYINT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Origen Crm_Sistema (1 = bd_crm, 2 = bd_cartera_g)',
  campana_id INT NOT NULL COMMENT 'Campaña',
  deudor_id INT NOT NULL COMMENT 'Deudor',
  numero VARCHAR(11) NOT NULL COMMENT 'Número',
  telefono_id INT NULL COMMENT 'Teléfono de Crm_Sistema',
  rank_en_deudor TINYINT UNSIGNED NOT NULL COMMENT '1 = marcar primero',
  p_contacto DECIMAL(7,6) NOT NULL COMMENT 'Probabilidad usada para ordenar',
  excluido TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1 si el número está INVALIDO',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (modelo_id, crm_sx, campana_id, deudor_id, numero),
  CONSTRAINT fk_mdl_rank_telefono_mdl_modelo FOREIGN KEY (modelo_id) REFERENCES mdl_modelo (modelo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Orden de los números de cada deudor para marcar';
-- Capa 4 · Cómo rinde cada modelo mes a mes · grano: modelo × mes × segmento
CREATE TABLE mdl_monitoreo (
  modelo_id INT UNSIGNED NOT NULL COMMENT 'Modelo',
  periodo CHAR(7) NOT NULL COMMENT 'AAAA-MM',
  segmento VARCHAR(60) NOT NULL COMMENT 'TOTAL, COSECHA=CARTERA_E01, GRUPO=CONTROL o GRUPO=PRIORIZADO',
  n INT UNSIGNED NOT NULL COMMENT 'Deudores',
  eventos INT UNSIGNED NOT NULL COMMENT 'Pagadores',
  auc DECIMAL(5,4) NULL COMMENT 'AUC',
  captura_top20 DECIMAL(5,4) NULL COMMENT '% de pagadores en el 20% superior',
  esperado DECIMAL(12,4) NULL COMMENT 'Σ p_pago',
  observado INT UNSIGNED NULL COMMENT 'Pagadores reales',
  recaudo_soles DECIMAL(14,2) NULL COMMENT 'Soles cobrados en el mes por el segmento: la variable que decide',
  captura_top20_soles DECIMAL(5,4) NULL COMMENT '% de los soles cobrados que estaban en el 20% superior',
  psi DECIMAL(7,4) NULL COMMENT 'Estabilidad de la población',
  calculado_en DATETIME NOT NULL COMMENT 'Cálculo',
  PRIMARY KEY (modelo_id, periodo, segmento),
  CONSTRAINT fk_mdl_monitoreo_mdl_modelo FOREIGN KEY (modelo_id) REFERENCES mdl_modelo (modelo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cómo rinde cada modelo mes a mes';

-- Claves foráneas que cierran un ciclo (cfg_cartera ↔ mdl_modelo)
ALTER TABLE cfg_cartera ADD CONSTRAINT fk_cfg_cartera_modelo_cliente FOREIGN KEY (modelo_cliente_id) REFERENCES mdl_modelo (modelo_id);
ALTER TABLE cfg_cartera ADD CONSTRAINT fk_cfg_cartera_modelo_telefono FOREIGN KEY (modelo_telefono_id) REFERENCES mdl_modelo (modelo_id);

-- ---------------------------------------------------------------------
-- Vistas
-- ---------------------------------------------------------------------
-- Una sola lista de gestiones CRM y eventos HT, con el nivel unificado
CREATE OR REPLACE VIEW v_gestion_unificada AS
SELECT 'CRM' COLLATE utf8mb4_unicode_ci AS origen, COALESCE(tg.descripcion, 'CRM') AS canal, g.crm_sx, c.cartera_id, g.campana_id, g.deudor_id,
       g.telefono_id, CAST(NULL AS CHAR(11)) COLLATE utf8mb4_unicode_ci AS numero, g.fecha_hora, r.codigo, r.nivel, n.orden AS nivel_orden,
       g.gestion_id AS ref_id
FROM crm_gestion g
JOIN crm_resultado r ON r.crm_sx = g.crm_sx AND r.resultado_id = g.resultado_id
LEFT JOIN crm_tipogestion tg ON tg.crm_sx = g.crm_sx AND tg.tipogestion_id = g.tipogestion_id
LEFT JOIN crm_campana c ON c.crm_sx = g.crm_sx AND c.campana_id = g.campana_id
LEFT JOIN cat_nivel n ON n.nivel = r.nivel
WHERE COALESCE(g.eliminado, 0) = 0
UNION ALL
SELECT 'HT', e.canal, e.crm_sx, e.cartera_id, e.campana_id, e.deudor_id, e.telefono_id, e.numero, e.fecha_hora,
       CAST(e.codigo_ht AS CHAR(4)) COLLATE utf8mb4_unicode_ci, t.nivel, n.orden, e.evento_id
FROM ht_evento e
JOIN cat_tipif_ht t ON t.codigo = e.codigo_ht
JOIN cat_nivel n ON n.nivel = t.nivel;

-- Cobertura total, CRM y HT por campaña
CREATE OR REPLACE VIEW v_kpi_cobertura_campana AS
SELECT crm_sx, cartera_id, campana_id,
       COUNT(*) AS universo,
       SUM(gestiones_crm > 0) AS con_gestion_crm,
       SUM(marcado_pred OR marcado_ivr OR envio_sms) AS con_ht,
       SUM(gestiones_crm > 0 OR marcado_pred OR marcado_ivr OR envio_sms) AS cobertura_total,
       SUM(nivel_unificado IN ('N1','N2','N3','N4')) AS contacto_persona,
       ROUND(100 * SUM(gestiones_crm > 0 OR marcado_pred OR marcado_ivr OR envio_sms) / COUNT(*), 1) AS pct_cobertura_total
FROM ht_cliente_campana
WHERE en_universo = 1
GROUP BY crm_sx, cartera_id, campana_id;

-- Cuántos eventos se atribuyeron con cada método, por archivo
CREATE OR REPLACE VIEW v_calidad_atribucion AS
SELECT e.canal, a.archivo_id, a.nombre_archivo, e.metodo_atribucion, COUNT(*) AS eventos
FROM ht_evento e
JOIN ht_archivo a ON a.archivo_id = e.archivo_id
GROUP BY e.canal, a.archivo_id, a.nombre_archivo, e.metodo_atribucion;

-- Puntajes del modelo activo con las columnas que ya lee dashboard_masivo; el grupo de control sale sin el orden del modelo
CREATE OR REPLACE VIEW v_salida_dashboard_masivo AS
SELECT d.documento AS Doc_Cartera,
       IF(s.grupo = 'CONTROL', NULL, s.p_pago) AS p_pago,
       IF(s.grupo = 'CONTROL', NULL, s.valor_esperado) AS valor_esperado,
       IF(s.grupo = 'CONTROL', NULL, s.cuadrante) AS Cuadrante_Cobranza,
       IF(s.grupo = 'CONTROL', 'Grupo de control: se gestiona como hoy', s.cuadrante_motivo) AS Cuadrante_Motivo,
       s.grupo AS Grupo_Recaudo, s.campana_id, m.version AS modelo_version
FROM mdl_score_cliente s
JOIN mdl_modelo m ON m.modelo_id = s.modelo_id AND m.estado = 'ACTIVO'
JOIN crm_deudor d ON d.crm_sx = s.crm_sx AND d.deudor_id = s.deudor_id;

-- Recaudo del mes por grupo de la prueba (priorizado frente a control): la medida que decide si esto sirve
CREATE OR REPLACE VIEW v_recaudo_por_grupo AS
SELECT s.crm_sx, cc.cartera_id, s.campana_id, s.modelo_id, s.grupo,
       COUNT(*) AS deudores,
       SUM(cc.pago) AS pagadores,
       ROUND(SUM(cc.pago) / COUNT(*), 4) AS tasa_pago,
       SUM(cc.monto_pagado_soles) AS recaudo_soles,
       ROUND(SUM(cc.monto_pagado_soles) / COUNT(*), 2) AS recaudo_por_deudor
FROM mdl_score_cliente s
JOIN ht_cliente_campana cc ON cc.crm_sx = s.crm_sx AND cc.campana_id = s.campana_id AND cc.deudor_id = s.deudor_id
WHERE cc.en_universo = 1
GROUP BY s.crm_sx, cc.cartera_id, s.campana_id, s.modelo_id, s.grupo;


-- =====================================================================
-- Semillas: catálogos, configuración y reglas v1
-- =====================================================================
INSERT INTO cfg_origen_crm_sistema (crm_sx, esquema, descripcion) VALUES
  (1, 'bd_crm', 'Crm_Sistema principal: todas las carteras de EMPRESA'),
  (2, 'bd_cartera_g', 'Crm_Sistema propio de Cartera_G');
-- Nombres de trabajo: el job de copia los reemplaza por cartera.nombre
INSERT INTO cfg_cartera (crm_sx, cartera_id, nombre, instancia, cartera_principal, carteras_agrupadas, eje_segmentacion, registra_pagos, horizonte_dias, activa_ht) VALUES
  (1, 57, 'Cartera_A', 'comprada', 'CAPAC', '40,41,47,48,49,52,53,55,56,57', 'COSECHA', 1, NULL, 1);
INSERT INTO cfg_linaje (crm_sx, cartera_id, cosecha, cartera_origen_id, vigente_desde, notas) VALUES
  (1, 57, 'COD_DQ01', 41, NULL, 'E15'),
  (1, 57, 'COD_DQ02', 47, NULL, 'E15'),
  (1, 57, 'CARTERA_E01', 49, NULL, 'E15'),
  (1, 57, 'CARTERA_E02', 52, NULL, 'E15'),
  (1, 57, 'CARTERA_E03', 53, NULL, 'E15'),
  (1, 57, 'COD_FP02', 55, NULL, 'E15'),
  (1, 57, 'CARTERA_E04', 56, NULL, 'E15'),
  (1, 57, 'CARTERA_G01', NULL, '2026-05-01', 'Nació en la 57 (E15)'),
  (1, 57, 'COD_DQ03', NULL, '2026-07-01', 'Nació en la 57 (E15)'),
  (1, 57, 'CARTERA_E05', NULL, '2026-07-01', 'Nació en la 57 (E15)');
INSERT INTO cat_canal (canal, descripcion, grano, activo) VALUES
  ('PREDICTIVO', 'Marcador predictivo con asesores', 'teléfono × lista, con sus intentos y el último resultado', 1),
  ('IVR', 'Llamada con audio y menú de teclas', 'una marcación', 1),
  ('SMS', 'Mensaje de texto masivo', 'un envío', 1),
  ('CDR', 'Llamadas facturadas por el operador', 'una llamada conectada', 1),
  ('CORREO', 'Correo masivo', 'un envío (por definir con el reporte)', 0),
  ('WHATSAPP', 'WhatsApp', 'un mensaje (por definir)', 0);
INSERT INTO cat_q850 (causa, nombre_en, descripcion, familia, senal_vida) VALUES
  (1, 'Unallocated (unassigned) number', 'Número no asignado', 'INVALIDO', 0),
  (16, 'Normal call clearing', 'Llamada terminada normalmente', 'NORMAL', 1),
  (17, 'User busy', 'Ocupado', 'LINEA_VIVA', 1),
  (18, 'No user responding', 'El teléfono no responde', 'NO_RESPONDE', 0),
  (19, 'No answer from user (user alerted)', 'Timbró y nadie contestó', 'LINEA_VIVA', 1),
  (21, 'Call rejected', 'Llamada rechazada', 'RECHAZO', 0),
  (22, 'Number changed', 'Número cambiado', 'INVALIDO', 0),
  (38, 'Network out of order', 'Red fuera de servicio', 'FALLA_RED', 0);
INSERT INTO cat_nivel (nivel, nombre, orden, contacto_persona, descripcion) VALUES
  ('N1', 'Pago o compromiso', 1, 1, 'CRM 1111–1116 (PP del Power BI)'),
  ('N2', 'Otro contacto directo', 2, 1, 'CRM 1117–1124 (resto del CD del Power BI) y filas antiguas de contacto directo (1150 «Compromiso incumplido»)'),
  ('N3', 'Contacto indirecto', 3, 1, 'CRM con contactabilidad «Contacto Indirecto» (1125–1129)'),
  ('N4', 'Persona por HT', 4, 1, 'HT 4101–4103, 4622; CRM 1142, 1148, 1149 (el titular escribió o respondió)'),
  ('N5', 'Contestó, sin persona confirmada', 5, 0, 'HT 4201–4203, 4614; CRM 1131, 1151, 1157 (IVR contestado, J12)'),
  ('N6', 'Línea viva sin respuesta', 6, 0, 'HT 4211, 4301, 4302; CRM 1132, 1158'),
  ('N7', 'No conectó o inválido', 7, 0, 'HT 4303–4501, 4604, 4612; CRM «Sin Contacto» (1133–1141, 1145, 1146, 1150, 1159)'),
  ('N8', 'Mensaje enviado', 8, 0, 'HT 4601–4603, 4611, 4613, 4621; CRM 0001, 1130, 1143, 1144, 1147, 1152–1156'),
  ('N9', 'Sin gestión de contacto', 9, 0, 'HT 4901, 4902, 4999; CRM 1160–1162 (búsqueda y sin gestión)');
INSERT INTO cat_tipif_ht (codigo, nombre, grupo, nivel, senal_vida, persona, es_gestion, equivalente_crm_sistema, nota_equivalencia, activo) VALUES
  (4101, 'Habló con un asesor', 'PERSONA', 'N4', 1, 'SI', 1, NULL, 'El asesor tipifica en el CRM (11xx); se enlaza por gestion_id', 1),
  (4102, 'Pidió asesor en el IVR (marcó 1)', 'PERSONA', 'N4', 1, 'SI', 1, '1157', '1157 = «IVR Contestado - Voz Humana» en Crm_Sistema, que es el que vale (J12); devolverlo requiere S3 y S4 (6.7)', 1),
  (4103, 'Contestó y no había asesor', 'PERSONA', 'N4', 1, 'SI', 1, NULL, 'Abandonada del predictivo', 1),
  (4201, 'IVR: marcó otra tecla', 'CONTESTO', 'N5', 1, 'SIN_CONFIRMAR', 1, '1157', 'Ver 4102', 1),
  (4202, 'IVR: escuchó sin marcar', 'CONTESTO', 'N5', 1, 'SIN_CONFIRMAR', 1, '1157', 'Ver 4102', 1),
  (4203, 'IVR: colgó', 'CONTESTO', 'N5', 1, 'SIN_CONFIRMAR', 1, '1157', 'Ver 4102', 1),
  (4211, 'Buzón o contestadora', 'LINEA_VIVA', 'N6', 1, 'NO', 1, '1158', 'Crm_Sistema tradujo el buzón del predictivo a 1133 (D19)', 1),
  (4301, 'Timbró y no contestó', 'LINEA_VIVA', 'N6', 1, 'NO', 1, '1132', NULL, 1),
  (4302, 'Ocupado', 'LINEA_VIVA', 'N6', 1, 'NO', 1, '1134', '1134 junta «no ingresa» y «ocupado»', 1),
  (4303, 'Usuario no responde', 'NO_CONECTO', 'N7', 0, 'NO', 1, '1134', NULL, 1),
  (4401, 'Rechazada por la red', 'NO_CONECTO', 'N7', 0, 'NO', 1, '1159', 'Un rechazo no prueba que el número esté muerto (E11)', 1),
  (4402, 'Falla de red', 'NO_CONECTO', 'N7', 0, 'NO', 1, '1134', 'Q.850 38: la llamada no ingresa', 1),
  (4501, 'Número no asignado o cambiado', 'NO_CONECTO', 'N7', 0, 'NO', 1, '1138', NULL, 1),
  (4601, 'SMS enviado', 'MENSAJE', 'N8', 0, 'NO_APLICA', 1, '1156', '1156 en Crm_Sistema; 1151 en el documento 2019', 1),
  (4602, 'SMS entregado a la red', 'MENSAJE', 'N8', 0, 'NO_APLICA', 1, '1156', 'Acuse del operador (PROVEEDOR_CORREO), no del teléfono', 0),
  (4603, 'SMS entregado al teléfono', 'MENSAJE', 'N8', 1, 'NO_APLICA', 1, '1156', 'Requiere el acuse de entrega al teléfono', 0),
  (4604, 'SMS no entregado', 'NO_CONECTO', 'N7', 0, 'NO_APLICA', 1, NULL, 'Requiere el acuse de error', 0),
  (4611, 'Correo enviado', 'MENSAJE', 'N8', 0, 'NO_APLICA', 1, '1144', NULL, 0),
  (4612, 'Correo rebotado', 'NO_CONECTO', 'N7', 0, 'NO_APLICA', 1, '1146', NULL, 0),
  (4613, 'Correo abierto', 'MENSAJE', 'N8', 0, 'NO_APLICA', 1, '1144', 'La apertura no es confiable', 0),
  (4614, 'Clic en el correo', 'CONTESTO', 'N5', 0, 'SIN_CONFIRMAR', 1, '1144', NULL, 0),
  (4621, 'WhatsApp enviado', 'MENSAJE', 'N8', 0, 'NO_APLICA', 1, '1152', '1152 en Crm_Sistema; 1149 en el documento 2019', 0),
  (4622, 'WhatsApp respondido', 'PERSONA', 'N4', 1, 'SI', 1, '1148', '1148–1149 en Crm_Sistema', 0),
  (4901, 'Cargado sin marcar', 'SIN_GESTION', 'N9', 0, 'NO_APLICA', 0, NULL, 'Intento = 0: no es gestión', 1),
  (4902, 'Marcado sin resultado', 'SIN_GESTION', 'N9', 0, 'NO_APLICA', 0, NULL, 'Intento > 0 sin estado', 1),
  (4999, 'Sin regla (revisar)', 'REVISAR', 'N9', 0, 'NO_APLICA', 0, NULL, 'Debe quedar en 0: si aparece, falta una regla', 1);
-- Documento «Código de Tipificación Prejudicial 2019 V 3.0.2» (pestaña Codigos de Tipificación): 47 códigos
INSERT INTO cat_resultado_negocio (version, codigo, tipificacion, resumen, analisis_deudor, sintesis_interes, tipo_potencial, contactabilidad, tipo_contacto, canal_gestion, mejor_canal, tipo_intensidad, min_call_ce, tipo_ejecucion, gestion_valida, nivel_uso) VALUES
  ('3.0.2', '1111', 'Cancelo deuda', 'Cancelo deuda', 'Registra Pago', 'Convenios|HP', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, 'Alto'),
  ('3.0.2', '1112', 'Pago realizado', 'Pago realizado', 'Registra Pago', 'Convenios|HP', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, 'Alto'),
  ('3.0.2', '1113', 'Cuenta refinanciada', 'Cuenta refinanciada', 'Registra Pago', 'Excluido', NULL, 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, 'Casi nunca'),
  ('3.0.2', '1114', 'Recordatorio de pago', 'Recordatorio de pago', 'Compromisos', 'Probabilidad de Pago', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Media', 0.33, 'Manual', 1, NULL),
  ('3.0.2', '1115', 'Compromiso de pago', 'Compromiso de pago', 'Compromisos', 'Probabilidad de Pago', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Media', 0.33, 'Manual', 1, NULL),
  ('3.0.2', '1116', 'Posible pago', 'Posible pago', 'Compromisos', 'Probabilidad de Pago', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Media', 0.33, 'Manual', 1, NULL),
  ('3.0.2', '1117', 'En negociación', 'En negociación', 'En proceso de Compromiso', 'Probabilidad de Pago', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Alta', 0.33, 'Manual', 1, NULL),
  ('3.0.2', '1118', 'Dificultad de pago', 'Dificultad de pago', 'Sin capacidad de pago', 'Seguimiento', 'Potencial 2', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Alta', 0.165, 'Manual', 1, NULL),
  ('3.0.2', '1119', 'Compromiso de asistencia', 'Compromiso de asistencia', 'En proceso de Compromiso', 'Probabilidad de Pago', 'Potencial 1', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Alta', 0.33, 'Manual', 1, NULL),
  ('3.0.2', '1120', 'Renuente', 'Renuente', 'Sin intención de Pago', 'Excluido', 'Potencial 2', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, 'Casi nunca'),
  ('3.0.2', '1121', 'Insolvente', 'Insolvente', 'Sin capacidad de pago', 'Seguimiento', 'Potencial 2', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1122', 'Reclamo/Descargo', 'Reclamo/Descargo', 'Sin intención de Pago', 'Seguimiento', 'Potencial 2', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1123', 'Contacto sin compromiso, se conversa con el cliente y este no se compromete a efectuar ningún pago, ni acercarse', 'Contacto sin compromiso', 'Sin intención de Pago', 'Seguimiento', 'Potencial 2', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Alta', 0.25, 'Manual', 1, NULL),
  ('3.0.2', '1124', 'Define horarios especiales para llamar al cliente', 'Define horario', 'En proceso de Compromiso', 'Probabilidad de Pago', 'Potencial 2', 'Contacto Directo', 'Contacto Efectivo', 'Telefónico', 'Telefónico', 'Intensidad Alta', 0.2, 'Manual', 1, NULL),
  ('3.0.2', '1125', 'Se dejo el mensaje a cónyuge', 'Mensaje a cónyuge', 'Indirecto', 'Ilocalizado', 'Potencial 2', 'Contacto Indirecto', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Alta', 0.2, 'Manual', 1, NULL),
  ('3.0.2', '1126', 'Se dejo el mensaje a familiar', 'Mensaje a familiar', 'Indirecto', 'Ilocalizado', 'Potencial 3', 'Contacto Indirecto', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Baja', 0.15, 'Manual', 1, NULL),
  ('3.0.2', '1127', 'Se dejo el mensaje a terceros', 'Mensaje a terceros', 'Indirecto', 'Ilocalizado', NULL, 'Contacto Indirecto', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Intensidad Baja', 0.15, 'Manual', 1, NULL),
  ('3.0.2', '1128', 'Fallecido', 'Fallecido', 'Inubicable', 'Ilocalizado', NULL, 'Contacto Indirecto', 'Contacto Efectivo', 'Telefónico y Campo', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1129', 'No atendió nadie, se dejo carta bajo puerta - confirmado', 'Bajo puerta - Confirmado', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Contacto Indirecto', 'Contacto Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1130', 'No atendió nadie, se dejo carta bajo puerta - sin confirmar', 'Bajo puerta - Sin confirmar', 'No se puede contactar', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1131', 'Contestan no se identifican cortan la llamada', 'Cortan la llamada', 'Contacto no determinado', 'Ilocalizado', 'Potencial 3', 'Por Determinar', 'Contacto No Efectivo', 'Telefónico', 'Telefónico', 'Cobertura 2', 0.075, 'Manual', 1, NULL),
  ('3.0.2', '1132', 'Timbra, no contesta', 'No contestan', 'Contacto no determinado', 'Ilocalizado', 'Potencial 4', 'Por Determinar', 'Contacto No Efectivo', 'Telefónico', 'Telefónico', 'Cobertura 2', 0.075, 'Manual', 1, NULL),
  ('3.0.2', '1133', 'Teléfono Apagado', 'Teléfono Apagado', 'Inubicable', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Telefónico', 'Telefónico', 'Sin Intensidad', 0.05, 'Manual', 1, NULL),
  ('3.0.2', '1134', 'Sin contacto, no ingresa la llamada, no hay mensajería u ocupado', 'Sin contacto', 'Inubicable', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Telefónico', 'Telefónico', 'Cobertura 2', 0.05, 'Manual', 0, NULL),
  ('3.0.2', '1135', 'Mudado', 'Mudado', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1136', 'Dirección equivocada', 'Dirección equivocada', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1137', 'Zona peligrosa', 'Zona peligrosa', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1138', 'Fuera de servicio/No existe', 'Fds/Ne', 'Inubicable', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Telefónico', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1139', 'Numero pertenece a terceros sin vinculo', 'Nro. No pertenece', 'Inubicable', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Telefónico', 'Telefónico', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1140', 'Fuera de zona', 'Fuera de zona', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1141', 'Dirección no existe', 'Dirección no existe', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Campo', 'Campo', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1142', 'Recepcionar correo', 'Recepcionar correo', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'Email', 'Email', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1143', 'Enviar correo', 'Enviar correo', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'Email', 'Email', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1144', 'Se envió correo Masivo', 'Correo masivo', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'Email', 'Email', 'Sin Intensidad', 0.0, 'Masivo', 0, NULL),
  ('3.0.2', '1145', 'Correo pertenece a terceros sin vinculo', 'Correo no pertenece', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Email', 'Email', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1146', 'Correo incorrecto', 'Correo incorrecto', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Email', 'Email', 'Sin Intensidad', 0.0, 'Masivo', 0, NULL),
  ('3.0.2', '1147', 'Recepcionar WhatsApp', 'Recepcionar WhatsApp', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'WhatsApp', 'WhatsApp', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1148', 'Enviar WhatsApp', 'Enviar WhatsApp', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'WhatsApp', 'WhatsApp', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1149', 'Se envió WhatsApp masivo', 'WhatsApp masivo', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'WhatsApp', 'WhatsApp', 'Sin Intensidad', 0.0, 'Masivo', 0, NULL),
  ('3.0.2', '1150', 'Enviar SMS', 'Enviar SMS', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'SMS', 'SMS', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1151', 'Se envió SMS masivo', 'SMS masivo', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'SMS', 'SMS', 'Sin Intensidad', 0.0, 'Masivo', 0, NULL),
  ('3.0.2', '1152', 'IVR Contestado', 'IVR Contestado', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'IVR', 'IVR', 'Sin Intensidad', 0.0, 'Masivo', 1, NULL),
  ('3.0.2', '1153', 'IVR No Contestado', 'IVR No Contestado', 'Proceso de Contacto', 'Ilocalizado', NULL, 'Por Determinar', 'Contacto No Efectivo', 'IVR', 'IVR', 'Sin Intensidad', 0.0, 'Masivo', 1, NULL),
  ('3.0.2', '1154', 'IVR Sin Contacto', 'IVR Sin Contacto', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'IVR', 'IVR', 'Sin Intensidad', 0.0, 'Masivo', 0, NULL),
  ('3.0.2', '1155', 'Se encontraron resultados', 'Se encontraron resultados', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Búsqueda', 'Búsqueda', 'Sin Intensidad', 0.0, 'Manual', 1, NULL),
  ('3.0.2', '1156', 'No se encontraron resultados.', 'No se encontraron resultados.', 'No se puede contactar', 'Ilocalizado', NULL, 'Sin Contacto', 'Contacto No Efectivo', 'Búsqueda', 'Búsqueda', 'Sin Intensidad', 0.0, 'Manual', 0, NULL),
  ('3.0.2', '1157', 'Sin gestión', 'Sin gestión', 'Sin Gestión', 'Sin Gestión', NULL, 'Sin Gestión', 'Sin Gestión', 'Sin Gestión', 'Sin Gestión', 'Sin Intensidad', 0.0, NULL, 0, NULL);
INSERT INTO ht_proveedor (proveedor_id, nombre, tipo_acceso, activo, notas) VALUES
  (1, 'PROVEEDOR_IVR2', 'ARCHIVO', 1, 'Predictivo e IVR (reportes CSV)'),
  (2, 'PROVEEDOR_IVR1', 'ARCHIVO', 0, 'IVR de 2025 (historia en gest_ivr)'),
  (3, 'PROVEEDOR_TEL', 'ARCHIVO', 1, 'SMS (cuenta proveedor_tel, reportes XLSX)'),
  (4, 'PROVEEDOR_SMS1', 'ARCHIVO', 0, 'SMS en la historia de gest_sms'),
  (5, 'PROVEEDOR_SMS2', 'ARCHIVO', 0, 'SMS en gest_sms; la carpeta PROVEEDOR_SMS2 trae reportes de la cuenta proveedor_tel'),
  (6, 'PROVEEDOR_CORREO', 'ARCHIVO', 0, 'SMS con acuse «Entregado a la red» (gest_sms)'),
  (7, 'OPERADOR_CDR', 'ARCHIVO', 1, 'CDR mensual del operador; quién lo entrega está por confirmar (J2)');
INSERT INTO ht_formato (formato_id, proveedor_id, canal, codigo, tipo_archivo, linea_cabecera, separador, firma_cabecera, columnas, formato_fecha, formato_duracion, vigente_desde, vigente_hasta, notas) VALUES
  (1, 1, 'PREDICTIVO', 'PRED_PIVR2_DMY', 'CSV', 0, ',', '4239fac91227a84898d9a279ca5cbbcccca626f4c4ab8d3bfdcc57db79d6c252', '[["telefono", "telefono"], ["estado", "estado"], ["anexo", "anexo"], ["agente", "agente_codigo"], ["fecha", "fecha"], ["duracion", "duracion"], ["timbrado", "timbrado"], ["intento", "intento"], ["bloqueo", "bloqueo"], ["uniqueid", "uniqueid"], ["codigo isup", "codigo_isup"], ["definicion isup", "definicion_isup"], ["doc", "documento"], ["cliente", null], ["idtelefono", "id_telefono"], ["campana_id", "campana_id"]]', '%d/%m/%Y %H:%i', 'SEGUNDOS', '2026-09-01', NULL, '21 listas de Cartera_A (E5)'),
  (2, 1, 'PREDICTIVO', 'PRED_PIVR2_DMY_DOCUMENTO', 'CSV', 0, ',', '14c2d4141278d4bc94122841c138aeeca26f5a9860a70defd75e9bf97414a9ce', '[["telefono", "telefono"], ["estado", "estado"], ["anexo", "anexo"], ["agente", "agente_codigo"], ["fecha", "fecha"], ["duracion", "duracion"], ["timbrado", "timbrado"], ["intento", "intento"], ["bloqueo", "bloqueo"], ["uniqueid", "uniqueid"], ["codigo isup", "codigo_isup"], ["definicion isup", "definicion_isup"], ["documento", "documento"], ["cliente", null], ["idtelefono", "id_telefono"], ["campana_id", "campana_id"]]', '%d/%m/%Y %H:%i', 'SEGUNDOS', '2026-09-26', NULL, 'Lista 3429: ''Documento'' en vez de ''DOC'''),
  (3, 1, 'PREDICTIVO', 'PRED_PIVR2_ISO', 'CSV', 1, ',', '4239fac91227a84898d9a279ca5cbbcccca626f4c4ab8d3bfdcc57db79d6c252', '[["telefono", "telefono"], ["estado", "estado"], ["anexo", "anexo"], ["agente", "agente_codigo"], ["fecha", "fecha"], ["duracion", "duracion"], ["timbrado", "timbrado"], ["intento", "intento"], ["bloqueo", "bloqueo"], ["uniqueid", "uniqueid"], ["codigo isup", "codigo_isup"], ["definicion isup", "definicion_isup"], ["doc", "documento"], ["cliente", null], ["idtelefono", "id_telefono"], ["campana_id", "campana_id"]]', '%Y-%m-%d %H:%i:%s', 'SEGUNDOS', '2026-09-07', NULL, 'Fila vacía antes de la cabecera; lista 3432 de Cartera_A (E5)'),
  (4, 1, 'IVR', 'IVR_PIVR2_DMY', 'CSV', 0, ',', '2a83dd7145687330b56cb0c4469cbbd93b522b61c38593a883086e5f8ae6f88b', '[["id-campana", "id_campana_ivr"], ["nombre campana", "nombre_campana"], ["numero marcado", "numero_marcado"], ["digito marcado", "digito_marcado"], ["codigo cliente", "codigo_cliente"], ["nombre cliente", "nombre_cliente"], ["campo 1", "campo_1"], ["campo 2", "campo_2"], ["segundos hablados", "segundos_hablados"], ["estado", "estado"], ["codigo isdn", "codigo_isdn"], ["destino", "destino"], ["fecha de inicio", "fecha_inicio"], ["hora de inicio", "hora_inicio"], ["codigo-identificador", "codigo_identificador"]]', '%d/%m/%Y %H:%i:%s', 'H:MM:SS', '2026-08-01', NULL, 'Cartera_A: d/mm/aaaa en un archivo; STR_TO_DATE lo lee igual'),
  (6, 3, 'SMS', 'SMS_PROVEEDOR_TEL_XLSX', 'XLSX', 0, NULL, '37251bdcd23eb07bf28fe148142f0271f0bfdd17561214ceb0dd59b6adc84ef8', '[["id", "id_campana_sms"], ["celular", "celular"], ["mensaje", null], ["fecha de envio", "fecha_envio"], ["dni", "dni"], ["estado", "estado"], ["salida", "salida"], ["usuario", "usuario"]]', '%d/%m/%y', NULL, '2026-09-04', NULL, 'La columna ''mensaje'' no se guarda (J6)'),
  (7, 7, 'CDR', 'CDR_12_COLUMNAS', 'XLSX', 0, NULL, '1ddcfa267862dfbbc25b3951048249af101656ab144123f07d4ae8958641e409', '[["destino", "destino"], ["prefijo", "prefijo"], ["tipo", "tipo"], ["resultado", "resultado"], ["numero", "numero"], ["segundos", "segundos"], ["minutos", "minutos"], ["tarifa", "tarifa"], ["total", "total"], ["fecha", "fecha"], ["horainicio", "hora_inicio"], ["horafin", "hora_fin"]]', '%Y-%m-%d %H:%i:%s', 'SEGUNDOS', '2025-02-01', NULL, '15 de los 20 archivos (E23)'),
  (8, 7, 'CDR', 'CDR_11_SIN_FECHA', 'XLSX', 0, NULL, '756e3c0a4eafb26f51c6c3af7e71fe9dd441310d6ec756999771122748808fe7', '[["destino", "destino"], ["prefijo", "prefijo"], ["tipo", "tipo"], ["resultado", "resultado"], ["numero", "numero"], ["segundos", "segundos"], ["minutos", "minutos"], ["tarifa", "tarifa"], ["total", "total"], ["horainicio", "hora_inicio"], ["horafin", "hora_fin"]]', '%Y-%m-%d %H:%i:%s', 'SEGUNDOS', '2025-06-01', '2025-08-31', 'Jun, jul y ago-25: sin columna Fecha (E23)'),
  (9, 7, 'CDR', 'CDR_13_ABR25', 'XLSX', 0, NULL, '525ce46009989a24264caccbaffddf5d3e980931bf6f5868f40fa249eb3c8b08', '[["cliente", "extras"], ["destino", "destino"], ["segundos", "segundos"], ["minutos", "minutos"], ["tarifa", "tarifa"], ["total", "total"], ["fecha", "fecha"], ["número de destino", "numero"], ["prefijo", "prefijo"], ["tipo", "tipo"], ["resultado", "resultado"], ["inicio de llamada", "hora_inicio"], ["fin de llamada", "hora_fin"]]', '%H:%i:%s', 'SEGUNDOS', '2025-04-01', '2025-04-30', 'Abr-25: nombres largos y hora sin fecha (se arma con ''fecha'')'),
  (10, 7, 'CDR', 'CDR_12_HORA_SOLA', 'XLSX', 0, NULL, '1ddcfa267862dfbbc25b3951048249af101656ab144123f07d4ae8958641e409', '[["destino", "destino"], ["prefijo", "prefijo"], ["tipo", "tipo"], ["resultado", "resultado"], ["numero", "numero"], ["segundos", "segundos"], ["minutos", "minutos"], ["tarifa", "tarifa"], ["total", "total"], ["fecha", "fecha"], ["horainicio", "hora_inicio"], ["horafin", "hora_fin"]]', '%H:%i:%s', 'SEGUNDOS', '2025-01-01', '2025-01-31', 'Ene-25: misma cabecera que CDR_12_COLUMNAS, pero horainicio trae solo la hora; la fecha sale de ''fecha'' (E23)');
-- Reglas v1 (P2): la primera que calza por prioridad; vacío = cualquiera. Pendientes de aprobación de Analista.
INSERT INTO map_tipif_ht (version, canal, proveedor_id, estado_crudo, causa_q850, digito, intento_cero, prioridad, codigo_ht, vigente_desde, comentario) VALUES
  (1, 'PREDICTIVO', NULL, NULL, NULL, NULL, 1, 10, 4901, '2026-09-01', 'Intento 0: cargado y nunca marcado (incluye las «Abandonada» con intento 0, que se marcan como anomalía)'),
  (1, 'PREDICTIVO', NULL, 'Contestada', NULL, NULL, NULL, 20, 4101, '2026-09-01', 'Habló con un asesor'),
  (1, 'PREDICTIVO', NULL, 'Abandonada', NULL, NULL, NULL, 30, 4103, '2026-09-01', 'Contestó y no había asesor'),
  (1, 'PREDICTIVO', NULL, 'Buzon de Voz', NULL, NULL, NULL, 40, 4211, '2026-09-01', 'Buzón o contestadora'),
  (1, 'PREDICTIVO', NULL, 'No Responde', NULL, NULL, NULL, 50, 4301, '2026-09-01', 'Timbró (timbrado mediano de 13 s)'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 19, NULL, NULL, 60, 4301, '2026-09-01', 'Q.850 19: timbró sin respuesta'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 17, NULL, NULL, 61, 4302, '2026-09-01', 'Q.850 17: ocupado'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 18, NULL, NULL, 62, 4303, '2026-09-01', 'Q.850 18: no responde'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 21, NULL, NULL, 63, 4401, '2026-09-01', 'Q.850 21: rechazada'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 38, NULL, NULL, 64, 4402, '2026-09-01', 'Q.850 38: falla de red'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 1, NULL, NULL, 65, 4501, '2026-09-01', 'Q.850 1: no asignado'),
  (1, 'PREDICTIVO', NULL, 'Llamada Fallida', 22, NULL, NULL, 66, 4501, '2026-09-01', 'Q.850 22: número cambiado'),
  (1, 'PREDICTIVO', NULL, '', NULL, NULL, 0, 90, 4902, '2026-09-01', 'Marcado sin estado'),
  (1, 'PREDICTIVO', NULL, NULL, NULL, NULL, NULL, 999, 4999, '2026-09-01', 'Red de seguridad: debe quedar en 0'),
  (1, 'IVR', NULL, 'Llamada contestada', NULL, '1', NULL, 10, 4102, '2026-09-01', 'Marcó 1: pidió asesor'),
  (1, 'IVR', NULL, 'Llamada contestada', NULL, 'N', NULL, 20, 4202, '2026-09-01', 'Vacío = no marcó (nota del proveedor)'),
  (1, 'IVR', NULL, 'Llamada contestada', NULL, '-1', NULL, 30, 4203, '2026-09-01', '−1 = el cliente cortó (nota del proveedor)'),
  (1, 'IVR', NULL, 'Llamada contestada', NULL, NULL, NULL, 40, 4201, '2026-09-01', 'Otra tecla (0, 2–9)'),
  (1, 'IVR', NULL, 'Revisar numero', 19, NULL, NULL, 50, 4301, '2026-09-01', 'Q.850 19: timbró (37% de «Revisar numero», E12)'),
  (1, 'IVR', NULL, 'Revisar numero', 17, NULL, NULL, 51, 4302, '2026-09-01', 'Q.850 17'),
  (1, 'IVR', NULL, 'Revisar numero', 18, NULL, NULL, 52, 4303, '2026-09-01', 'Q.850 18'),
  (1, 'IVR', NULL, 'Revisar numero', 21, NULL, NULL, 53, 4401, '2026-09-01', 'Q.850 21'),
  (1, 'IVR', NULL, 'Revisar numero', 38, NULL, NULL, 54, 4402, '2026-09-01', 'Q.850 38'),
  (1, 'IVR', NULL, 'Revisar numero', 1, NULL, NULL, 55, 4501, '2026-09-01', 'Q.850 1'),
  (1, 'IVR', NULL, 'Revisar numero', 22, NULL, NULL, 56, 4501, '2026-09-01', 'Q.850 22'),
  (1, 'IVR', NULL, NULL, NULL, NULL, NULL, 999, 4999, '2026-09-01', 'Red de seguridad: debe quedar en 0'),
  (1, 'SMS', NULL, 'enviado', NULL, NULL, NULL, 10, 4601, '2026-09-01', 'Hoy el 100% (E13)'),
  (1, 'SMS', 6, 'Entregado a la red', NULL, NULL, NULL, 20, 4602, '2026-09-01', 'Acuse de PROVEEDOR_CORREO (D19): es la red, no el teléfono'),
  (1, 'SMS', NULL, NULL, NULL, NULL, NULL, 999, 4999, '2026-09-01', 'Red de seguridad: debe quedar en 0');

-- Regla del nivel unificado para el catálogo del CRM (6.5). Se aplica después de cada copia de `resultado`.
UPDATE crm_resultado r SET r.nivel = CASE
    WHEN r.instancia <> 1 OR r.codigo NOT BETWEEN '0001' AND '1199' THEN NULL   -- solo cobranza (0001, 11xx)
    WHEN r.codigo BETWEEN '1111' AND '1116' THEN 'N1'                       -- PP del Power BI
    WHEN r.codigo BETWEEN '1117' AND '1124' THEN 'N2'                       -- resto del CD del Power BI
    WHEN r.contactabilidad = 'Sin Gestión' OR r.tipogestion_id = 9 THEN 'N9' -- 1162; la búsqueda no es contacto
    WHEN r.contactabilidad = 'Contacto Directo'
         AND r.tipogestion_id IN (1,2,3,10,13,14,15) THEN 'N2'              -- filas antiguas: 1150 «Compromiso incumplido»
    WHEN r.contactabilidad = 'Contacto Indirecto' THEN 'N3'
    WHEN r.codigo IN ('1142','1148','1149') THEN 'N4'                       -- el titular escribió o respondió
    WHEN r.codigo IN ('1131','1151','1157') THEN 'N5'                       -- contestan sin identificarse; IVR contestado (J12)
    WHEN r.codigo IN ('1132','1158') THEN 'N6'                              -- timbra · buzón
    WHEN r.contactabilidad = 'Sin Contacto' THEN 'N7'
    ELSE 'N8'                                                               -- 1130, 1143, 1144, 1147, 1152–1156
  END;
