# Etapa 1: compilación y pruebas unitarias del robot.
FROM debian:trixie-slim AS construccion
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ make libcurl4-openssl-dev ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY Makefile ./
COPY src ./src
RUN make && make test

# Etapa 2: solo el binario y sus bibliotecas. El compilador y las cabeceras del núcleo
# (linux-libc-dev) no llegan a la imagen final, que así carga muchos menos CVE.
FROM debian:trixie-slim
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libcurl4t64 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=construccion /src/robot /usr/local/bin/robot
# Sin privilegios: el robot solo habla HTTP con el backend.
RUN useradd --uid 10003 --no-create-home --shell /usr/sbin/nologin robot
USER robot
# El robot escribe /tmp/robot.latido al terminar cada ciclo: si deja de hacerlo, está colgado.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["sh", "-c", "test $(( $(date +%s) - $(stat -c %Y /tmp/robot.latido) )) -lt 150"]
CMD ["robot"]
