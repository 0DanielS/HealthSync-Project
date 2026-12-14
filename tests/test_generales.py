"""Rutas generales: directorio, cuentas (IDOR), errores, CORS, cookie y API externa."""
import requests

from conftest import API, TIMEOUT, confirmar_correo, correo_unico, datos_paciente, ingresar


def _paciente():
    """Registra un paciente nuevo y devuelve (sesión, id, email)."""
    email = correo_unico("gen")
    r = requests.post(f"{API}/auth/registro", json=datos_paciente(email), timeout=TIMEOUT)
    assert r.status_code == 201, r.text
    s = ingresar(email, "ClaveSegura123")
    id_cuenta = s.get(f"{API}/auth/yo", timeout=TIMEOUT).json()["usuario"]["id"]
    return s, id_cuenta, email


def test_directorio_sqli_no_filtra():
    s, _, _ = _paciente()
    r = s.get(f"{API}/directorio", params={"q": "%' OR 1=1 -- "}, timeout=TIMEOUT)
    assert r.status_code == 200
    assert r.json()["resultados"] == []


def test_directorio_solo_profesionales():
    s, id_paciente, _ = _paciente()
    r = s.get(f"{API}/directorio", params={"q": ""}, timeout=TIMEOUT)
    assert r.status_code == 200
    assert id_paciente not in [x["id"] for x in r.json()["resultados"]]


def test_idor_get_cuenta_ajena():
    s1, _, _ = _paciente()
    _, id2, _ = _paciente()
    assert s1.get(f"{API}/cuentas/{id2}", timeout=TIMEOUT).status_code == 403


def test_idor_put_cuenta_ajena():
    s1, _, _ = _paciente()
    _, id2, _ = _paciente()
    r = s1.put(f"{API}/cuentas/{id2}", json={"nombre": "Hack"}, timeout=TIMEOUT)
    assert r.status_code == 403


def test_put_no_cambia_rol():
    s, id_cuenta, _ = _paciente()
    r = s.put(f"{API}/cuentas/{id_cuenta}", json={"nombre": "X", "rol": "admin"}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    cuenta = s.get(f"{API}/cuentas/{id_cuenta}", timeout=TIMEOUT).json()["cuenta"]
    assert cuenta["rol"] == "paciente"
    assert cuenta["nombre"] == "X"


def test_nombre_largo_400():
    s, id_cuenta, _ = _paciente()
    r = s.put(f"{API}/cuentas/{id_cuenta}", json={"nombre": "x" * 5000}, timeout=TIMEOUT)
    assert r.status_code == 400
    assert "error" in r.json()


def test_cors_origen_ajeno():
    r = requests.get(f"{API}/salud", headers={"Origin": "http://evil.test"}, timeout=TIMEOUT)
    assert r.headers.get("Access-Control-Allow-Origin") != "http://evil.test"
    assert "Access-Control-Allow-Origin" not in r.headers


def test_cookie_httponly():
    email = correo_unico("cookie")
    requests.post(f"{API}/auth/registro", json=datos_paciente(email), timeout=TIMEOUT)
    assert confirmar_correo(email)
    r = requests.post(f"{API}/auth/ingresar", json={"email": email, "password": "ClaveSegura123"}, timeout=TIMEOUT)
    cookie = r.headers.get("Set-Cookie", "").lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_ssrf_parametro_url_ignorado():
    s, _, _ = _paciente()
    r = s.get(
        f"{API}/ejemplo/api-externa",
        params={"url": "http://backend:8000/api/internal/pendientes"},
        timeout=TIMEOUT,
    )
    assert r.status_code == 200, r.text
    assert "fuente" in r.json()
    assert "|" not in r.text
