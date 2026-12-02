"""Datos semilla: todas las cuentas de prueba existen y los módulos tienen datos para auditar."""
import pytest
from conftest import API, SEED_PASSWORD, TIMEOUT, ingresar, sesion, sesion_admin

ACTIVAS = [
    "paciente1@healthsync.test",
    "paciente2@healthsync.test",
    "paciente3@healthsync.test",
    "profesional1@healthsync.test",
    "profesional2@healthsync.test",
]


@pytest.mark.parametrize("email", ACTIVAS)
def test_cuentas_activas_ingresan(email):
    ingresar(email, SEED_PASSWORD)


def test_profesional4_pendiente_no_ingresa():
    r = sesion().post(
        f"{API}/auth/ingresar",
        json={"email": "profesional4@healthsync.test", "password": SEED_PASSWORD},
        timeout=TIMEOUT,
    )
    assert r.status_code == 403


def test_profesional3_pendiente_o_aprobado_por_el_robot():
    # El robot de validación puede aprobarlo en cualquier momento: ambos estados son válidos.
    r = sesion().post(
        f"{API}/auth/ingresar",
        json={"email": "profesional3@healthsync.test", "password": SEED_PASSWORD},
        timeout=TIMEOUT,
    )
    assert r.status_code in (200, 403)


def test_paciente1_tiene_datos_de_todos_los_modulos():
    s = ingresar("paciente1@healthsync.test", SEED_PASSWORD)

    # Otras pruebas gastan créditos de los pacientes semilla: se exige solo que no esté en cero.
    creditos = s.get(f"{API}/creditos", timeout=TIMEOUT).json()
    assert creditos["saldo"] > 0, creditos
    movimientos = creditos["movimientos"]
    assert any(m["tipo"] == "semilla" for m in movimientos)
    assert any(m["tipo"] == "consulta" for m in movimientos)

    resumen = s.get(f"{API}/wearables/resumen", timeout=TIMEOUT).json()["resumen"]
    assert any(v is not None for v in resumen.values())

    citas = s.get(f"{API}/consultas/citas", timeout=TIMEOUT).json()["citas"]
    assert any(c["estado"] == "completada" and c["diagnostico"] for c in citas)

    alertas = s.get(f"{API}/alertas", timeout=TIMEOUT).json()["alertas"]
    assert any(
        a["tipo"] == "heart-rate" and a["operador"] == "mayor" and a["umbral"] == 120 and a["notificar_profesional"]
        for a in alertas
    )


def test_paciente1_recibio_puntos_por_referido():
    s = ingresar("paciente1@healthsync.test", SEED_PASSWORD)
    r = s.get(f"{API}/referidos", timeout=TIMEOUT).json()
    assert r["codigo"]
    assert r["referidos"] >= 1
    assert r["puntos"] >= 10 or r["premium_hasta"]  # tras un canje los puntos bajan pero queda premium


def test_paciente2_tiene_wearables():
    s = ingresar("paciente2@healthsync.test", SEED_PASSWORD)
    resumen = s.get(f"{API}/wearables/resumen", timeout=TIMEOUT).json()["resumen"]
    assert any(v is not None for v in resumen.values())


@pytest.mark.parametrize("email", ["profesional1@healthsync.test", "profesional2@healthsync.test"])
def test_profesionales_tienen_franjas_futuras(email):
    s = ingresar(email, SEED_PASSWORD)
    franjas = s.get(f"{API}/consultas/franjas", timeout=TIMEOUT).json()["franjas"]
    assert len(franjas) >= 4, franjas


def test_admin_ve_a_profesional4_en_solicitudes():
    lista = sesion_admin().get(f"{API}/admin/solicitudes", timeout=TIMEOUT).json()["solicitudes"]
    p4 = next((x for x in lista if x["email"] == "profesional4@healthsync.test"), None)
    assert p4 is not None
    assert p4["especialidad"] == "Pediatría"
    assert p4["tiene_foto"] is False

