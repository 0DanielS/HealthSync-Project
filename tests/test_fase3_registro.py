"""V-08 y V-12: verificación del correo, respuesta uniforme del registro y tope de altas por IP."""
import os

import pytest
import requests

from conftest import (
    API,
    TIMEOUT,
    confirmar_correo,
    correo_unico,
    correos_para,
    datos_paciente,
    registrar_profesional,
    sesion,
    sesion_admin,
    token_de_verificacion,
)

LIMITE = int(os.environ.get("LIMITE_REGISTROS_POR_HORA", "10"))


def _registrar(email: str, **extra) -> requests.Response:
    return sesion().post(f"{API}/auth/registro", json={**datos_paciente(email), **extra}, timeout=TIMEOUT)


def _ingresar(email: str, password: str = "ClaveSegura123") -> requests.Response:
    return sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": password}, timeout=TIMEOUT)


def test_cuenta_nueva_no_ingresa_hasta_confirmar_el_correo():
    email = correo_unico("ver")
    assert _registrar(email).status_code == 201
    r = _ingresar(email)
    assert r.status_code == 403 and "confirmar su correo" in r.json()["error"]
    assert confirmar_correo(email)
    assert _ingresar(email).status_code == 200


def test_token_de_verificacion_es_de_un_solo_uso():
    email = correo_unico("uso")
    assert _registrar(email).status_code == 201
    token = token_de_verificacion(email)
    assert requests.post(f"{API}/auth/verificar", json={"token": token}, timeout=TIMEOUT).status_code == 200
    assert requests.post(f"{API}/auth/verificar", json={"token": token}, timeout=TIMEOUT).status_code == 400


def test_token_inventado_400():
    r = requests.post(f"{API}/auth/verificar", json={"token": "no-existe"}, timeout=TIMEOUT)
    assert r.status_code == 400 and "error" in r.json()


def test_registro_no_revela_si_el_correo_ya_existe():
    email = correo_unico("enum")
    primera = _registrar(email)
    assert confirmar_correo(email)
    segunda = _registrar(email, password="OtraClave4567")
    assert (primera.status_code, primera.json()) == (segunda.status_code, segunda.json())
    # La cuenta original no cambió y su dueño recibió el aviso.
    assert _ingresar(email).status_code == 200
    assert _ingresar(email, "OtraClave4567").status_code == 401
    assert any("Intento de registro" in m["Subject"] for m in correos_para(email))


def test_registro_sin_confirmar_se_reemplaza_por_el_nuevo():
    """Quien controla el buzón activa la cuenta con su contraseña, no con la de quien se adelantó."""
    email = correo_unico("adelantado")
    assert _registrar(email, password="ClaveDelAtacante1").status_code == 201
    assert _registrar(email, password="ClaveDelDueno2026").status_code == 201
    assert confirmar_correo(email)
    assert _ingresar(email, "ClaveDelDueno2026").status_code == 200
    assert _ingresar(email, "ClaveDelAtacante1").status_code == 401


def test_profesional_sin_correo_confirmado_no_se_aprueba():
    email = correo_unico("prosin")
    assert registrar_profesional(email, confirmar=False).status_code == 201
    admin = sesion_admin()
    lista = admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    solicitud = next(s for s in lista if s["email"] == email)
    assert solicitud["correo_verificado"] is False
    r = admin.post(f"{API}/admin/solicitudes/{solicitud['id']}/aprobar", timeout=TIMEOUT)
    assert r.status_code == 409 and "confirmado su correo" in r.json()["error"]
    assert confirmar_correo(email)
    assert admin.post(f"{API}/admin/solicitudes/{solicitud['id']}/aprobar", timeout=TIMEOUT).status_code == 200


@pytest.mark.limites
@pytest.mark.skipif(LIMITE > 50, reason="El .env se generó con --pruebas: el tope de altas está desactivado.")
def test_tope_de_altas_por_ip():
    estados = [_registrar(correo_unico("serie")).status_code for _ in range(LIMITE + 3)]
    assert 429 in estados
    assert estados[-1] == 429
