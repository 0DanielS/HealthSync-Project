"""Consultas virtuales: franjas, reserva atómica con cobro, consentimiento, notas y cancelación.

Consumo de créditos por corrida (tarifa 5): flujo 5, concurrencia 10, resto 5 por prueba con reserva.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from conftest import API, TIMEOUT, paciente_con_saldo, profesional_activo, sesion

TARIFA = 5


def _dia(dias: int) -> datetime:
    return (datetime.now(timezone.utc) + timedelta(days=dias)).replace(hour=0, minute=0, second=0, microsecond=0)


def manana(hora: int = 10, minuto: int = 0) -> str:
    return _dia(1).replace(hour=hora, minute=minuto).strftime("%Y-%m-%dT%H:%M:%SZ")


def saldo(s) -> int:
    r = s.get(f"{API}/creditos", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    return r.json()["saldo"]


def crear_franja(prof, inicio: str):
    return prof.post(f"{API}/consultas/franjas", json={"inicio": inicio}, timeout=TIMEOUT)


def fijar_tarifa(prof, tarifa: int = TARIFA):
    r = prof.put(f"{API}/consultas/tarifa", json={"tarifa": tarifa}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text


def reservar(pac, franja_id: int, consentimiento: bool = True):
    return pac.post(
        f"{API}/consultas/citas",
        json={"franja_id": franja_id, "consentimiento_metricas": consentimiento},
        timeout=TIMEOUT,
    )


def profesional_con_franja(hora: int = 10):
    """Profesional activo con tarifa baja y una franja mañana; devuelve (sesión, franja_id)."""
    _, prof = profesional_activo()
    fijar_tarifa(prof)
    r = crear_franja(prof, manana(hora))
    assert r.status_code == 201, r.text
    return prof, r.json()["franja"]["id"]


def franjas_visibles(pac, franja_id: int) -> bool:
    r = pac.get(f"{API}/consultas/profesionales", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    return any(f["id"] == franja_id for p in r.json()["profesionales"] for f in p["franjas"])


def cita_reservada(consentimiento: bool = True):
    """Escenario común: devuelve (prof, pac, cita_id, franja_id)."""
    prof, franja_id = profesional_con_franja()
    _, pac = paciente_con_saldo(TARIFA)
    r = reservar(pac, franja_id, consentimiento)
    assert r.status_code == 201, r.text
    return prof, pac, r.json()["cita"]["id"], franja_id


def test_flujo_completo():
    _, prof = profesional_activo()
    fijar_tarifa(prof, TARIFA)
    franja = crear_franja(prof, manana(10)).json()["franja"]
    assert franja["inicio"] == manana(10) and franja["fin"] == manana(10, 30)
    assert [f["id"] for f in prof.get(f"{API}/consultas/franjas", timeout=TIMEOUT).json()["franjas"]] == [franja["id"]]

    _, pac = paciente_con_saldo(TARIFA + 3)
    antes = saldo(pac)
    r = reservar(pac, franja["id"], True)
    assert r.status_code == 201, r.text
    cita = r.json()["cita"]
    assert cita["estado"] == "confirmada" and cita["costo"] == TARIFA
    assert saldo(pac) == antes - TARIFA

    m = prof.get(f"{API}/consultas/citas/{cita['id']}/metricas", timeout=TIMEOUT)
    assert m.status_code == 200, m.text
    assert "metricas" in m.json() and set(m.json()["resumen"]) == {
        "heart-rate",
        "step-count",
        "oxygen-saturation",
        "sleep-duration",
    }

    n = prof.put(
        f"{API}/consultas/citas/{cita['id']}/notas",
        json={"diagnostico": "Taquicardia leve", "notas": "Control en 2 semanas"},
        timeout=TIMEOUT,
    )
    assert n.status_code == 200, n.text
    # La cita es de mañana: aún no se puede cerrar (ver test_completar_antes_de_empezar_409).
    assert n.json()["cita"]["estado"] == "confirmada"

    for s in (pac, prof):
        historial = s.get(f"{API}/consultas/citas", timeout=TIMEOUT).json()["citas"]
        fila = next(c for c in historial if c["id"] == cita["id"])
        assert fila["diagnostico"] == "Taquicardia leve" and fila["costo"] == TARIFA
        assert fila["estado"] == "confirmada" and fila["inicio"] == manana(10)
    # Cada lado ve a su contraparte.
    assert historial[0]["contraparte"]["nombre"]
    assert pac.get(f"{API}/consultas/citas/{cita['id']}", timeout=TIMEOUT).status_code == 200


def test_franja_normaliza_utc_y_rechaza_pasado():
    _, prof = profesional_activo()
    r = crear_franja(prof, f"{_dia(1).strftime('%Y-%m-%d')}T05:00:00-05:00")
    assert r.status_code == 201, r.text
    assert r.json()["franja"]["inicio"] == manana(10)
    ayer = (_dia(-1).replace(hour=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert crear_franja(prof, ayer).status_code == 400
    assert crear_franja(prof, manana(11, 15)).status_code == 400
    # Misma hora otra vez: choca con el UNIQUE.
    assert crear_franja(prof, manana(10)).status_code == 409


def test_reserva_concurrente_una_sola_gana():
    prof, franja_id = profesional_con_franja()
    pacientes = [paciente_con_saldo(TARIFA)[1] for _ in range(2)]
    saldos_antes = [saldo(p) for p in pacientes]
    barrera = Barrier(2)

    def intentar(pac):
        barrera.wait()
        return reservar(pac, franja_id).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codigos = list(pool.map(intentar, pacientes))
    assert sorted(codigos) == [201, 409], codigos
    ganador = codigos.index(201)
    perdedor = 1 - ganador
    assert saldo(pacientes[ganador]) == saldos_antes[ganador] - TARIFA
    assert saldo(pacientes[perdedor]) == saldos_antes[perdedor]


def test_reserva_usa_tarifa_vigente():
    _, prof = profesional_activo()
    fijar_tarifa(prof, 3)
    fijar_tarifa(prof, 4)
    franja_id = crear_franja(prof, manana(10)).json()["franja"]["id"]
    _, pac = paciente_con_saldo(TARIFA)
    r = reservar(pac, franja_id)
    assert r.status_code == 201, r.text
    assert r.json()["cita"]["costo"] == 4
    assert saldo(pac) == TARIFA - 4


def test_reserva_saldo_insuficiente_409():
    prof, franja_id = profesional_con_franja()
    _, pac = paciente_con_saldo(0)
    r = reservar(pac, franja_id)
    assert r.status_code == 409, r.text
    assert saldo(pac) == 0
    assert franjas_visibles(pac, franja_id)


def test_metricas_sin_consentimiento_403():
    prof, _, cita_id, _ = cita_reservada(consentimiento=False)
    assert prof.get(f"{API}/consultas/citas/{cita_id}/metricas", timeout=TIMEOUT).status_code == 403


def test_consentimiento_revocado_403():
    prof, pac, cita_id, _ = cita_reservada(consentimiento=True)
    assert prof.get(f"{API}/consultas/citas/{cita_id}/metricas?dias=3", timeout=TIMEOUT).status_code == 200
    r = pac.put(f"{API}/consultas/citas/{cita_id}/consentimiento", json={"consentimiento_metricas": False}, timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    assert prof.get(f"{API}/consultas/citas/{cita_id}/metricas", timeout=TIMEOUT).status_code == 403
    assert prof.get(f"{API}/consultas/citas/{cita_id}/metricas?dias=99", timeout=TIMEOUT).status_code in (400, 403)


def test_profesional_ajeno_no_ve_metricas_403():
    _, _, cita_id, _ = cita_reservada()
    _, otro = profesional_activo()
    assert otro.get(f"{API}/consultas/citas/{cita_id}/metricas", timeout=TIMEOUT).status_code == 403
    assert otro.put(f"{API}/consultas/citas/{cita_id}/notas", json={"completar": True}, timeout=TIMEOUT).status_code == 403
    assert otro.get(f"{API}/consultas/citas/{cita_id}", timeout=TIMEOUT).status_code == 404


def test_paciente_ajeno_no_ve_cita_404():
    _, _, cita_id, _ = cita_reservada()
    _, otro = paciente_con_saldo(0)
    assert otro.get(f"{API}/consultas/citas/{cita_id}", timeout=TIMEOUT).status_code == 404
    assert otro.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT).status_code == 403
    r = otro.put(f"{API}/consultas/citas/{cita_id}/consentimiento", json={"consentimiento_metricas": True}, timeout=TIMEOUT)
    assert r.status_code == 403
    assert sesion().get(f"{API}/consultas/citas/{cita_id}", timeout=TIMEOUT).status_code == 401


def test_cancelar_reembolsa_y_libera():
    prof, pac, cita_id, franja_id = cita_reservada()
    assert saldo(pac) == 0
    assert not franjas_visibles(pac, franja_id)
    r = pac.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT)
    assert r.status_code == 200, r.text
    assert r.json()["cita"]["estado"] == "cancelada"
    assert saldo(pac) == TARIFA
    movimientos = pac.get(f"{API}/creditos", timeout=TIMEOUT).json()["movimientos"]
    assert any(m["tipo"] == "reembolso" and m["monto"] == TARIFA and m["cita_id"] == cita_id for m in movimientos)
    assert franjas_visibles(pac, franja_id)
    # Segunda cancelación: ya no está confirmada.
    assert pac.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT).status_code == 409
    # La franja se puede reservar de nuevo.
    assert reservar(pac, franja_id).status_code == 201
    assert saldo(pac) == 0


def test_notas_en_cita_cancelada_409():
    prof, pac, cita_id, _ = cita_reservada()
    assert pac.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT).status_code == 200
    r = prof.put(f"{API}/consultas/citas/{cita_id}/notas", json={"diagnostico": "x"}, timeout=TIMEOUT)
    assert r.status_code == 409


def _notas(prof, cita_id, **cuerpo):
    return prof.put(f"{API}/consultas/citas/{cita_id}/notas", json=cuerpo, timeout=TIMEOUT)


def test_notas_parciales_conservan_lo_guardado():
    prof, _, cita_id, _ = cita_reservada()
    r = _notas(prof, cita_id, diagnostico="Arritmia", notas="Línea 1\nLínea 2")
    assert r.status_code == 200, r.text
    assert r.json()["cita"]["notas"] == "Línea 1\nLínea 2"  # los saltos de línea se aceptan en notas
    # Solo notas: el diagnóstico se conserva.
    r = _notas(prof, cita_id, notas="Nueva")
    assert r.json()["cita"]["diagnostico"] == "Arritmia" and r.json()["cita"]["notas"] == "Nueva"
    # Cuerpo vacío o solo completar (rechazado por futura): nada se borra.
    assert _notas(prof, cita_id).json()["cita"]["diagnostico"] == "Arritmia"
    assert _notas(prof, cita_id, completar=True).status_code == 409
    cita = prof.get(f"{API}/consultas/citas/{cita_id}", timeout=TIMEOUT).json()["cita"]
    assert cita["diagnostico"] == "Arritmia" and cita["notas"] == "Nueva" and cita["estado"] == "confirmada"
    # Un campo presente y vacío sí lo borra.
    assert _notas(prof, cita_id, diagnostico="").json()["cita"]["diagnostico"] is None


def test_completar_antes_de_empezar_409():
    prof, pac, cita_id, _ = cita_reservada()
    r = _notas(prof, cita_id, diagnostico="x", completar=True)
    assert r.status_code == 409 and r.json() == {"error": "La cita aún no ha comenzado."}
    # La cita sigue confirmada: el paciente puede cancelar y recibe el reembolso.
    assert pac.post(f"{API}/consultas/citas/{cita_id}/cancelar", timeout=TIMEOUT).status_code == 200
    assert saldo(pac) == TARIFA


def test_notas_con_caracteres_de_control_400():
    prof, _, cita_id, _ = cita_reservada()
    assert _notas(prof, cita_id, diagnostico="a\nb").status_code == 400
    assert _notas(prof, cita_id, notas="a\x00b").status_code == 400


def test_notas_validan_longitud():
    prof, _, cita_id, _ = cita_reservada()
    r = prof.put(f"{API}/consultas/citas/{cita_id}/notas", json={"diagnostico": "d" * 256}, timeout=TIMEOUT)
    assert r.status_code == 400
    r = prof.put(f"{API}/consultas/citas/{cita_id}/notas", json={"notas": "n" * 5001}, timeout=TIMEOUT)
    assert r.status_code == 400


def test_paciente_no_crea_franjas_403():
    _, pac = paciente_con_saldo(0)
    assert crear_franja(pac, manana(10)).status_code == 403
    assert pac.put(f"{API}/consultas/tarifa", json={"tarifa": 5}, timeout=TIMEOUT).status_code == 403


def test_tarifa_fuera_de_rango_400():
    _, prof = profesional_activo()
    for t in (0, 501, "abc"):
        assert prof.put(f"{API}/consultas/tarifa", json={"tarifa": t}, timeout=TIMEOUT).status_code == 400


def test_borrar_franja_solo_libre_y_propia():
    prof, franja_id = profesional_con_franja()
    _, otro = profesional_activo()
    assert otro.delete(f"{API}/consultas/franjas/{franja_id}", timeout=TIMEOUT).status_code == 404
    _, pac = paciente_con_saldo(TARIFA)
    assert reservar(pac, franja_id).status_code == 201
    assert prof.delete(f"{API}/consultas/franjas/{franja_id}", timeout=TIMEOUT).status_code == 409
    libre = crear_franja(prof, manana(12)).json()["franja"]["id"]
    assert prof.delete(f"{API}/consultas/franjas/{libre}", timeout=TIMEOUT).status_code == 204
