FROM mysql:8.4
# Parches de seguridad del sistema (openssl, zstd) publicados después de la imagen base.
RUN microdnf update -y \
    && microdnf clean all

# El punto de entrada oficial admite arrancar sin root: no hace falta bajar privilegios con gosu.
USER mysql

HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=10 \
    CMD mysqladmin ping -h 127.0.0.1 --silent || exit 1
