"""Carga de configuración desde variables de entorno."""
import json
import os
from datetime import timedelta
from pathlib import Path

RAIZ_CASOS = Path(__file__).resolve().parents[2] / "casos"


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
        "SECRET_KEY": os.environ.get("SECRET_KEY", "plantilla-secreta"),
        "SESSION_COOKIE_NAME": "sesion",
        # HttpOnly: un XSS no puede leer la cookie; Lax frena CSRF entre sitios.
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
        # Lista blanca de orígenes para CORS.
        "CORS_ORIGINS": [
            o.strip()
            for o in os.environ.get("CORS_ORIGINS", "http://127.0.0.1:5173").split(",")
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
