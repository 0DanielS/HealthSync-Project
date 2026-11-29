-- Módulos de HealthSync (spec §7).
-- Decisiones de esquema:
--  * Todas las FK hacia cuentas usan ON DELETE CASCADE (los datos hijos no
--    tienen sentido sin su dueño), salvo las que son referencias históricas
--    (referido_por, contraparte_id, cita_id, franja_id), que usan SET NULL.
--  * Los enums se declaran como ENUM de MySQL (equivalen a un CHECK de valores)
--    y las reglas numéricas con CHECK explícito.
--  * saldo y puntos son INT con signo + CHECK (>= 0): con UNSIGNED, restar un
--    monto mayor al saldo da error de rango en lugar de una comparación limpia.
--  * Los instantes (medido_en, inicio, fin) son DATETIME en UTC.

ALTER TABLE cuentas ADD COLUMN fecha_nacimiento DATE NULL;

ALTER TABLE cuentas
    ADD COLUMN codigo_referido      VARCHAR(12)     NULL,
    ADD COLUMN referido_por         BIGINT UNSIGNED NULL,
    ADD COLUMN referido_acreditado  BOOLEAN         NOT NULL DEFAULT FALSE,
    ADD COLUMN puntos               INT             NOT NULL DEFAULT 0,
    ADD COLUMN premium_hasta        DATE            NULL,
    ADD COLUMN saldo                INT             NOT NULL DEFAULT 0,
    ADD CONSTRAINT uq_cuentas_codigo_referido UNIQUE (codigo_referido),
    ADD CONSTRAINT fk_cuentas_referido_por FOREIGN KEY (referido_por)
        REFERENCES cuentas (id) ON DELETE SET NULL,
    ADD CONSTRAINT ck_cuentas_puntos CHECK (puntos >= 0),
    ADD CONSTRAINT ck_cuentas_saldo CHECK (saldo >= 0);

-- Datos de verificación profesional. foto_tarjeta guarda solo el nombre UUID
-- del archivo (almacenado fuera del web root) o NULL.
CREATE TABLE perfiles_profesionales (
    cuenta_id       BIGINT UNSIGNED PRIMARY KEY,
    numero_tarjeta  VARCHAR(50)  NULL,
    especialidad    VARCHAR(120) NULL,
    foto_tarjeta    VARCHAR(80)  NULL,
    tarifa          INT          NOT NULL DEFAULT 20,
    motivo_rechazo  VARCHAR(255) NULL,
    creado_en       TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_perfiles_cuenta FOREIGN KEY (cuenta_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    CONSTRAINT ck_perfiles_tarifa CHECK (tarifa BETWEEN 1 AND 500)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Un paciente tiene como máximo un dispositivo vinculado (UNIQUE paciente_id).
CREATE TABLE dispositivos (
    id                     BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id            BIGINT UNSIGNED NOT NULL,
    proveedor              VARCHAR(50)     NOT NULL,
    identificador          VARCHAR(100)    NOT NULL,
    vinculado_en           DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ultima_sincronizacion  DATETIME        NULL,
    creado_en              TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en         TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_dispositivos_paciente UNIQUE (paciente_id),
    CONSTRAINT fk_dispositivos_paciente FOREIGN KEY (paciente_id)
        REFERENCES cuentas (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- uq (paciente_id, origen_id) hace idempotente la sincronización;
-- ix (paciente_id, tipo, medido_en) sirve las consultas por tipo y rango.
CREATE TABLE metricas (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id     BIGINT UNSIGNED NOT NULL,
    tipo            ENUM('heart-rate', 'step-count', 'oxygen-saturation', 'sleep-duration') NOT NULL,
    valor           DECIMAL(8,2)    NOT NULL,
    unidad          VARCHAR(20)     NOT NULL,
    medido_en       DATETIME        NOT NULL,
    origen_id       VARCHAR(64)     NOT NULL,
    creado_en       TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_metricas_paciente_origen UNIQUE (paciente_id, origen_id),
    INDEX ix_metricas_paciente_tipo_fecha (paciente_id, tipo, medido_en),
    CONSTRAINT fk_metricas_paciente FOREIGN KEY (paciente_id)
        REFERENCES cuentas (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE franjas (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    profesional_id  BIGINT UNSIGNED NOT NULL,
    inicio          DATETIME        NOT NULL,
    fin             DATETIME        NOT NULL,
    estado          ENUM('libre', 'reservada') NOT NULL DEFAULT 'libre',
    creado_en       TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_franjas_profesional_inicio UNIQUE (profesional_id, inicio),
    CONSTRAINT fk_franjas_profesional FOREIGN KEY (profesional_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    CONSTRAINT ck_franjas_rango CHECK (fin > inicio)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- La cita copia inicio_cita/fin_cita de la franja. franja_id es NULL al
-- cancelar (la franja vuelve a libre sin chocar con el UNIQUE y la cita
-- conserva su fecha); UNIQUE permite varios NULL en MySQL.
CREATE TABLE citas (
    id                        BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    franja_id                 BIGINT UNSIGNED NULL,
    paciente_id               BIGINT UNSIGNED NOT NULL,
    profesional_id            BIGINT UNSIGNED NOT NULL,
    inicio_cita               DATETIME        NOT NULL,
    fin_cita                  DATETIME        NOT NULL,
    costo                     INT             NOT NULL,
    estado                    ENUM('confirmada', 'completada', 'cancelada') NOT NULL DEFAULT 'confirmada',
    consentimiento_metricas   BOOLEAN         NOT NULL DEFAULT FALSE,
    diagnostico               VARCHAR(255)    NULL,
    notas                     TEXT            NULL,
    creado_en                 TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en            TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_citas_franja UNIQUE (franja_id),
    CONSTRAINT fk_citas_franja FOREIGN KEY (franja_id)
        REFERENCES franjas (id) ON DELETE SET NULL,
    CONSTRAINT fk_citas_paciente FOREIGN KEY (paciente_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    CONSTRAINT fk_citas_profesional FOREIGN KEY (profesional_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    CONSTRAINT ck_citas_rango CHECK (fin_cita > inicio_cita),
    CONSTRAINT ck_citas_costo CHECK (costo >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- profesional_id es el destinatario opcional de la notificación del disparo.
CREATE TABLE alertas (
    id                      BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    paciente_id             BIGINT UNSIGNED NOT NULL,
    tipo                    ENUM('heart-rate', 'step-count', 'oxygen-saturation', 'sleep-duration') NOT NULL,
    operador                ENUM('mayor', 'menor') NOT NULL,
    umbral                  DECIMAL(8,2)    NOT NULL,
    notificar_profesional   BOOLEAN         NOT NULL DEFAULT FALSE,
    profesional_id          BIGINT UNSIGNED NULL,
    activa                  BOOLEAN         NOT NULL DEFAULT TRUE,
    creado_en               TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en          TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_alertas_paciente FOREIGN KEY (paciente_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    CONSTRAINT fk_alertas_profesional FOREIGN KEY (profesional_id)
        REFERENCES cuentas (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- uq (alerta_id, metrica_id): una métrica dispara una alerta una sola vez.
CREATE TABLE alertas_disparadas (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    alerta_id       BIGINT UNSIGNED NOT NULL,
    metrica_id      BIGINT UNSIGNED NOT NULL,
    disparada_en    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    creado_en       TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_alertas_disparadas UNIQUE (alerta_id, metrica_id),
    CONSTRAINT fk_disparadas_alerta FOREIGN KEY (alerta_id)
        REFERENCES alertas (id) ON DELETE CASCADE,
    CONSTRAINT fk_disparadas_metrica FOREIGN KEY (metrica_id)
        REFERENCES metricas (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Libro de movimientos de créditos. monto lleva signo. contraparte_id y
-- cita_id son referencias históricas: SET NULL conserva el movimiento.
-- ix (cuenta_id, creado_en) sirve el historial y cubre la FK cuenta_id.
CREATE TABLE movimientos (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    cuenta_id       BIGINT UNSIGNED NOT NULL,
    tipo            ENUM('semilla', 'consulta', 'reembolso', 'transferencia_enviada', 'transferencia_recibida') NOT NULL,
    monto           INT             NOT NULL,
    contraparte_id  BIGINT UNSIGNED NULL,
    cita_id         BIGINT UNSIGNED NULL,
    creado_en       TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en  TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX ix_movimientos_cuenta_fecha (cuenta_id, creado_en),
    CONSTRAINT fk_movimientos_cuenta FOREIGN KEY (cuenta_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    CONSTRAINT fk_movimientos_contraparte FOREIGN KEY (contraparte_id)
        REFERENCES cuentas (id) ON DELETE SET NULL,
    CONSTRAINT fk_movimientos_cita FOREIGN KEY (cita_id)
        REFERENCES citas (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
