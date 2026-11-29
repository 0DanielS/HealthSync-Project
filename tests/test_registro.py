"""Registro extendido: profesional con tarjeta, validación de archivos y código de referido."""
import pytest
import requests

from conftest import (
    API,
    PNG_MINIMO,
    TIMEOUT,
    correo_unico,
    datos_paciente,
    ingresar,
    registrar_profesional,
    sesion,
)


def test_registro_profesional_con_foto_queda_pendiente():
    e = correo_unico("pro")
    r = registrar_profesional(e)
    assert r.status_code == 201, r.text
    login = sesion().post(f"{API}/auth/ingresar", json={"email": e, "password": "Segura123"}, timeout=TIMEOUT)
    assert login.status_code == 403


def test_registro_profesional_rechaza_archivo_falso():
    r = requests.post(
        f"{API}/auth/registro",
        data={**datos_paciente(correo_unico("f")), "rol": "profesional", "numero_tarjeta": "TP-1234", "especialidad": "X"},
        files={"foto_tarjeta": ("foto.png", b"hola", "image/png")},
        timeout=TIMEOUT,
    )
    assert r.status_code == 400 and "error" in r.json()


def test_registro_profesional_rechaza_archivo_grande():
    grande = PNG_MINIMO + b"\0" * int(3.5 * 1024 * 1024)
    r = requests.post(
        f"{API}/auth/registro",
        data={**datos_paciente(correo_unico("g")), "rol": "profesional", "numero_tarjeta": "TP-1234", "especialidad": "X"},
        files={"foto_tarjeta": ("foto.png", grande, "image/png")},
        timeout=TIMEOUT,
    )
    assert r.status_code == 413 and "error" in r.json()


def test_registro_profesional_tarjeta_invalida():
    assert registrar_profesional(correo_unico("t"), numero_tarjeta="<script>").status_code == 400


def test_registro_profesional_sin_especialidad_400():
    assert registrar_profesional(correo_unico("e"), especialidad="").status_code == 400


def test_registro_profesional_sin_foto_permitido():
    assert registrar_profesional(correo_unico("sf"), con_foto=False).status_code == 201


def test_paciente_activo_tiene_codigo():
    e = correo_unico("pac")
    assert sesion().post(f"{API}/auth/registro", json=datos_paciente(e), timeout=TIMEOUT).status_code == 201
    s = ingresar(e, "Segura123")
    r = s.get(f"{API}/referidos", timeout=TIMEOUT)
    assert r.status_code == 200 and len(r.json()["codigo"]) == 8


def test_cuerpo_no_objeto_400():
    r = sesion().post(f"{API}/auth/registro", json=[1], timeout=TIMEOUT)
    assert r.status_code == 400 and "error" in r.json()


@pytest.mark.skip(reason="se activa en Task 7")
def test_directorio_muestra_especialidad():
    """Requiere aprobar al profesional (Task 7); entonces aparece con su especialidad."""
    raise AssertionError("pendiente")
