FROM mysql:8.4
# Parches de seguridad del sistema (openssl, zstd) publicados después de la imagen base.
# Se retiran dos piezas que este servicio no usa y que arrastran CVE: MySQL Shell (con su Python
# empaquetado) y gosu, que solo sirve para bajar privilegios cuando el contenedor arranca como root.
RUN microdnf update -y \
    && microdnf remove -y mysql-shell \
    && microdnf clean all \
    && rm -f /usr/local/bin/gosu

USER mysql

HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=10 \
    CMD mysqladmin ping -h 127.0.0.1 --silent || exit 1
