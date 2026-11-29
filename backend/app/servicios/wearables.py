"""Importación de métricas de wearables desde la API externa (estilo Open mHealth)."""
import logging
import math
from datetime import datetime, timezone

from .. import api_externa
from ..api_externa import ErrorApiExterna
from ..db import consultar, ejecutar_filas

registro = logging.getLogger(__name__)

TIPOS: tuple[str, ...] = ("heart-rate", "step-count", "oxygen-saturation", "sleep-duration")


def _a_utc_naive(texto: str) -> datetime:
    """La API entrega offset (+00:00); la base guarda DATETIME naive en UTC."""
    if texto[-1:] in ("z", "Z"):
        texto = texto[:-1] + "+00:00"
    momento = datetime.fromisoformat(texto)
    if momento.tzinfo is None:
        raise ValueError("fecha sin zona horaria")
    return momento.astimezone(timezone.utc).replace(tzinfo=None)


def normalizar(tipo: str, punto: dict) -> tuple[str, float, str, datetime, str]:
    """Convierte un punto de la API en (tipo, valor, unidad, medido_en_utc_naive, origen_id).

    Lanza ValueError si al punto le falta algo esperado: el llamador lo descarta.
    """
    if tipo not in TIPOS:
        raise ValueError(f"tipo desconocido: {tipo}")
    try:
        medicion = punto["body"][tipo.replace("-", "_")]
        valor = float(medicion["value"])
        unidad = str(medicion["unit"])
        medido_en = _a_utc_naive(punto["body"]["effective_time_frame"]["date_time"])
        origen_id = str(punto["header"]["id"])
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"punto mal formado: {error!r}") from error
    if not math.isfinite(valor) or abs(valor) >= 1_000_000:
        raise ValueError("valor fuera de rango")
    if not unidad or len(unidad) > 20 or not origen_id or len(origen_id) > 64:
        raise ValueError("unidad o id inválidos")
    return tipo, valor, unidad, medido_en, origen_id


def _puntos(tipo: str, paciente_id: int, dias: int) -> list:
    respuesta = api_externa.get(
        api_externa.url("dataPoints"),
        params={"schema": tipo, "usuario": str(paciente_id), "dias": dias},
    )
    if respuesta.status_code != 200:
        raise ErrorApiExterna(f"La API externa respondió {respuesta.status_code}")
    try:
        datos = respuesta.json()
    except ValueError as error:
        raise ErrorApiExterna("La API externa devolvió JSON inválido") from error
    if not isinstance(datos, list):
        raise ErrorApiExterna("La API externa devolvió un formato inesperado")
    return datos


def sincronizar_paciente(paciente_id: int, dias: int = 7) -> int:
    """Inserta métricas nuevas (idempotente por origen_id). No hace commit; el llamador confirma."""
    nuevas = 0
    for tipo in TIPOS:
        for punto in _puntos(tipo, paciente_id, dias):
            try:
                fila = normalizar(tipo, punto)
            except ValueError as error:
                # Un punto malo no debe tumbar la sincronización completa.
                registro.warning("Punto descartado (paciente %s, %s): %s", paciente_id, tipo, error)
                continue
            nuevas += ejecutar_filas(
                "INSERT IGNORE INTO metricas (paciente_id, tipo, valor, unidad, medido_en, origen_id) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (paciente_id, *fila),
            )
    ejecutar_filas(
        "UPDATE dispositivos SET ultima_sincronizacion = %s WHERE paciente_id = %s",
        (datetime.now(timezone.utc).replace(tzinfo=None), paciente_id),
    )
    return nuevas


def pacientes_con_dispositivo() -> list[int]:
    filas = consultar(
        "SELECT d.paciente_id FROM dispositivos d JOIN cuentas c ON c.id = d.paciente_id "
        "WHERE c.rol = 'paciente' AND c.estado = 'activo' ORDER BY d.paciente_id"
    )
    return [f["paciente_id"] for f in filas]
