#!/bin/sh
# Certificado TLS del servidor. Si el volumen "certificados" ya trae uno (por ejemplo, emitido por
# una autoridad real), se respeta; si no, se genera uno autofirmado válido para el laboratorio local.
set -e
DIR=/etc/nginx/certs
if [ ! -s "$DIR/healthsync.crt" ] || [ ! -s "$DIR/healthsync.key" ]; then
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 365 \
        -keyout "$DIR/healthsync.key" -out "$DIR/healthsync.crt" \
        -subj "/CN=HealthSync local" \
        -addext "subjectAltName=DNS:localhost,DNS:web,IP:127.0.0.1" 2>/dev/null
    chmod 600 "$DIR/healthsync.key"
    echo "[tls] Certificado autofirmado generado en $DIR"
fi
