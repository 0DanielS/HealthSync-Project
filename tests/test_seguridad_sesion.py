"""Controles de la ronda final: clave de sesión, origen/JSON, correo estricto, topes y filtraciones."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
import requests
from itsdangerous import URLSafeTimedSerializer

from conftest import (
    API,
    TIMEOUT,
    URL_PUBLICA,
    correo_unico,
    datos_paciente,
    paciente_con_saldo,
    profesional_activo,
    registrar_profesional,
    sesion,
    sesion_admin,
)


class _JsonCompacto:
    """Mismo formato que el serializador de sesiones de Flask para valores JSON simples."""

    @staticmethod
    def dumps(valor) -> str:
        return json.dumps(valor, separators=(",", ":"))

    @staticmethod
    def loads(texto):
        return json.loads(texto)


def _cookie_firmada(clave: str, contenido: dict) -> str:
    """Esquema exacto de SecureCookieSessionInterface (sal 'cookie-session', HMAC-SHA1)."""
    firmador = URLSafeTimedSerializer(
        clave,
        salt="cookie-session",
        serializer=_JsonCompacto,
        signer_kwargs={"key_derivation": "hmac", "digest_method": hashlib.sha1},
    )
    return firmador.dumps(contenido)


def test_cookie_firmada_con_clave_publica_no_autentica():
    falsa = _cookie_firmada(
        "plantilla-secreta", {"id_cuenta": 1, "nombre": "x", "email": "admin@plantilla.test", "rol": "admin"}
    )
    r = requests.get(f"{API}/admin/solicitudes", cookies={"sesion": falsa}, timeout=TIMEOUT)
    assert r.status_code == 401


def test_formulario_urlencoded_rechazado_415():
    email, pac = paciente_con_saldo(0)
    r = pac.post(
        f"{API}/creditos/transferir", data={"email_destino": "paciente1@healthsync.test", "monto": "1"}, timeout=TIMEOUT
    )
    assert r.status_code == 415, r.text
    assert r.json() == {"error": "Se esperaba JSON."}


def test_registro_urlencoded_rechazado_415():
    r = requests.post(f"{API}/auth/registro", data=datos_paciente(correo_unico("u")), timeout=TIMEOUT)
    assert r.status_code == 415


def test_registro_sigue_aceptando_multipart_y_json():
    assert registrar_profesional(correo_unico("mp"), fecha_nacimiento="2012-01-01").status_code == 201
    assert sesion().post(f"{API}/auth/registro", json=datos_paciente(correo_unico("js")), timeout=TIMEOUT).status_code == 201


CUERPO_TRANSFERENCIA = {"email_destino": "paciente1@healthsync.test", "monto": 0}  # 400 si el origen pasa


def test_origen_ajeno_403():
    _, pac = paciente_con_saldo(0)
    r = pac.post(
        f"{API}/creditos/transferir",
        json=CUERPO_TRANSFERENCIA,
        headers={"Origin": "http://evil.test"},
        timeout=TIMEOUT,
    )
    assert r.status_code == 403 and r.json() == {"error": "Origen no permitido."}


def test_sec_fetch_site_cross_site_403():
    _, pac = paciente_con_saldo(0)
    r = pac.post(
        f"{API}/creditos/transferir",
        json=CUERPO_TRANSFERENCIA,
        headers={"Sec-Fetch-Site": "cross-site"},
        timeout=TIMEOUT,
    )
    assert r.status_code == 403


def test_origen_propio_y_sin_cabeceras_pasan():
    _, pac = paciente_con_saldo(0)
    for cabeceras in ({}, {"Origin": URL_PUBLICA}, {"Sec-Fetch-Site": "same-origin"}):
        r = pac.post(f"{API}/creditos/transferir", json=CUERPO_TRANSFERENCIA, headers=cabeceras, timeout=TIMEOUT)
        assert r.status_code == 400, (cabeceras, r.text)  # llegó a la validación del monto


def test_origen_ajeno_tambien_en_ingreso_y_get_no_se_filtra():
    r = requests.post(
        f"{API}/auth/ingresar", json={"email": "a@b.test", "password": "x"}, headers={"Origin": "http://evil.test"}, timeout=TIMEOUT
    )
    assert r.status_code == 403
    # Las lecturas no cambian estado: no se filtran por origen.
    assert requests.get(f"{API}/salud", headers={"Origin": "http://evil.test"}, timeout=TIMEOUT).status_code == 200


def test_salir_solo_post():
    _, s = paciente_con_saldo(0)
    assert s.get(f"{API}/auth/salir", timeout=TIMEOUT).status_code == 405
    assert s.get(f"{API}/auth/yo", timeout=TIMEOUT).status_code == 200  # el GET no cerró la sesión
    assert s.post(f"{API}/auth/salir", json={}, timeout=TIMEOUT).status_code == 200
    assert s.get(f"{API}/auth/yo", timeout=TIMEOUT).status_code == 401


@pytest.mark.parametrize(
    "email",
    ["a@x.test,b@y.test", "a@x.test;b@y.test", "a b@x.test", "a@x.test\r\nBcc: z@y.test", "<a@x.test>", "a@x", '"a"@x.test'],
)
def test_email_estricto_400(email):
    r = sesion().post(f"{API}/auth/registro", json={**datos_paciente(email)}, timeout=TIMEOUT)
    assert r.status_code == 400, r.text


def test_nombre_con_caracteres_de_control_400():
    for nombre in ("Ana\nBcc: x", "Ana\r", "Ana\x00", "Ana\x7f"):
        r = sesion().post(
            f"{API}/auth/registro", json={**datos_paciente(correo_unico("n")), "nombre": nombre}, timeout=TIMEOUT
        )
        assert r.status_code == 400, (nombre, r.text)


def test_config_no_expone_api_externa():
    r = requests.get(f"{API}/config", timeout=TIMEOUT)
    assert r.status_code == 200 and "api_externa" not in r.json()


def test_admin_creado_en_con_z():
    email = correo_unico("z")
    assert registrar_profesional(email, fecha_nacimiento="2012-01-01").status_code == 201
    lista = sesion_admin().get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    fila = next(s for s in lista if s["email"] == email)
    assert fila["creado_en"].endswith("Z")


def _inicio(dias: int) -> str:
    momento = (datetime.now(timezone.utc) + timedelta(days=dias)).replace(hour=10, minute=0, second=0, microsecond=0)
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_franja_horizonte_90_dias():
    _, prof = profesional_activo()
    for inicio in (_inicio(91), "9999-12-31T10:00:00Z"):
        r = prof.post(f"{API}/consultas/franjas", json={"inicio": inicio}, timeout=TIMEOUT)
        assert r.status_code == 400, (inicio, r.text)
    assert prof.post(f"{API}/consultas/franjas", json={"inicio": _inicio(89)}, timeout=TIMEOUT).status_code == 201


def test_tope_de_20_alertas_por_paciente():
    _, pac = paciente_con_saldo(0)
    cuerpo = {"tipo": "heart-rate", "operador": "mayor", "umbral": 100000, "notificar_profesional": False}
    for _ in range(20):
        assert pac.post(f"{API}/alertas", json=cuerpo, timeout=TIMEOUT).status_code == 201
    r = pac.post(f"{API}/alertas", json=cuerpo, timeout=TIMEOUT)
    assert r.status_code == 409 and r.json() == {"error": "Máximo 20 alertas por paciente."}
    # Borrar una libera cupo.
    primera = pac.get(f"{API}/alertas", timeout=TIMEOUT).json()["alertas"][0]["id"]
    assert pac.delete(f"{API}/alertas/{primera}", timeout=TIMEOUT).status_code == 204
    assert pac.post(f"{API}/alertas", json=cuerpo, timeout=TIMEOUT).status_code == 201


def test_ejemplo_api_externa_no_filtra_detalle():
    # Sin la API externa disponible el mensaje es genérico; con ella disponible responde 200.
    _, pac = paciente_con_saldo(0)
    r = pac.get(f"{API}/ejemplo/api-externa", timeout=TIMEOUT)
    assert r.status_code in (200, 502)
    if r.status_code == 502:
        assert r.json() == {"error": "La API externa no respondió."}
