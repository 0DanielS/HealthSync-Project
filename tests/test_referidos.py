"""Referidos: puntos por registro, canje y códigos inválidos."""
from datetime import datetime, timedelta, timezone

from conftest import API, TIMEOUT, confirmar_correo, correo_unico, datos_paciente, ingresar, sesion


def registrar(email: str, *, confirmar: bool = True, **extra):
    """Registra un paciente y, por defecto, confirma su correo: los puntos se acreditan al confirmar."""
    r = sesion().post(f"{API}/auth/registro", json={**datos_paciente(email), **extra}, timeout=TIMEOUT)
    if confirmar and r.status_code == 201:
        assert confirmar_correo(email)
    return r


def nuevo_paciente():
    e = correo_unico("ref")
    assert registrar(e).status_code == 201
    return ingresar(e, "ClaveSegura123")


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


def test_registros_concurrentes_con_mismo_codigo():
    """Varios registros simultáneos con un código: todos 201 y 10 puntos por cada uno (sin deadlock)."""
    from concurrent.futures import ThreadPoolExecutor

    a = nuevo_paciente()
    codigo = a.get(f"{API}/referidos", timeout=TIMEOUT).json()["codigo"]
    correos = [correo_unico("c") for _ in range(5)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        estados = list(pool.map(lambda e: registrar(e, confirmar=False, codigo_referido=codigo).status_code, correos))
    assert estados == [201] * 5
    assert a.get(f"{API}/referidos", timeout=TIMEOUT).json()["puntos"] == 0  # nadie confirmó todavía
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert all(pool.map(confirmar_correo, correos))
    assert a.get(f"{API}/referidos", timeout=TIMEOUT).json()["puntos"] == 50


def test_registro_sin_confirmar_no_acredita_puntos():
    """V-08: una cuenta títere con un correo inventado no da puntos ni queda activa."""
    a = nuevo_paciente()
    codigo = a.get(f"{API}/referidos", timeout=TIMEOUT).json()["codigo"]
    titere = correo_unico("titere")
    assert registrar(titere, confirmar=False, codigo_referido=codigo).status_code == 201
    resumen = a.get(f"{API}/referidos", timeout=TIMEOUT).json()
    assert resumen["puntos"] == 0
    r = sesion().post(f"{API}/auth/ingresar", json={"email": titere, "password": "ClaveSegura123"}, timeout=TIMEOUT)
    assert r.status_code == 403
    assert confirmar_correo(titere)
    assert a.get(f"{API}/referidos", timeout=TIMEOUT).json()["puntos"] == 10
