"""Vinculación de dispositivo wearable y consulta de métricas del paciente en sesión."""
import logging
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request, session

from . import validacion
from .api_externa import ErrorApiExterna
from .db import confirmar, conexion, consultar, ejecutar, ejecutar_filas
from .seguridad import cuenta_activa_requerida, rol_requerido
from .servicios.wearables import TIPOS, listar_metricas, resumen_metricas, sincronizar_paciente

registro = logging.getLogger(__name__)
bp = Blueprint("wearables", __name__, url_prefix="/api/wearables")

MSG_502 = "No se pudo contactar al proveedor de wearables."


def _iso(momento: datetime | None) -> str | None:
    """Los DATETIME se guardan naive en UTC: se serializan con Z."""
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ") if momento else None


def _dispositivo(paciente_id: int) -> dict | None:
    fila = consultar(
        "SELECT proveedor, identificador, vinculado_en, ultima_sincronizacion "
        "FROM dispositivos WHERE paciente_id = %s",
        (paciente_id,),
        uno=True,
    )
    if not fila:
        return None
    return {
        "proveedor": fila["proveedor"],
        "identificador": fila["identificador"],
        "vinculado_en": _iso(fila["vinculado_en"]),
        "ultima_sincronizacion": _iso(fila["ultima_sincronizacion"]),
    }


@bp.get("/dispositivo")
@rol_requerido("paciente")
def ver_dispositivo():
    return jsonify(dispositivo=_dispositivo(session["id_cuenta"]))


@bp.post("/dispositivo")
@rol_requerido("paciente")
def vincular():
    cuenta_activa_requerida()
    datos = validacion.cuerpo()
    # Los límites respetan las columnas de la tabla (proveedor 50, identificador 100).
    proveedor = validacion.texto(datos, "proveedor", max_len=50)
    identificador = validacion.texto(datos, "identificador", max_len=80)
    paciente_id = session["id_cuenta"]

    ejecutar("DELETE FROM dispositivos WHERE paciente_id = %s", (paciente_id,))
    ejecutar(
        "INSERT INTO dispositivos (paciente_id, proveedor, identificador, vinculado_en) VALUES (%s, %s, %s, %s)",
        (paciente_id, proveedor, identificador, datetime.now(timezone.utc).replace(tzinfo=None)),
    )
    confirmar()  # el dispositivo queda vinculado aunque la primera sincronización falle
    try:
        importadas = sincronizar_paciente(paciente_id)
        confirmar()
    except ErrorApiExterna:
        conexion().rollback()
        registro.exception("Falla la sincronización inicial del paciente %s", paciente_id)
        return jsonify(error=MSG_502), 502
    except Exception:
        conexion().rollback()  # p. ej. deadlock de MySQL: se limpia la transacción y se propaga
        raise
    return jsonify(dispositivo=_dispositivo(paciente_id), importadas=importadas)


@bp.delete("/dispositivo")
@rol_requerido("paciente")
def desvincular():
    cuenta_activa_requerida()
    ejecutar_filas("DELETE FROM dispositivos WHERE paciente_id = %s", (session["id_cuenta"],))
    confirmar()
    return "", 204


@bp.post("/sincronizar")
@rol_requerido("paciente")
def sincronizar():
    cuenta_activa_requerida()
    paciente_id = session["id_cuenta"]
    if not _dispositivo(paciente_id):
        return jsonify(error="No hay un dispositivo vinculado."), 409
    try:
        importadas = sincronizar_paciente(paciente_id)
        confirmar()
    except ErrorApiExterna:
        conexion().rollback()
        registro.exception("Falla la sincronización del paciente %s", paciente_id)
        return jsonify(error=MSG_502), 502
    except Exception:
        conexion().rollback()
        raise
    return jsonify(importadas=importadas, dispositivo=_dispositivo(paciente_id))


@bp.get("/metricas")
@rol_requerido("paciente")
def metricas():
    tipo = validacion.opcion(request.args, "tipo", TIPOS) if "tipo" in request.args else None
    dias = validacion.entero(request.args, "dias", minimo=1, maximo=30) if "dias" in request.args else 7
    return jsonify(metricas=listar_metricas(session["id_cuenta"], tipo, dias))


@bp.get("/resumen")
@rol_requerido("paciente")
def resumen():
    return jsonify(resumen=resumen_metricas(session["id_cuenta"]))
