FROM python:3.13-slim
WORKDIR /
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
# Las pruebas se montan como volumen (./tests:/tests) desde Compose.
CMD ["pytest", "-q", "tests"]
