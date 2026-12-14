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


def test_cabeceras_de_seguridad_en_spa_y_api():
    for ruta in ("/", "/api/salud", "/api/ruta-inexistente"):
        r = requests.get(API.removesuffix("/api") + ruta, timeout=TIMEOUT)
        for cabecera in (
            "Content-Security-Policy",
            "X-Frame-Options",
            "X-Content-Type-Options",
            "Referrer-Policy",
            "Permissions-Policy",
        ):
            assert cabecera in r.headers, (ruta, cabecera)
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
        assert not any(c.isdigit() for c in r.headers.get("Server", "")), r.headers.get("Server")


def test_api_no_se_guarda_en_cache():
    assert requests.get(f"{API}/salud", timeout=TIMEOUT).headers["Cache-Control"] == "no-store"
