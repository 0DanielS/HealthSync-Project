"""Registro extendido: profesional con tarjeta, validación de archivos y código de referido."""
from uuid import uuid4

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
    sesion_admin,
)


def test_registro_profesional_con_foto_queda_pendiente():
    e = correo_unico("pro")
    # Menor de edad: el robot de validación no lo aprueba y sigue pendiente.
    r = registrar_profesional(e, fecha_nacimiento="2012-01-01")
    assert r.status_code == 201, r.text
    login = sesion().post(f"{API}/auth/ingresar", json={"email": e, "password": "ClaveSegura123"}, timeout=TIMEOUT)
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
    s = ingresar(e, "ClaveSegura123")
    r = s.get(f"{API}/referidos", timeout=TIMEOUT)
    assert r.status_code == 200 and len(r.json()["codigo"]) == 8


def test_cuerpo_no_objeto_400():
    r = sesion().post(f"{API}/auth/registro", json=[1], timeout=TIMEOUT)
    assert r.status_code == 400 and "error" in r.json()


def test_directorio_muestra_especialidad():
    """Un profesional aprobado aparece en el directorio con su especialidad."""
    nombre = f"Dr Directorio {uuid4().hex[:8]}"
    email = correo_unico("dir")
    assert registrar_profesional(email, nombre=nombre, especialidad="Pediatría", fecha_nacimiento="2012-01-01").status_code == 201
    admin = sesion_admin()
    lista = admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    id_cuenta = next(s["id"] for s in lista if s["email"] == email)
    assert admin.post(f"{API}/admin/solicitudes/{id_cuenta}/aprobar", timeout=TIMEOUT).status_code == 200
    r = requests.get(f"{API}/directorio", params={"q": nombre}, timeout=TIMEOUT).json()["resultados"]
    assert [x["especialidad"] for x in r if x["id"] == id_cuenta] == ["Pediatría"]
