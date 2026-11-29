"""Autenticación: inyección SQL, hash, lista blanca de roles y validación de entrada."""
from uuid import uuid4

import requests

from conftest import API, SEED_PASSWORD, TIMEOUT, correo_unico, datos_paciente, sesion, sesion_admin


def registrar(email: str, **extra) -> requests.Response:
    return sesion().post(f"{API}/auth/registro", json={**datos_paciente(email), **extra}, timeout=TIMEOUT)


def ingresar_status(email: str, password: str) -> int:
    r = sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": password}, timeout=TIMEOUT)
    return r.status_code


def test_login_sqli_no_entra():
    r = sesion().post(
        f"{API}/auth/ingresar", json={"email": "' OR '1'='1' -- ", "password": "x"}, timeout=TIMEOUT
    )
    assert r.status_code == 401


def test_login_no_devuelve_hash():
    e = correo_unico("p")
    assert registrar(e).status_code == 201
    r = sesion().post(f"{API}/auth/ingresar", json={"email": e, "password": "Segura123"}, timeout=TIMEOUT)
    assert r.status_code == 200 and set(r.json()["usuario"]) == {"id", "nombre", "email", "rol"}


def test_registro_rol_admin_rechazado():
    assert registrar(correo_unico("a"), rol="admin").status_code == 400


def test_password_corta_rechazada():  # menos de 8 caracteres
    assert registrar(correo_unico("c"), password="1234567").status_code == 400


def test_fecha_nacimiento_futura_rechazada():
    assert registrar(correo_unico("f"), fecha_nacimiento="2999-01-01").status_code == 400


def test_email_normalizado():
    sucio = f" Paciente.{uuid4().hex[:8]}@Test.TEST "
    e = sucio.strip().lower()
    assert registrar(sucio).status_code == 201
    assert ingresar_status(e, "Segura123") == 200
    assert registrar(e.upper()).status_code == 409


def test_cuenta_semilla_ingresa_con_hash_nuevo():
    # Comprueba que el seed guarda con hash_password y el login lo verifica.
    assert ingresar_status("paciente1@healthsync.test", SEED_PASSWORD) == 200


def test_sesion_admin_abre_sesion_de_admin():
    r = sesion_admin().get(f"{API}/auth/yo", timeout=TIMEOUT)
    assert r.status_code == 200 and r.json()["usuario"]["rol"] == "admin"


def test_password_con_espacios_se_respeta():
    e = correo_unico("e")
    assert registrar(e, password=" Segura123 ").status_code == 201
    assert ingresar_status(e, " Segura123 ") == 200
    assert ingresar_status(e, "Segura123") == 401
