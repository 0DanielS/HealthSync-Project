"""Referidos: puntos por registro, canje y códigos inválidos."""
from datetime import datetime, timedelta, timezone

from conftest import API, TIMEOUT, correo_unico, datos_paciente, ingresar, sesion


def registrar(email: str, **extra):
    return sesion().post(f"{API}/auth/registro", json={**datos_paciente(email), **extra}, timeout=TIMEOUT)


def nuevo_paciente():
    e = correo_unico("ref")
    assert registrar(e).status_code == 201
    return ingresar(e, "Segura123")


def test_referido_paciente_suma_10_puntos():
    a = nuevo_paciente()
    antes = a.get(f"{API}/referidos", timeout=TIMEOUT).json()
    assert antes["puntos"] == 0
    assert registrar(correo_unico("b"), codigo_referido=antes["codigo"]).status_code == 201
    despues = a.get(f"{API}/referidos", timeout=TIMEOUT).json()
    assert despues["puntos"] == 10 and despues["referidos"] == 1


def test_canje_sin_puntos_409():
    a = nuevo_paciente()
    assert a.post(f"{API}/referidos/canjear", timeout=TIMEOUT).status_code == 409


def test_codigo_referido_invalido_400():
    assert registrar(correo_unico("x"), codigo_referido="NOEXISTE").status_code == 400


def test_canje_con_100_puntos():
    a = nuevo_paciente()
    codigo = a.get(f"{API}/referidos", timeout=TIMEOUT).json()["codigo"]
    for _ in range(10):
        assert registrar(correo_unico("r"), codigo_referido=codigo).status_code == 201
    r = a.post(f"{API}/referidos/canjear", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    esperado = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
    assert r.json() == {"puntos": 0, "premium_hasta": esperado}
    assert a.get(f"{API}/referidos", timeout=TIMEOUT).json()["premium_hasta"] == esperado
