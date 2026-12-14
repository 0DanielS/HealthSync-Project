"""Wearables: vinculación, sincronización idempotente y aislamiento por paciente."""
from conftest import API, TIMEOUT, correo_unico, datos_paciente, ingresar, interno, sesion, sesion_admin

TIPOS = ("heart-rate", "step-count", "oxygen-saturation", "sleep-duration")
DISPOSITIVO = {"proveedor": "Fitbit", "identificador": "FB-1234"}


def desvincular(*sesiones):
    """Un dispositivo vinculado alarga la sincronización global del robot: cada prueba lo retira al terminar."""
    for s in sesiones:
        assert s.delete(f"{API}/wearables/dispositivo", timeout=TIMEOUT).status_code == 204


def nuevo_paciente():
    email = correo_unico("wear")
    r = sesion().post(f"{API}/auth/registro", json=datos_paciente(email), timeout=TIMEOUT)
    assert r.status_code == 201, r.text
    return ingresar(email, "ClaveSegura123")


def test_vincular_importa_4_tipos():
    s = nuevo_paciente()
    r = s.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["importadas"] > 0
    assert cuerpo["dispositivo"]["proveedor"] == "Fitbit"
    assert cuerpo["dispositivo"]["ultima_sincronizacion"].endswith("Z")
    resumen = s.get(f"{API}/wearables/resumen", timeout=TIMEOUT).json()["resumen"]
    assert set(resumen) == set(TIPOS)
    assert all(resumen[t] is not None for t in TIPOS)
    assert isinstance(resumen["heart-rate"]["valor"], float)
    assert resumen["heart-rate"]["medido_en"].endswith("Z")
    desvincular(s)


def test_sincronizar_dos_veces_no_duplica():
    s = nuevo_paciente()
    assert s.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT).status_code == 200
    antes = s.get(f"{API}/wearables/metricas?dias=30", timeout=TIMEOUT).json()["metricas"]
    r = s.post(f"{API}/wearables/sincronizar", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    assert r.json()["importadas"] == 0
    despues = s.get(f"{API}/wearables/metricas?dias=30", timeout=TIMEOUT).json()["metricas"]
    assert len(despues) == len(antes)
    desvincular(s)


def test_sincronizar_sin_dispositivo_409():
    s = nuevo_paciente()
    assert s.post(f"{API}/wearables/sincronizar", timeout=TIMEOUT).status_code == 409


def test_profesional_no_usa_wearables_403():
    # Cualquier rol distinto de paciente debe recibir 403 (se usa la cuenta admin).
    admin = sesion_admin()
    assert admin.get(f"{API}/wearables/dispositivo", timeout=TIMEOUT).status_code == 403
    assert admin.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT).status_code == 403


def test_metricas_tipo_invalido_400():
    s = nuevo_paciente()
    assert s.get(f"{API}/wearables/metricas?tipo=peso", timeout=TIMEOUT).status_code == 400
    assert s.get(f"{API}/wearables/metricas?dias=31", timeout=TIMEOUT).status_code == 400


def test_metricas_filtra_por_tipo_y_ordena():
    s = nuevo_paciente()
    s.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT)
    filas = s.get(f"{API}/wearables/metricas?tipo=step-count&dias=7", timeout=TIMEOUT).json()["metricas"]
    assert filas and all(f["tipo"] == "step-count" for f in filas)
    fechas = [f["medido_en"] for f in filas]
    assert fechas == sorted(fechas, reverse=True)
    desvincular(s)


def test_metricas_solo_propias():
    a, b = nuevo_paciente(), nuevo_paciente()
    a.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT)
    assert a.get(f"{API}/wearables/metricas", timeout=TIMEOUT).json()["metricas"]
    assert b.get(f"{API}/wearables/metricas", timeout=TIMEOUT).json()["metricas"] == []
    desvincular(a)


def test_desvincular_y_reemplazar():
    s = nuevo_paciente()
    s.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT)
    s.post(f"{API}/wearables/dispositivo", json={"proveedor": "Garmin", "identificador": "G-9"}, timeout=TIMEOUT)
    assert s.get(f"{API}/wearables/dispositivo", timeout=TIMEOUT).json()["dispositivo"]["proveedor"] == "Garmin"
    assert s.delete(f"{API}/wearables/dispositivo", timeout=TIMEOUT).status_code == 204
    assert s.get(f"{API}/wearables/dispositivo", timeout=TIMEOUT).json()["dispositivo"] is None


def test_interno_sincroniza():
    s = nuevo_paciente()
    s.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT)
    r = interno("POST", "/internal/wearables/sincronizar")
    assert r.status_code == 200, r.text
    assert r.text.startswith("ok")
    desvincular(s)
