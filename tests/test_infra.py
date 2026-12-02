import os

import requests

from conftest import API, TIMEOUT, interno


def test_salud():
    r = requests.get(f"{API}/salud", timeout=TIMEOUT)
    assert r.status_code == 200
    assert r.json() == {"estado": "ok"}


def test_internal_no_expuesto_por_nginx():
    r = requests.get(
        f"{API}/internal/profesionales/pendientes", headers={"X-Internal-Token": os.environ["WORKER_TOKEN"]}, timeout=TIMEOUT
    )
    assert r.status_code == 404


def test_internal_accesible_en_red_interna():
    assert interno("GET", "/internal/profesionales/pendientes").status_code == 200
