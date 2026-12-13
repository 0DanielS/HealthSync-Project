"""Créditos: saldo, historial y transferencias atómicas.

Los créditos de prueba salen de `banco@healthsync.test` vía `fondear`; ninguna prueba depende de saldos de pacientes semilla.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from conftest import API, TIMEOUT, confirmar_correo, correo_unico, datos_paciente, fondear, ingresar, registrar_profesional, sesion


def nuevo_paciente(saldo: int = 0):
    """Paciente activo recién registrado; opcionalmente fondeado desde el banco de pruebas."""
    email = correo_unico("cred")
    r = sesion().post(f"{API}/auth/registro", json=datos_paciente(email), timeout=TIMEOUT)
    assert r.status_code == 201, r.text
    assert confirmar_correo(email)
    if saldo:
        fondear(email, saldo)
    return email, ingresar(email, "ClaveSegura123")


def resumen(s):
    r = s.get(f"{API}/creditos", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    return r.json()


def transferir(s, email, monto):
    return s.post(f"{API}/creditos/transferir", json={"email_destino": email, "monto": monto}, timeout=TIMEOUT)


def test_requiere_login():
    assert sesion().get(f"{API}/creditos", timeout=TIMEOUT).status_code == 401
    assert transferir(sesion(), "x@y.test", 1).status_code == 401


def test_transferencia_ok():
    email_x, x = nuevo_paciente()
    _, origen = nuevo_paciente(saldo=20)
    antes = resumen(origen)["saldo"]
    r = transferir(origen, email_x, 5)
    assert r.status_code == 200 and r.json()["saldo"] == antes - 5
    ro, rx = resumen(origen), resumen(x)
    assert ro["saldo"] == antes - 5 and rx["saldo"] == 5
    assert ro["movimientos"][0]["tipo"] == "transferencia_enviada" and ro["movimientos"][0]["monto"] == -5
    assert rx["movimientos"][0]["tipo"] == "transferencia_recibida" and rx["movimientos"][0]["monto"] == 5
    assert ro["movimientos"][0]["contraparte"] == "Paciente de Prueba"
    assert rx["movimientos"][0]["contraparte"] == "Paciente de Prueba"
    creado = datetime.fromisoformat(rx["movimientos"][0]["creado_en"].replace("Z", "+00:00"))
    assert abs((datetime.now(timezone.utc) - creado).total_seconds()) < 60


def test_transferencia_montos_invalidos():
    email_x, _ = nuevo_paciente()
    _, y = nuevo_paciente(saldo=0)
    for monto in (-5, 0, "5.5", "1e3", True, None, 10001):
        r = transferir(y, email_x, monto)
        assert r.status_code == 400, (monto, r.text)
    assert resumen(y)["saldo"] == 0


def test_transferencia_a_si_mismo_400():
    email_x, x = nuevo_paciente()
    assert transferir(x, email_x, 1).status_code == 400


def test_transferencia_a_pendiente_404():
    pendiente = correo_unico("pend")
    assert registrar_profesional(pendiente).status_code == 201
    _, x = nuevo_paciente()
    r = transferir(x, pendiente, 1)
    assert r.status_code == 404 and r.json()["error"] == "Destinatario no encontrado."
    inexistente = transferir(x, correo_unico("nadie"), 1)
    assert inexistente.status_code == 404 and inexistente.json()["error"] == r.json()["error"]


def test_transferencia_saldo_insuficiente_409():
    _, x = nuevo_paciente(saldo=5)
    email_y, _ = nuevo_paciente()
    assert transferir(x, email_y, 6).status_code == 409
    assert resumen(x)["saldo"] == 5


def test_transferencias_concurrentes_no_dejan_saldo_negativo():
    _, x = nuevo_paciente(saldo=10)
    email_y, y = nuevo_paciente()
    with ThreadPoolExecutor(max_workers=5) as pool:
        codigos = list(pool.map(lambda _: transferir(x, email_y, 3).status_code, range(5)))
    assert sorted(codigos) == [200, 200, 200, 409, 409]
    assert resumen(x)["saldo"] == 1
    assert resumen(y)["saldo"] == 9
