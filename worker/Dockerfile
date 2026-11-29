FROM debian:trixie-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ make libcurl4-openssl-dev ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY Makefile ./
COPY src ./src
RUN make && make test
# Sin privilegios: el robot solo habla HTTP con el backend.
RUN useradd --uid 10003 --no-create-home --shell /usr/sbin/nologin robot
USER robot
CMD ["/src/robot"]
