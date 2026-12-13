"""V-06: HTTPS obligatorio, HSTS y cookie de sesión con Secure."""
import requests

from conftest import API, TIMEOUT, URL_PUBLICA, paciente_con_saldo


def test_http_redirige_a_https():
    r = requests.get("http://web:8080/panel?x=1", allow_redirects=False, timeout=TIMEOUT)
    assert r.status_code == 308
    assert r.headers["Location"] == f"{URL_PUBLICA}/panel?x=1"


def test_http_no_sirve_la_api():
    r = requests.get("http://web:8080/api/salud", allow_redirects=False, timeout=TIMEOUT)
    assert r.status_code == 308


def test_hsts_en_https():
    r = requests.get(f"{API}/salud", timeout=TIMEOUT)
    assert "max-age=31536000" in r.headers["Strict-Transport-Security"]


def test_cookie_de_sesion_con_secure_httponly_y_samesite():
    _, s = paciente_con_saldo(0)
    cookie = next(c for c in s.cookies if c.name == "sesion")
    assert cookie.secure
    assert cookie.has_nonstandard_attr("HttpOnly")
    assert cookie.get_nonstandard_attr("SameSite") == "Lax"
