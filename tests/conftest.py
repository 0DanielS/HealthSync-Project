"""Ayudas compartidas de las pruebas de integración (corren dentro de la red de Compose)."""
import base64
import os
import time
from typing import Callable
from uuid import uuid4

import requests

# Acceso público, pasando por nginx.
API = os.environ.get("API_URL", "http://web/api")
# Acceso directo al backend: solo para /internal, que nginx no expone.
BACKEND = os.environ.get("BACKEND_URL", "http://backend:8000/api")
MAILPIT = "http://mailpit:8025/api/v1"

SEED_PASSWORD = os.environ.get("SEED_PASSWORD")

# Sin timeout una prueba puede colgarse indefinidamente si el servicio no responde.
TIMEOUT = 10


def correo_unico(prefijo: str) -> str:
    """Correo irrepetible para que las pruebas no choquen entre sí."""
    return f"{prefijo}-{uuid4().hex[:8]}@pruebas.test"


def datos_paciente(email: str) -> dict:
    """Cuerpo válido de registro público de un paciente."""
    return {
        "nombre": "Paciente de Prueba",
        "email": email,
        "password": "Segura123",
        "rol": "paciente",
        "fecha_nacimiento": "1990-05-10",
    }


# PNG válido de 1x1 píxel: pasa la verificación de magic bytes del backend.
PNG_MINIMO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def registrar_profesional(email: str, *, con_foto: bool = True, **extra) -> requests.Response:
    """Registro multipart de un profesional; `extra` sobrescribe cualquier campo del formulario."""
    campos = {
        "nombre": "Profesional de Prueba",
        "email": email,
        "password": "Segura123",
        "rol": "profesional",
        "fecha_nacimiento": "1980-01-01",
        "numero_tarjeta": "TP-1234",
        "especialidad": "Cardiología",
        **extra,
    }
    archivos = {"foto_tarjeta": ("tarjeta.png", PNG_MINIMO, "image/png")} if con_foto else None
    return requests.post(f"{API}/auth/registro", data=campos, files=archivos, timeout=TIMEOUT)


def sesion() -> requests.Session:
    return requests.Session()


def ingresar(email: str, password: str) -> requests.Session:
    s = sesion()
    r = s.post(f"{API}/auth/ingresar", json={"email": email, "password": password}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    return s


def sesion_admin() -> requests.Session:
    return ingresar(os.environ["ADMIN_EMAIL"], os.environ["ADMIN_PASSWORD"])


def interno(metodo: str, ruta: str, **kw) -> requests.Response:
    """Llama a /internal con el token del robot, directo al backend."""
    headers = dict(kw.pop("headers", None) or {})
    headers["X-Internal-Token"] = os.environ["WORKER_TOKEN"]
    return requests.request(metodo, f"{BACKEND}{ruta}", headers=headers, timeout=TIMEOUT, **kw)


def correos_para(email: str) -> list[dict]:
    r = requests.get(f"{MAILPIT}/search", params={"query": f"to:{email}"}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json().get("messages", [])


def esperar(condicion: Callable[[], bool], segundos: float) -> bool:
    """Sondea cada 0.5 s hasta que la condición sea verdadera o se agote el tiempo."""
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.5)
    return bool(condicion())


def fondear(email_destino: str, monto: int) -> None:
    """Da créditos a una cuenta de prueba transfiriéndolos desde paciente2 (no hay API de carga)."""
    origen = ingresar("paciente2@healthsync.test", SEED_PASSWORD)
    r = origen.post(
        f"{API}/creditos/transferir", json={"email_destino": email_destino, "monto": monto}, timeout=TIMEOUT
    )
    assert r.status_code == 200, r.text
