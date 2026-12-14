"""Carga de configuración desde variables de entorno."""
import json
import logging
import os
import secrets
import time
from datetime import timedelta
from pathlib import Path

RAIZ_CASOS = Path(__file__).resolve().parents[2] / "casos"
# Valores que estuvieron publicados en el repositorio o en la plantilla del curso: nunca se
# aceptan como secreto, porque cualquiera que lea el código los conoce.
VALORES_PUBLICOS = frozenset(
    {"root", "admin", "admin123", "prueba123", "worker-token", "plantilla-secreta", "password", "changeme", "secret"}
)
MIN_SECRET_KEY = 32
AYUDA_ENV = "Genere el archivo .env con: python3 scripts/configurar.py"

log = logging.getLogger(__name__)


class ConfiguracionInsegura(RuntimeError):
    """Falta un secreto o tiene un valor débil o público: la aplicación no debe arrancar."""


def secreto(nombre: str, *, minimo: int) -> str:
    """Lee un secreto obligatorio del entorno. Sin valor por defecto: se falla cerrado."""
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        raise ConfiguracionInsegura(f"Falta la variable {nombre}. {AYUDA_ENV}")
    if valor.lower() in VALORES_PUBLICOS or len(valor) < minimo:
        raise ConfiguracionInsegura(
            f"La variable {nombre} es un valor público o tiene menos de {minimo} caracteres. {AYUDA_ENV}"
        )
    return valor


def cargar_secret_key() -> str:
    """Clave de firma de la sesión: la de SECRET_KEY si es fuerte; si no, una generada y persistida.

    No se aborta el arranque con la clave vacía (la app debe levantar con el archivo de variables de
    ejemplo), pero nunca se usa el valor público. El archivo vive en el volumen compartido para que
    backend, seed y los workers de gunicorn usen la misma clave y las sesiones sobrevivan a un reinicio.
    """
    clave = os.environ.get("SECRET_KEY", "").strip()
    if len(clave) >= MIN_SECRET_KEY and clave.lower() not in VALORES_PUBLICOS:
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
    log.warning("Clave de firma de sesiones no definida o débil: se usa una generada en %s", ruta)
    return contenido


def cargar_caso() -> dict:
    """Lee casos/<caso>/caso.json: roles, cuentas de prueba y API externa."""
    caso = os.environ.get("CASO", "healthsync").lower()
    with open(RAIZ_CASOS / caso / "caso.json", encoding="utf-8") as archivo:
        datos = json.load(archivo)
    datos["clave"] = caso
    return datos


def parametros_db() -> dict:
    """Conexión con la cuenta de aplicación (solo SELECT, INSERT, UPDATE y DELETE sobre su base).

    La crea database/init/03-usuario-app.sh. La cuenta root de MySQL queda para administración
    y su contraseña no llega al contenedor del backend.
    """
    usuario = os.environ.get("DB_USER", "").strip()
    if not usuario or usuario.lower() == "root":
        raise ConfiguracionInsegura(f"DB_USER debe ser la cuenta de aplicación, no root. {AYUDA_ENV}")
    return {
        "host": os.environ.get("DB_HOST", "db"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "user": usuario,
        "password": secreto("DB_PASSWORD", minimo=16),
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
        # Secure: el navegador solo envía la cookie por HTTPS. Solo se apaga a mano (COOKIE_SECURE=false).
        "SESSION_COOKIE_SECURE": os.environ.get("COOKIE_SECURE", "true").strip().lower() != "false",
        # Origen público de la aplicación: valida el Origin de las escrituras y arma los enlaces de correo.
        "URL_PUBLICA": os.environ.get("URL_PUBLICA", "https://127.0.0.1:8443").strip().rstrip("/"),
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
        # Una sesión sin actividad durante este tiempo deja de valer aunque no haya vencido.
        "SESION_INACTIVIDAD": timedelta(minutes=int(os.environ.get("SESION_INACTIVIDAD_MINUTOS", "15"))),
        # Lista blanca de orígenes para CORS; vacía por defecto (solo el servidor de desarrollo de Vite la necesita).
        # Fuerza bruta: intentos por cuenta y fallos por IP dentro de la misma ventana.
        "LOGIN_MAX_INTENTOS": int(os.environ.get("LOGIN_MAX_INTENTOS", "5")),
        "LOGIN_MAX_FALLOS_IP": int(os.environ.get("LOGIN_MAX_FALLOS_IP", "50")),
        "LOGIN_VENTANA_SEGUNDOS": 60 * int(os.environ.get("LOGIN_VENTANA_MINUTOS", "30")),
        # Altas por IP y por hora: frena las cuentas desechables en serie.
        "REGISTRO_MAX_POR_HORA": int(os.environ.get("LIMITE_REGISTROS_POR_HORA", "10")),
        "VERIFICACION_HORAS": 24,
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
        "WORKER_TOKEN": secreto("WORKER_TOKEN", minimo=32),
        "SMTP_HOST": os.environ.get("SMTP_HOST", "mailpit"),
        "SMTP_PORT": int(os.environ.get("SMTP_PORT", "1025")),
        "MAIL_FROM": os.environ.get("MAIL_FROM", f"no-responder@{caso['clave']}.test"),
        "EXTERNAL_API_BASE_URL": url_externa.rstrip("/"),
        "EXTERNAL_API_KEY": os.environ.get("EXTERNAL_API_KEY", ""),
    }
