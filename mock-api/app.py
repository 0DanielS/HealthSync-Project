"""Simulador de la API externa de wearables del caso HealthSync.

- /openmhealth/v1/...     entrega datos de wearables con una estructura inspirada en
                          los esquemas de Open mHealth (no es una réplica exacta).

Sirve para desarrollar y auditar sin llaves reales ni costos. Los datos son
deterministas: el mismo usuario y la misma métrica siempre producen la misma serie.
Algunas lecturas salen deliberadamente fuera de rango para poder probar alertas.
"""
import hashlib
import random
import uuid
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, request

app = Flask(__name__)

METRICAS = {
    # esquema: (campo del cuerpo, unidad, mínimo normal, máximo normal, valor atípico)
    "heart-rate": ("heart_rate", "beats/min", 58, 105, 138),
    "step-count": ("step_count", "steps", 2000, 11000, 0),
    "oxygen-saturation": ("oxygen_saturation", "%", 94, 99, 86),
    "sleep-duration": ("sleep_duration", "h", 5, 9, 2),
}


def error(codigo: int, mensaje: str):
    return jsonify(error={"code": codigo, "message": mensaje}), codigo


@app.before_request
def exigir_llave():
    if request.path == "/salud":
        return None
    encabezado = request.headers.get("Authorization", "")
    if not encabezado.startswith("Bearer ") or len(encabezado) <= len("Bearer "):
        return error(401, "Falta el encabezado Authorization: Bearer <llave>.")
    return None


@app.get("/salud")
def salud():
    return jsonify(estado="ok")


# ---------------------------------------------------------------- Open mHealth
@app.get("/openmhealth/v1/dataPoints")
def puntos_de_datos():
    esquema = request.args.get("schema", "")
    usuario = request.args.get("usuario", "")
    try:
        dias = min(max(int(request.args.get("dias", "1")), 1), 30)
    except ValueError:
        return error(400, "'dias' debe ser un entero entre 1 y 30.")
    if esquema not in METRICAS:
        return error(400, f"Esquema no soportado. Use uno de: {', '.join(METRICAS)}.")
    if not usuario or len(usuario) > 64:
        return error(400, "Parámetro 'usuario' obligatorio.")

    campo, unidad, minimo, maximo, atipico = METRICAS[esquema]
    semilla = int(hashlib.sha256(f"{usuario}:{esquema}".encode()).hexdigest()[:16], 16)
    # Datos simulados reproducibles a partir de la semilla; no tienen uso criptográfico.
    azar = random.Random(semilla)  # nosec B311
    por_dia = 24 if esquema in ("heart-rate", "oxygen-saturation") else 1
    ahora = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    puntos = []
    for i in range(dias * por_dia):
        momento = ahora - timedelta(hours=i) if por_dia == 24 else ahora - timedelta(days=i)
        valor = atipico if azar.random() < 0.05 else azar.randint(minimo, maximo)
        puntos.append(
            {
                "header": {
                    "id": str(uuid.UUID(int=azar.getrandbits(128))),
                    "creation_date_time": momento.isoformat(),
                    "schema_id": {"namespace": "omh", "name": esquema, "version": "simulado"},
                },
                "body": {campo: {"value": valor, "unit": unidad}, "effective_time_frame": {"date_time": momento.isoformat()}},
            }
        )
    return jsonify(puntos)
