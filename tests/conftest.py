"""Ayudas compartidas de las pruebas de integración (corren dentro de la red de Compose)."""
import base64
import os
import re
import time
from typing import Callable
from uuid import uuid4

import requests

# Acceso público, pasando por nginx.
API = os.environ.get("API_URL", "https://web:8443/api")
# Acceso directo al backend: solo para /internal, que nginx no expone.
BACKEND = os.environ.get("BACKEND_URL", "http://backend:8000/api")
MAILPIT = "http://mailpit:8025/api/v1"
URL_PUBLICA = os.environ.get("URL_PUBLICA", "https://127.0.0.1:8443")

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
        "password": "ClaveSegura123",
        "rol": "paciente",
        "fecha_nacimiento": "1990-05-10",
    }


# PNG válido de 1x1 píxel: pasa la verificación de magic bytes del backend.
PNG_MINIMO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def token_de_verificacion(email: str) -> str | None:
    """Token del enlace de confirmación más reciente que llegó al buzón (Mailpit)."""
    r = requests.get(f"{MAILPIT}/search", params={"query": f"to:{email}"}, timeout=TIMEOUT)
    r.raise_for_status()
    for mensaje in r.json().get("messages", []):
        texto = requests.get(f"{MAILPIT}/message/{mensaje['ID']}", timeout=TIMEOUT).json().get("Text", "")
        hallado = re.search(r"/verificar#token=([A-Za-z0-9_-]+)", texto)
        if hallado:
            return hallado.group(1)
    return None


def confirmar_correo(email: str) -> bool:
    """Hace lo que haría el dueño del buzón: abrir el enlace de confirmación."""
    token = token_de_verificacion(email.strip().lower())
    if token is None:
        return False
    r = requests.post(f"{API}/auth/verificar", json={"token": token}, timeout=TIMEOUT)
    return r.status_code == 200


def registrar_profesional(email: str, *, con_foto: bool = True, confirmar: bool = True, **extra) -> requests.Response:
    """Registro multipart de un profesional; `extra` sobrescribe cualquier campo del formulario.

    Por defecto confirma el correo: la cuenta queda pendiente solo de la aprobación.
    """
    campos = {
        "nombre": "Profesional de Prueba",
        "email": email,
        "password": "ClaveSegura123",
        "rol": "profesional",
        "fecha_nacimiento": "1980-01-01",
        "numero_tarjeta": "TP-1234",
        "especialidad": "Cardiología",
        **extra,
    }
    archivos = {"foto_tarjeta": ("tarjeta.png", PNG_MINIMO, "image/png")} if con_foto else {}
    # Sin foto se manda igual multipart (como FormData del navegador): requests usaría urlencoded
    # si no hubiera archivos, y el backend ya no acepta formularios urlencoded.
    respuesta = requests.post(
        f"{API}/auth/registro",
        files={**{k: (None, v) for k, v in campos.items()}, **archivos},
        timeout=TIMEOUT,
    )
    if confirmar and respuesta.status_code == 201:
        assert confirmar_correo(email), f"No llegó el enlace de confirmación a {email}"
    return respuesta


def sesion() -> requests.Session:
    return requests.Session()


def ingresar(email: str, password: str) -> requests.Session:
    """Abre sesión. Si la cuenta es nueva y aún no confirmó su correo, lo confirma primero."""
    s = sesion()
    r = s.post(f"{API}/auth/ingresar", json={"email": email, "password": password}, timeout=TIMEOUT)
    if r.status_code == 403 and confirmar_correo(email):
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
    """Da créditos a una cuenta de prueba desde `banco@healthsync.test` (cuenta de la semilla con saldo).

    No hay API de carga y los pacientes semilla se agotarían con corridas repetidas.
    """
    origen = ingresar("banco@healthsync.test", SEED_PASSWORD)
    r = origen.post(
        f"{API}/creditos/transferir", json={"email_destino": email_destino, "monto": monto}, timeout=TIMEOUT
    )
    assert r.status_code == 200, r.text


def profesional_activo() -> tuple[str, requests.Session]:
    """Registra un profesional, lo aprueba con el admin y devuelve (email, sesión)."""
    email = correo_unico("prof")
    assert registrar_profesional(email).status_code == 201
    admin = sesion_admin()
    lista = admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    pendiente = next((x for x in lista if x["email"] == email), None)
    if pendiente:  # si no está, el robot de validación ya lo aprobó
        r = admin.post(f"{API}/admin/solicitudes/{pendiente['id']}/aprobar", timeout=TIMEOUT)
        assert r.status_code in (200, 409), r.text  # 409: el robot se adelantó
    return email, ingresar(email, "ClaveSegura123")


def paciente_con_saldo(n: int) -> tuple[str, requests.Session]:
    """Registra un paciente y le transfiere `n` créditos; devuelve (email, sesión)."""
    email = correo_unico("pac")
    assert sesion().post(f"{API}/auth/registro", json=datos_paciente(email), timeout=TIMEOUT).status_code == 201
    assert confirmar_correo(email)
    if n:
        fondear(email, n)
    return email, ingresar(email, "ClaveSegura123")
