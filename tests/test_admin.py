"""Panel de administración y endpoints internos del robot de validación."""
import time
from uuid import uuid4

import pytest
import requests

from conftest import (
    API,
    PNG_MINIMO,
    TIMEOUT,
    correo_unico,
    correos_para,
    datos_paciente,
    esperar,
    ingresar,
    interno,
    registrar_profesional,
    sesion,
    sesion_admin,
)


def _crear_pendiente(**extra) -> tuple[str, int, requests.Session]:
    """Registra un profesional y devuelve (email, id, sesión admin)."""
    email = correo_unico("adm")
    # Menor de edad: el robot de validación nunca lo aprueba y el test controla el estado.
    extra.setdefault("fecha_nacimiento", "2012-01-01")
    assert registrar_profesional(email, **extra).status_code == 201
    admin = sesion_admin()
    lista = admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    fila = next(s for s in lista if s["email"] == email)
    return email, fila["id"], admin


def test_paciente_no_accede_admin():
    e = correo_unico("pac")
    assert sesion().post(f"{API}/auth/registro", json=datos_paciente(e), timeout=TIMEOUT).status_code == 201
    s = ingresar(e, "ClaveSegura123")
    assert s.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).status_code == 403
    assert s.post(f"{API}/admin/solicitudes/1/aprobar", timeout=TIMEOUT).status_code == 403


def test_admin_lista_y_ve_foto():
    email, id_cuenta, admin = _crear_pendiente()
    fila = next(
        s for s in admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"] if s["id"] == id_cuenta
    )
    assert fila["tiene_foto"] is True
    assert fila["numero_tarjeta"] == "TP-1234" and fila["especialidad"] == "Cardiología"
    assert fila["fecha_nacimiento"] == "2012-01-01"
    foto = admin.get(f"{API}/admin/solicitudes/{id_cuenta}/foto", timeout=TIMEOUT)
    assert foto.status_code == 200
    assert foto.headers["Content-Type"].startswith("image/png")
    assert foto.content == PNG_MINIMO


def test_foto_inexistente_404():
    email, id_cuenta, admin = _crear_pendiente()
    sin_foto = correo_unico("sf")
    registrar_profesional(sin_foto, con_foto=False)
    lista = admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    otro = next(s for s in lista if s["email"] == sin_foto)
    assert otro["tiene_foto"] is False
    assert admin.get(f"{API}/admin/solicitudes/{otro['id']}/foto", timeout=TIMEOUT).status_code == 404


def test_admin_aprueba_envia_correo_y_aparece_en_directorio():
    nombre = f"Dra Aprobada {uuid4().hex[:8]}"
    email, id_cuenta, admin = _crear_pendiente(nombre=nombre)
    assert admin.post(f"{API}/admin/solicitudes/{id_cuenta}/aprobar", timeout=TIMEOUT).status_code == 200
    login = sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": "ClaveSegura123"}, timeout=TIMEOUT)
    assert login.status_code == 200
    assert esperar(lambda: any("activ" in m["Subject"].lower() for m in correos_para(email)), 10)
    resultados = requests.get(f"{API}/directorio", params={"q": nombre}, timeout=TIMEOUT).json()["resultados"]
    assert [r["especialidad"] for r in resultados if r["id"] == id_cuenta] == ["Cardiología"]


def test_admin_rechaza_con_motivo():
    email, id_cuenta, admin = _crear_pendiente()
    motivo = f"Tarjeta ilegible {uuid4().hex[:6]}"
    r = admin.post(f"{API}/admin/solicitudes/{id_cuenta}/rechazar", json={"motivo": motivo}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    login = sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": "ClaveSegura123"}, timeout=TIMEOUT)
    assert login.status_code == 403
    assert esperar(lambda: any(motivo in m.get("Snippet", "") for m in correos_para(email)), 10)
    # Ya no es pendiente: no puede rechazarse ni aprobarse.
    assert admin.post(f"{API}/admin/solicitudes/{id_cuenta}/aprobar", timeout=TIMEOUT).status_code == 409


def test_rechazar_sin_motivo_400():
    email, id_cuenta, admin = _crear_pendiente()
    assert admin.post(f"{API}/admin/solicitudes/{id_cuenta}/rechazar", json={}, timeout=TIMEOUT).status_code == 400
    assert (
        admin.post(f"{API}/admin/solicitudes/{id_cuenta}/rechazar", json={"motivo": "x" * 256}, timeout=TIMEOUT).status_code
        == 400
    )


def test_aprobar_dos_veces_409():
    email, id_cuenta, admin = _crear_pendiente()
    assert admin.post(f"{API}/admin/solicitudes/{id_cuenta}/aprobar", timeout=TIMEOUT).status_code == 200
    assert admin.post(f"{API}/admin/solicitudes/{id_cuenta}/aprobar", timeout=TIMEOUT).status_code == 409


def test_aprobar_cuenta_no_profesional_404():
    e = correo_unico("pac")
    assert sesion().post(f"{API}/auth/registro", json=datos_paciente(e), timeout=TIMEOUT).status_code == 201
    id_paciente = ingresar(e, "ClaveSegura123").get(f"{API}/auth/yo", timeout=TIMEOUT).json()["usuario"]["id"]
    admin = sesion_admin()
    for accion, cuerpo in (("aprobar", None), ("rechazar", {"motivo": "x"})):
        r = admin.post(f"{API}/admin/solicitudes/{id_paciente}/{accion}", json=cuerpo, timeout=TIMEOUT)
        assert r.status_code == 404
    assert admin.get(f"{API}/admin/solicitudes/{id_paciente}/foto", timeout=TIMEOUT).status_code == 404
    assert interno("POST", f"/internal/profesionales/{id_paciente}/aprobar").status_code == 409


def test_interno_pendientes_formato():
    email, id_cuenta, _ = _crear_pendiente(especialidad="Pipe|Line")
    r = interno("GET", "/internal/profesionales/pendientes")
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/plain")
    linea = next(l for l in r.text.splitlines() if l.split("|")[0] == str(id_cuenta))
    campos = linea.split("|")
    assert len(campos) == 5
    assert campos[1] == "1" and campos[2] == "TP-1234" and campos[3] == "Pipe Line" and campos[4] == "2012-01-01"


def test_interno_aprueba_y_segunda_vez_409():
    email, id_cuenta, _ = _crear_pendiente()
    assert interno("POST", f"/internal/profesionales/{id_cuenta}/aprobar").text.strip() == "aprobado"
    r = interno("POST", f"/internal/profesionales/{id_cuenta}/aprobar")
    assert r.status_code == 409 and r.text.strip() == "sin cambios"


def test_interno_sin_token_401():
    r = requests.get(f"http://backend:8000/api/internal/profesionales/pendientes", timeout=TIMEOUT)
    assert r.status_code == 401


@pytest.mark.lento
def test_robot_aprueba_profesional_completo():
    """El robot (ciclo de 60 s) aprueba un profesional con foto, tarjeta, especialidad y mayor de edad."""
    email = correo_unico("rob")
    assert registrar_profesional(email).status_code == 201

    def puede_ingresar():
        r = sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": "ClaveSegura123"}, timeout=TIMEOUT)
        return r.status_code == 200

    assert esperar(puede_ingresar, 75)
    assert esperar(lambda: any("activ" in m["Subject"].lower() for m in correos_para(email)), 10)


@pytest.mark.lento
def test_robot_no_aprueba_sin_foto():
    """Sin foto el expediente está incompleto: tras un ciclo completo sigue pendiente."""
    email = correo_unico("rsf")
    assert registrar_profesional(email, con_foto=False).status_code == 201
    time.sleep(75)
    r = sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": "ClaveSegura123"}, timeout=TIMEOUT)
    assert r.status_code == 403
    admin = sesion_admin()
    lista = admin.get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    assert any(s["email"] == email for s in lista)
