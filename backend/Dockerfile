# Contexto de construcción: raíz del proyecto (ver docker-compose.yml).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Parches de seguridad del sistema publicados después de la imagen base.
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
# pip y setuptools no hacen falta en ejecución y arrastran dependencias propias con CVE.
RUN pip install -r requirements.txt \
    && pip uninstall -y setuptools wheel pip

COPY . .

# Sin privilegios: un fallo en la aplicación no entrega root dentro del contenedor.
# /data pertenece al usuario para que el volumen "archivos" nazca con ese dueño.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data \
    && chown app:app /data
USER app

WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=10 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/salud', timeout=3)"]

CMD ["gunicorn", "-c", "gunicorn.conf.py", "app:create_app()"]
