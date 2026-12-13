-- Controles de seguridad añadidos en la fase 3 (remediación de la auditoría).
-- Como el resto de esta carpeta, solo se ejecuta al crear el volumen de la base de datos.

-- Sesiones del lado del servidor: la cookie firmada lleva un identificador aleatorio y aquí
-- se guarda solo su SHA-256, de modo que una fuga de la tabla no entrega sesiones utilizables.
-- Cerrar sesión borra la fila y la cookie deja de valer aunque alguien la haya copiado.
CREATE TABLE sesiones (
    id_hash     CHAR(64)        PRIMARY KEY,
    cuenta_id   BIGINT UNSIGNED NOT NULL,
    creada_en   DATETIME        NOT NULL,
    ultimo_uso  DATETIME        NOT NULL,
    expira_en   DATETIME        NOT NULL,
    CONSTRAINT fk_sesiones_cuenta FOREIGN KEY (cuenta_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    INDEX ix_sesiones_cuenta (cuenta_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Contadores por ventana fija: intentos de ingreso por cuenta y por IP, y altas por IP.
-- La clave es "<ámbito>:<huella>", de modo que la tabla no guarda correos ni direcciones IP.
CREATE TABLE limites_tasa (
    clave           VARCHAR(80) PRIMARY KEY,
    ventana_inicio  DATETIME    NOT NULL,
    cuenta          INT         NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Verificación del correo: ninguna cuenta pasa a 'activo' (ni acredita puntos a su referidor)
-- hasta que su dueño abre el enlace enviado a ese buzón. Se guarda la huella del token, que es
-- de un solo uso y caduca.
ALTER TABLE cuentas ADD COLUMN email_verificado_en DATETIME NULL;

CREATE TABLE verificaciones_correo (
    token_hash  CHAR(64)        PRIMARY KEY,
    cuenta_id   BIGINT UNSIGNED NOT NULL,
    expira_en   DATETIME        NOT NULL,
    CONSTRAINT fk_verificaciones_cuenta FOREIGN KEY (cuenta_id)
        REFERENCES cuentas (id) ON DELETE CASCADE,
    INDEX ix_verificaciones_cuenta (cuenta_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
