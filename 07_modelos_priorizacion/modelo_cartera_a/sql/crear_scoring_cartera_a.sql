-- Tabla de puntajes del modelo de recaudo de Cartera_A (cartera 57) · ANALISIS-010
-- NO SE EJECUTA SIN LA AUTORIZACIÓN DE Analista: crear una tabla es escribir en la base. Analista indica en qué base va.
-- El proceso solo AGREGA filas (una por cliente y noche); nunca borra ni actualiza.
CREATE TABLE IF NOT EXISTS scoring_cod_ax (
    fecha_corte        DATETIME     NOT NULL,
    campana_id         INT          NOT NULL,
    deudor_id          INT          NOT NULL,
    grupo              VARCHAR(20)  NOT NULL,
    prioridad          VARCHAR(20)  NOT NULL,
    posicion           INT          NULL,
    tipo_puntaje       VARCHAR(20)  NOT NULL,
    puntaje            DOUBLE       NULL,
    probabilidad_pago  DOUBLE       NULL,
    ya_pago_mes        TINYINT      NOT NULL,
    version_codigo     VARCHAR(64)  NOT NULL,
    modelo_sha         CHAR(64)     NULL,
    fecha_registro     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (fecha_corte, campana_id, deudor_id),
    KEY ix_campana_noche_prioridad (campana_id, fecha_corte, prioridad)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
