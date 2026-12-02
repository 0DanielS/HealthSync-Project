"""Carga de configuración desde variables de entorno."""
import json
import logging
import os
import secrets
import time
from datetime import timedelta
from pathlib import Path

RAIZ_CASOS = Path(__file__).resolve().parents[2] / "casos"
# Valor público del repositorio: aceptarlo permitiría falsificar cookies de sesión.
SECRET_KEY_PUBLICA = "plantilla-secreta"
MIN_SECRET_KEY = 32

log = logging.getLogger(__name__)


def cargar_secret_key() -> str:
    """Clave de firma de la sesión: la de SECRET_KEY si es fuerte; si no, una generada y persistida.

    No se aborta el arranque con la clave vacía (la app debe levantar con el archivo de variables de
    ejemplo), pero nunca se usa el valor público. El archivo vive en el volumen compartido para que
    backend, seed y los workers de gunicorn usen la misma clave y las sesiones sobrevivan a un reinicio.
    """
    clave = os.environ.get("SECRET_KEY", "").strip()
    if len(clave) >= MIN_SECRET_KEY and clave != SECRET_KEY_PUBLICA:
        return clave
    ruta = Path(os.environ.get("SECRET_KEY_FILE", "/data/secret_key"))
    ruta.parent.mkdir(parents=True, exist_ok=True)
    try:
        # O_EXCL: si dos procesos arrancan a la vez, solo uno crea el archivo.
        descriptor = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            archivo.write(secrets.token_hex(32))
    # El otro proceso puede haber creado el archivo sin terminar de escribirlo: se espera un poco.
    for _ in range(50):
        contenido = ruta.read_text(encoding="utf-8").strip()
        if len(contenido) >= MIN_SECRET_KEY:
            break
        time.sleep(0.1)
    else:
        raise RuntimeError(f"El archivo de clave {ruta} está incompleto.")
    log.warning("SECRET_KEY no definida o débil: se usa una clave generada guardada en %s", ruta)
    return contenido


def cargar_caso() -> dict:
    """Lee casos/<caso>/caso.json: roles, cuentas de prueba y API externa."""
    caso = os.environ.get("CASO", "healthsync").lower()
    with open(RAIZ_CASOS / caso / "caso.json", encoding="utf-8") as archivo:
        datos = json.load(archivo)
    datos["clave"] = caso
    return datos


def parametros_db() -> dict:
    return {
        "host": os.environ.get("DB_HOST", "db"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "user": os.environ.get("DB_USER", "root"),
        "password": os.environ.get("MYSQL_ROOT_PASSWORD", "root"),
        "database": os.environ.get("MYSQL_DATABASE", "app"),
        "connection_timeout": 5,
        # Los TIMESTAMP se leen en UTC sin depender de la zona del servidor MySQL.
        "time_zone": "+00:00",
    }


def cargar_configuracion() -> dict:
    caso = cargar_caso()
    url_externa = os.environ.get("EXTERNAL_API_BASE_URL", "").strip() or caso["api_externa"]["url_simulador"]
    return {
        "SECRET_KEY": cargar_secret_key(),
        "SESSION_COOKIE_NAME": "sesion",
        # HttpOnly: un XSS no puede leer la cookie; Lax frena CSRF entre sitios.
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
        # Lista blanca de orígenes para CORS; vacía por defecto (solo el servidor de desarrollo de Vite la necesita).
        "CORS_ORIGINS": [
            o.strip()
            for o in os.environ.get("CORS_ORIGINS", "").split(",")
            if o.strip()
        ],
        "UPLOAD_DIR": Path(os.environ.get("UPLOAD_DIR", "/data/tarjetas")),
        # 3 MB: margen para el multipart de un archivo de 2 MB.
        "MAX_CONTENT_LENGTH": 3 * 1024 * 1024,
        "CASO": caso,
        "DB": parametros_db(),
        "WORKER_TOKEN": os.environ.get("WORKER_TOKEN", "worker-token"),
        "SMTP_HOST": os.environ.get("SMTP_HOST", "mailpit"),
        "SMTP_PORT": int(os.environ.get("SMTP_PORT", "1025")),
        "MAIL_FROM": os.environ.get("MAIL_FROM", f"no-responder@{caso['clave']}.test"),
        "EXTERNAL_API_BASE_URL": url_externa.rstrip("/"),
        "EXTERNAL_API_KEY": os.environ.get("EXTERNAL_API_KEY", ""),
    }
