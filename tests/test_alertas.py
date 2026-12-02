"""Alertas programadas: reglas del paciente, disparo interno idempotente y robot C++."""
from datetime import datetime, timedelta, timezone

import pytest
import requests

from conftest import API, BACKEND, TIMEOUT, correos_para, esperar, interno, paciente_con_saldo, profesional_activo

DISPOSITIVO = {"proveedor": "Fitbit", "identificador": "fb-alertas-1"}
TARIFA = 5


def crear_alerta(s, **extra):
    cuerpo = {"tipo": "heart-rate", "operador": "mayor", "umbral": 0, "notificar_profesional": False, **extra}
    return s.post(f"{API}/alertas", json=cuerpo, timeout=TIMEOUT)


def vincular(s):
    r = s.post(f"{API}/wearables/dispositivo", json=DISPOSITIVO, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    assert r.json()["importadas"] > 0
    # Las métricas importadas quedan; se desvincula el dispositivo para no alargar la sincronización
    # global del robot (que recorre todos los dispositivos y la prueba de wearables espera su respuesta).
    assert s.delete(f"{API}/wearables/dispositivo", timeout=TIMEOUT).status_code == 204


def evaluable(alerta_id: int):
    """Línea de evaluables de la alerta: (operador, umbral, metrica_id, valor) o None."""
    r = interno("GET", "/internal/alertas/evaluables")
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/plain")
    for linea in r.text.splitlines():
        partes = linea.split("|")
        assert len(partes) == 5
        if int(partes[0]) == alerta_id:
            return partes[1], float(partes[2]), int(partes[3]), float(partes[4])
    return None


def disparar(alerta_id: int, metrica_id: int):
    return interno("POST", "/internal/alertas/disparar", data={"alerta_id": alerta_id, "metrica_id": metrica_id})


def disparos(s, alerta_id: int) -> list:
    r = s.get(f"{API}/alertas/disparos", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    return [d for d in r.json()["disparos"] if d["alerta_id"] == alerta_id]


def metricas_de(s, tipo: str) -> list:
    r = s.get(f"{API}/wearables/metricas", params={"tipo": tipo}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    return r.json()["metricas"]


def ultima_metrica(s, tipo: str = "heart-rate") -> int:
    """Id de la métrica más reciente (la que evaluaría el robot)."""
    return metricas_de(s, tipo)[0]["id"]


def cita_confirmada(pac, prof):
    """Reserva una cita (el paciente debe tener saldo >= TARIFA); el profesional queda vinculado."""
    r = prof.put(f"{API}/consultas/tarifa", json={"tarifa": TARIFA}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    inicio = (datetime.now(timezone.utc) + timedelta(days=2)).replace(hour=11, minute=0, second=0, microsecond=0)
    r = prof.post(f"{API}/consultas/franjas", json={"inicio": inicio.strftime("%Y-%m-%dT%H:%M:%SZ")}, timeout=TIMEOUT)
    assert r.status_code == 201, r.text
    r = pac.post(
        f"{API}/consultas/citas",
        json={"franja_id": r.json()["franja"]["id"], "consentimiento_metricas": False},
        timeout=TIMEOUT,
    )
    assert r.status_code == 201, r.text
    return r.json()["cita"]["id"]


def correos_alerta(email: str) -> list:
    return [m for m in correos_para(email) if "alerta" in m["Subject"].lower()]


def test_crear_y_listar_alerta():
    _, pac = paciente_con_saldo(0)
    r = crear_alerta(pac, tipo="oxygen-saturation", operador="menor", umbral=90.5)
    assert r.status_code == 201, r.text
    alerta = r.json()["alerta"]
    assert alerta["tipo"] == "oxygen-saturation" and alerta["operador"] == "menor"
    assert alerta["umbral"] == 90.5 and alerta["activa"] is True and alerta["notificar_profesional"] is False
    lista = pac.get(f"{API}/alertas", timeout=TIMEOUT).json()["alertas"]
    assert [a["id"] for a in lista] == [alerta["id"]]
    r = pac.put(f"{API}/alertas/{alerta['id']}", json={"activa": False}, timeout=TIMEOUT)
    assert r.status_code == 200 and r.json()["alerta"]["activa"] is False
    assert pac.delete(f"{API}/alertas/{alerta['id']}", timeout=TIMEOUT).status_code == 204
    assert pac.get(f"{API}/alertas", timeout=TIMEOUT).json()["alertas"] == []


@pytest.mark.parametrize(
    "extra",
    [{"tipo": "colesterol"}, {"operador": "igual"}, {"umbral": -1}, {"umbral": 100001}, {"umbral": "abc"}, {"umbral": None}],
)
def test_tipo_u_operador_invalido_400(extra):
    _, pac = paciente_con_saldo(0)
    assert crear_alerta(pac, **extra).status_code == 400


def test_notificar_profesional_sin_cita_400():
    _, pac = paciente_con_saldo(0)
    _, prof = profesional_activo()
    prof_id = prof.get(f"{API}/auth/yo", timeout=TIMEOUT).json()["usuario"]["id"]
    # Sin profesional_id, con uno sin cita con el paciente y con uno inexistente.
    assert crear_alerta(pac, notificar_profesional=True).status_code == 400
    assert crear_alerta(pac, notificar_profesional=True, profesional_id=prof_id).status_code == 400
    assert crear_alerta(pac, notificar_profesional=True, profesional_id=999999999).status_code == 400


def test_borrar_alerta_ajena_404():
    _, pac = paciente_con_saldo(0)
    _, otro = paciente_con_saldo(0)
    alerta_id = crear_alerta(pac).json()["alerta"]["id"]
    assert otro.delete(f"{API}/alertas/{alerta_id}", timeout=TIMEOUT).status_code == 404
    assert otro.put(f"{API}/alertas/{alerta_id}", json={"activa": False}, timeout=TIMEOUT).status_code == 404
    assert len(pac.get(f"{API}/alertas", timeout=TIMEOUT).json()["alertas"]) == 1


def test_alertas_requieren_paciente():
    _, prof = profesional_activo()
    assert prof.get(f"{API}/alertas", timeout=TIMEOUT).status_code == 403


def test_evaluables_formato():
    _, pac = paciente_con_saldo(0)
    vincular(pac)
    # mayor 100000 nunca dispara, así que la línea siempre está presente.
    alerta_id = crear_alerta(pac, umbral=100000).json()["alerta"]["id"]
    ultima = metricas_de(pac, "heart-rate")[0]
    assert evaluable(alerta_id) == ("mayor", 100000.0, ultima["id"], ultima["valor"])
    r = interno("GET", "/internal/alertas/evaluables")
    assert f"{alerta_id}|mayor|100000.00|{ultima['id']}|{ultima['valor']:.2f}" in r.text.splitlines()


def test_paciente_sin_metricas_no_es_evaluable():
    _, pac = paciente_con_saldo(0)
    alerta_id = crear_alerta(pac, umbral=100000).json()["alerta"]["id"]
    assert evaluable(alerta_id) is None


@pytest.mark.parametrize("operador", ["mayor", "menor"])
def test_comparacion_estricta_409(operador):
    _, pac = paciente_con_saldo(0)
    vincular(pac)
    ultima = metricas_de(pac, "heart-rate")[0]
    alerta_id = crear_alerta(pac, operador=operador, umbral=ultima["valor"]).json()["alerta"]["id"]
    r = disparar(alerta_id, ultima["id"])
    assert r.status_code == 409 and r.text == "no cumple"
    assert disparos(pac, alerta_id) == []


def test_operador_menor_dispara():
    email, pac = paciente_con_saldo(0)
    vincular(pac)
    alerta_id = crear_alerta(pac, operador="menor", umbral=100000).json()["alerta"]["id"]
    r = disparar(alerta_id, ultima_metrica(pac))
    assert r.status_code == 200 and r.text in ("disparada", "ya registrada")
    assert len(disparos(pac, alerta_id)) == 1
    assert esperar(lambda: len(correos_alerta(email)) >= 1, 5)


def test_disparo_interno_idempotente():
    email, pac = paciente_con_saldo(0)
    vincular(pac)
    alerta_id = crear_alerta(pac).json()["alerta"]["id"]
    metrica_id = ultima_metrica(pac)
    # El robot de 1 s puede adelantarse: el primer intento acepta ambos resultados.
    primero = disparar(alerta_id, metrica_id)
    assert primero.status_code == 200 and primero.text in ("disparada", "ya registrada")
    segundo = disparar(alerta_id, metrica_id)
    assert segundo.status_code == 200 and segundo.text == "ya registrada"
    lista = disparos(pac, alerta_id)
    assert len(lista) == 1
    d = lista[0]
    assert d["tipo"] == "heart-rate" and d["operador"] == "mayor" and d["umbral"] == 0
    assert d["medido_en"].endswith("Z") and d["disparada_en"].endswith("Z")
    assert esperar(lambda: len(correos_alerta(email)) >= 1, 5)
    assert len(correos_alerta(email)) == 1


def test_disparo_que_no_cumple_409():
    _, pac = paciente_con_saldo(0)
    vincular(pac)
    alerta_id = crear_alerta(pac, umbral=100000).json()["alerta"]["id"]
    r = disparar(alerta_id, metricas_de(pac, "heart-rate")[0]["id"])
    assert r.status_code == 409 and r.text == "no cumple"
    assert disparos(pac, alerta_id) == []


def test_disparo_con_metrica_de_otro_paciente_409():
    _, pac = paciente_con_saldo(0)
    _, otro = paciente_con_saldo(0)
    vincular(otro)
    alerta_id = crear_alerta(pac).json()["alerta"]["id"]
    assert disparar(alerta_id, metricas_de(otro, "heart-rate")[0]["id"]).status_code == 409
    assert disparos(pac, alerta_id) == []


def test_disparo_con_tipo_distinto_409():
    _, pac = paciente_con_saldo(0)
    vincular(pac)
    alerta_id = crear_alerta(pac, tipo="heart-rate").json()["alerta"]["id"]
    assert disparar(alerta_id, metricas_de(pac, "step-count")[0]["id"]).status_code == 409


def test_disparo_ids_invalidos_400():
    for datos in ({"alerta_id": "x", "metrica_id": "1"}, {"alerta_id": "1"}, {"alerta_id": "-1", "metrica_id": "1"}):
        assert interno("POST", "/internal/alertas/disparar", data=datos).status_code == 400


def test_alerta_inactiva_no_es_evaluable_ni_dispara():
    _, pac = paciente_con_saldo(0)
    vincular(pac)
    alerta_id = crear_alerta(pac).json()["alerta"]["id"]
    metrica_id = ultima_metrica(pac)
    pac.put(f"{API}/alertas/{alerta_id}", json={"activa": False}, timeout=TIMEOUT)
    assert evaluable(alerta_id) is None
    assert disparar(alerta_id, metrica_id).status_code == 409


def test_internos_exigen_token():
    assert requests.get(f"{BACKEND}/internal/alertas/evaluables", timeout=TIMEOUT).status_code == 401
    r = requests.post(f"{BACKEND}/internal/alertas/disparar", data={"alerta_id": 1, "metrica_id": 1}, timeout=TIMEOUT)
    assert r.status_code == 401


def test_profesional_vinculado_recibe_correo():
    _, pac = paciente_con_saldo(TARIFA)
    prof_email, prof = profesional_activo()
    prof_id = prof.get(f"{API}/auth/yo", timeout=TIMEOUT).json()["usuario"]["id"]
    cita_confirmada(pac, prof)
    vinc = pac.get(f"{API}/alertas/profesionales-vinculados", timeout=TIMEOUT).json()["profesionales"]
    assert [p["id"] for p in vinc] == [prof_id]
    vincular(pac)
    r = crear_alerta(pac, notificar_profesional=True, profesional_id=prof_id)
    assert r.status_code == 201, r.text
    alerta_id = r.json()["alerta"]["id"]
    metrica_id = ultima_metrica(pac)
    # El robot puede adelantarse: ambos resultados son válidos.
    assert disparar(alerta_id, metrica_id).status_code == 200
    assert esperar(lambda: len(correos_alerta(prof_email)) >= 1, 5)
    assert len(correos_alerta(prof_email)) == 1


def _escenario_profesional(notificar: bool = True, con_metricas: bool = True):
    """Paciente con cita confirmada, dispositivo importado y alerta mayor 0; devuelve datos para disparar.

    Con `con_metricas=False` no se vincula el dispositivo: sin métricas el robot no puede evaluar la
    alerta, así que el test controla cuándo puede dispararse.
    """
    pac_email, pac = paciente_con_saldo(TARIFA)
    prof_email, prof = profesional_activo()
    prof_id = prof.get(f"{API}/auth/yo", timeout=TIMEOUT).json()["usuario"]["id"]
    cita_id = cita_confirmada(pac, prof)
    if con_metricas:
        vincular(pac)
    extra = {"notificar_profesional": True, "profesional_id": prof_id} if notificar else {}
    alerta_id = crear_alerta(pac, **extra).json()["alerta"]["id"]
    return pac_email, pac, prof_email, prof_id, cita_id, alerta_id


def test_sin_notificar_profesional_no_recibe_correo():
    pac_email, pac, prof_email, _, _, alerta_id = _escenario_profesional(notificar=False)
    assert disparar(alerta_id, ultima_metrica(pac)).status_code == 200
    assert esperar(lambda: len(correos_alerta(pac_email)) >= 1, 5)
    assert correos_alerta(prof_email) == []


def test_disparo_repetido_no_reenvia_al_profesional():
    pac_email, pac, prof_email, _, _, alerta_id = _escenario_profesional()
    metrica_id = ultima_metrica(pac)
    assert disparar(alerta_id, metrica_id).status_code == 200
    assert disparar(alerta_id, metrica_id).text == "ya registrada"
    assert esperar(lambda: len(correos_alerta(prof_email)) >= 1, 5)
    assert len(correos_alerta(prof_email)) == 1 and len(correos_alerta(pac_email)) == 1


def test_cita_cancelada_corta_correo_al_profesional():
    # Sin métricas aún: el robot no puede disparar la alerta antes de que se cancele la cita.
    pac_email, pac, prof_email, _, cita_id, alerta_id = _escenario_profesional(con_metricas=False)
    assert pac.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT).status_code == 200
    assert pac.get(f"{API}/alertas/profesionales-vinculados", timeout=TIMEOUT).json()["profesionales"] == []
    vincular(pac)
    r = disparar(alerta_id, ultima_metrica(pac))
    assert r.status_code == 200 and r.text in ("disparada", "ya registrada")
    assert esperar(lambda: len(correos_alerta(pac_email)) >= 1, 5)
    assert len(correos_alerta(pac_email)) == 1
    assert correos_alerta(prof_email) == []


def test_cita_cancelada_rechaza_profesional_id():
    _, pac = paciente_con_saldo(TARIFA)
    _, prof = profesional_activo()
    prof_id = prof.get(f"{API}/auth/yo", timeout=TIMEOUT).json()["usuario"]["id"]
    cita_id = cita_confirmada(pac, prof)
    assert pac.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT).status_code == 200
    assert crear_alerta(pac, notificar_profesional=True, profesional_id=prof_id).status_code == 400
    assert pac.get(f"{API}/alertas/profesionales-vinculados", timeout=TIMEOUT).json()["profesionales"] == []


@pytest.mark.lento
def test_robot_alertas_dispara_solo():
    _, pac = paciente_con_saldo(0)
    vincular(pac)
    alerta_id = crear_alerta(pac).json()["alerta"]["id"]
    assert esperar(lambda: len(disparos(pac, alerta_id)) >= 1, 10)
