FROM python:3.13-slim
WORKDIR /
COPY requirements.txt /tmp/requirements.txt
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r /tmp/requirements.txt
RUN useradd --uid 10004 --no-create-home --shell /usr/sbin/nologin pruebas
USER pruebas
# El contenedor es de un solo uso: no hay un servicio que vigilar.
HEALTHCHECK NONE
# Las pruebas se montan como volumen (./tests:/tests) desde Compose.
CMD ["pytest", "-q", "tests"]
