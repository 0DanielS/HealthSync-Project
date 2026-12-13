FROM mysql:8.4
# Parches de seguridad del sistema (openssl, zstd) publicados después de la imagen base.
RUN microdnf update -y \
    && microdnf clean all
