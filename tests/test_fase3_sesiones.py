"""V-05: la sesión vive en el servidor y cerrar sesión la revoca."""
from conftest import API, TIMEOUT, ingresar, paciente_con_saldo, sesion


def _copia(origen):
    copia = sesion()
    copia.cookies.update(origen.cookies.get_dict())
    return copia


def test_cookie_copiada_no_vale_tras_salir():
    _, s = paciente_con_saldo(0)
    robada = _copia(s)
    assert robada.get(f"{API}/auth/yo", timeout=TIMEOUT).status_code == 200
    assert s.post(f"{API}/auth/salir", json={}, timeout=TIMEOUT).status_code == 200
    assert robada.get(f"{API}/auth/yo", timeout=TIMEOUT).status_code == 401
    assert robada.get(f"{API}/creditos", timeout=TIMEOUT).status_code == 401


def test_salir_solo_revoca_la_sesion_propia():
    email, primera = paciente_con_saldo(0)
    segunda = ingresar(email, "ClaveSegura123")
    assert primera.cookies.get("sesion") != segunda.cookies.get("sesion")
    assert primera.post(f"{API}/auth/salir", json={}, timeout=TIMEOUT).status_code == 200
    assert segunda.get(f"{API}/auth/yo", timeout=TIMEOUT).status_code == 200


def test_cookie_sin_sesion_en_servidor_no_autentica():
    _, s = paciente_con_saldo(0)
    cookie = s.cookies.get("sesion")
    assert s.post(f"{API}/auth/salir", json={}, timeout=TIMEOUT).status_code == 200
    limpia = sesion()
    limpia.cookies.set("sesion", cookie)
    r = limpia.get(f"{API}/auth/yo", timeout=TIMEOUT)
    assert r.status_code == 401
