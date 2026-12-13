"""V-04: tope de intentos de ingreso por cuenta."""
from conftest import API, TIMEOUT, correo_unico, paciente_con_saldo, registrar_profesional, sesion


def _ingresar(email: str, password: str):
    return sesion().post(f"{API}/auth/ingresar", json={"email": email, "password": password}, timeout=TIMEOUT)


def test_bloqueo_tras_cinco_intentos_fallidos():
    email, _ = paciente_con_saldo(0)
    assert [_ingresar(email, f"incorrecta-{i}").status_code for i in range(5)] == [401] * 5
    bloqueada = _ingresar(email, "otra-incorrecta")
    assert bloqueada.status_code == 429
    # El bloqueo dura una ventana completa (30 min por defecto) desde el intento que rebasó el tope.
    assert int(bloqueada.headers["Retry-After"]) > 25 * 60
    # Ni la clave correcta entra mientras dura el bloqueo: adivinarla ya no sirve.
    assert _ingresar(email, "ClaveSegura123").status_code == 429


def test_bloqueo_no_revela_si_la_cuenta_existe():
    inexistente = correo_unico("nadie")
    estados = [_ingresar(inexistente, "x").status_code for _ in range(6)]
    assert estados == [401] * 5 + [429]


def test_ingreso_correcto_reinicia_el_contador():
    email, _ = paciente_con_saldo(0)
    for _ in range(3):
        assert [_ingresar(email, "incorrecta").status_code for _ in range(4)] == [401] * 4
        assert _ingresar(email, "ClaveSegura123").status_code == 200


def test_consultar_si_aprobaron_la_cuenta_no_la_bloquea():
    """Un profesional pendiente que reintenta con su clave correcta recibe 403, nunca 429."""
    email = correo_unico("espera")
    assert registrar_profesional(email, fecha_nacimiento="2012-01-01").status_code == 201
    assert [_ingresar(email, "ClaveSegura123").status_code for _ in range(8)] == [403] * 8
