"""Alertas programadas: evaluación para el robot y registro idempotente de disparos."""
import logging
from datetime import datetime, timezone
from decimal import Decimal

from ..correo import enviar
from ..db import confirmar, conexion, consultar

registro = logging.getLogger(__name__)

# Resultados de registrar_disparo.
DISPARADA = "disparada"
YA_REGISTRADA = "ya registrada"
NO_CUMPLE = "no cumple"

_ETIQUETA_TIPO = {
    "heart-rate": "frecuencia cardíaca",
    "step-count": "pasos",
    "oxygen-saturation": "saturación de oxígeno",
    "sleep-duration": "duración del sueño",
}


def _iso(momento: datetime) -> str:
    """Los DATETIME se guardan naive en UTC: se serializan con Z."""
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _cumple(operador: str, umbral: Decimal, valor: Decimal) -> bool:
    return valor > umbral if operador == "mayor" else valor < umbral


def profesional_vinculado(paciente_id: int, profesional_id: int) -> bool:
    """Hay una cita confirmada o completada entre ambos (compartido por la ruta y el envío)."""
    return bool(
        consultar(
            "SELECT 1 AS x FROM citas WHERE paciente_id = %s AND profesional_id = %s "
            "AND estado IN ('confirmada', 'completada') LIMIT 1",
            (paciente_id, profesional_id),
            uno=True,
        )
    )


def evaluables() -> list[tuple]:
    """Una fila por alerta activa de paciente activo con su última métrica del mismo tipo.

    Una sola consulta (sin N+1): la subconsulta correlacionada usa el índice
    (paciente_id, tipo, medido_en). Se omiten las alertas cuya última métrica ya disparó, para que
    el robot no repita llamadas inútiles cada segundo; el backend sigue siendo idempotente.
    """
    filas = consultar(
        "SELECT a.id AS alerta_id, a.operador, a.umbral, m.id AS metrica_id, m.valor "
        "FROM alertas a "
        "JOIN cuentas c ON c.id = a.paciente_id AND c.rol = 'paciente' AND c.estado = 'activo' "
        "JOIN metricas m ON m.id = ("
        "  SELECT m2.id FROM metricas m2 WHERE m2.paciente_id = a.paciente_id AND m2.tipo = a.tipo "
        "  ORDER BY m2.medido_en DESC, m2.id DESC LIMIT 1) "
        "WHERE a.activa = TRUE "
        "AND NOT EXISTS (SELECT 1 FROM alertas_disparadas d WHERE d.alerta_id = a.id AND d.metrica_id = m.id) "
        "ORDER BY a.id"
    )
    return [(f["alerta_id"], f["operador"], f["umbral"], f["metrica_id"], f["valor"]) for f in filas]


def registrar_disparo(alerta_id: int, metrica_id: int) -> str:
    """Valida, registra una sola vez y avisa. Devuelve DISPARADA, YA_REGISTRADA o NO_CUMPLE.

    Se revalida todo aquí porque el token del robot filtrado no debe permitir correos arbitrarios.
    """
    alerta = consultar(
        "SELECT a.id, a.paciente_id, a.tipo, a.operador, a.umbral, a.notificar_profesional, a.profesional_id, "
        "c.nombre AS nombre_paciente, c.email AS email_paciente "
        "FROM alertas a JOIN cuentas c ON c.id = a.paciente_id "
        "WHERE a.id = %s AND a.activa = TRUE AND c.rol = 'paciente' AND c.estado = 'activo'",
        (alerta_id,),
        uno=True,
    )
    metrica = consultar(
        "SELECT id, paciente_id, tipo, valor, medido_en FROM metricas WHERE id = %s", (metrica_id,), uno=True
    )
    if (
        not alerta
        or not metrica
        or metrica["paciente_id"] != alerta["paciente_id"]
        or metrica["tipo"] != alerta["tipo"]
        or not _cumple(alerta["operador"], alerta["umbral"], metrica["valor"])
    ):
        conexion().rollback()
        return NO_CUMPLE

    cursor = conexion().cursor()
    try:
        # ON DUPLICATE KEY solo absorbe el duplicado; INSERT IGNORE ocultaría también errores de datos.
        cursor.execute(
            "INSERT INTO alertas_disparadas (alerta_id, metrica_id, disparada_en) VALUES (%s, %s, %s) "
            "ON DUPLICATE KEY UPDATE id = id",
            (alerta_id, metrica_id, datetime.now(timezone.utc).replace(tzinfo=None)),
        )
        # lastrowid solo es distinto de cero cuando se insertó una fila nueva.
        nueva = cursor.rowcount == 1 and bool(cursor.lastrowid)
    finally:
        cursor.close()
    confirmar()
    if not nueva:
        return YA_REGISTRADA

    # Los correos salen después del commit: si SMTP falla o tarda, el disparo ya quedó registrado.
    _notificar(alerta, metrica)
    return DISPARADA


def _notificar(alerta: dict, metrica: dict) -> None:
    tipo = _ETIQUETA_TIPO.get(alerta["tipo"], alerta["tipo"])
    detalle = (
        f"Tipo: {tipo} ({alerta['tipo']})\n"
        f"Condición: {alerta['operador']} que {alerta['umbral']:.2f}\n"
        f"Valor medido: {metrica['valor']:.2f}\n"
        f"Medido en (UTC): {_iso(metrica['medido_en'])}\n"
    )
    asunto = f"Alerta de salud: {tipo}"
    enviar(
        alerta["email_paciente"],
        asunto,
        f"Hola {alerta['nombre_paciente']},\n\nSe disparó una de tus alertas.\n{detalle}",
    )
    # El vínculo se revalida al enviar: si el paciente canceló la cita, el profesional ya no debe enterarse.
    if (
        alerta["notificar_profesional"]
        and alerta["profesional_id"] is not None
        and profesional_vinculado(alerta["paciente_id"], alerta["profesional_id"])
    ):
        profesional = consultar(
            "SELECT email, nombre FROM cuentas WHERE id = %s AND rol = 'profesional' AND estado = 'activo'",
            (alerta["profesional_id"],),
            uno=True,
        )
        if profesional:
            # R19: el paciente activó notificar_profesional y la alerta no sirve sin la lectura; por eso
            # el correo lleva tipo, condición, valor y hora (UTC) más el nombre del paciente, nada más.
            enviar(
                profesional["email"],
                f"Alerta de salud de su paciente {alerta['nombre_paciente']}: {tipo}",
                f"Hola {profesional['nombre']},\n\nSe disparó una alerta de {alerta['nombre_paciente']}.\n{detalle}",
            )
