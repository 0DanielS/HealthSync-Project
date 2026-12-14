#!/bin/sh
# Cuenta de aplicación con privilegios mínimos: solo lee y escribe filas de su base.
# Sin DDL, FILE, SUPER ni SHUTDOWN: una inyección en el backend no puede tocar el esquema
# ni el servidor. Se ejecuta una sola vez, al crear el volumen de la base de datos.
if [ -z "${DB_USER:-}" ] || [ -z "${DB_PASSWORD:-}" ]; then
    echo "[init] Faltan DB_USER o DB_PASSWORD: genere el .env con python3 scripts/configurar.py" >&2
    exit 1
fi
MYSQL_PWD="${MYSQL_ROOT_PASSWORD}" mysql --protocol=socket -uroot <<SQL || exit 1
CREATE USER IF NOT EXISTS '${DB_USER}'@'%' IDENTIFIED BY '${DB_PASSWORD}';
GRANT SELECT, INSERT, UPDATE, DELETE ON \`${MYSQL_DATABASE}\`.* TO '${DB_USER}'@'%';
SQL
echo "[init] Cuenta de aplicación '${DB_USER}' creada con SELECT, INSERT, UPDATE y DELETE."
