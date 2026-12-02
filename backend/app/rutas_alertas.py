"""Reglas de alerta del paciente en sesión y su historial de disparos."""
from datetime import datetime

from flask import Blueprint, abort, jsonify, session

from . import validacion
from .db import conexion, confirmar, consultar, ejecutar, ejecutar_filas
from .seguridad import cuenta_activa_requerida, rol_requerido
from .servicios.alertas import profesional_vinculado
from .servicios.wearables import TIPOS

bp = Blueprint("alertas", __name__, url_prefix="/api/alertas")

OPERADORES = ("mayor", "menor")
MAX_UMBRAL = 100000
MAX_DISPAROS = 100
# Tope por paciente: cada alerta puede generar correos, así que limita el volumen que se puede provocar.
MAX_ALERTAS = 20

_SELECT_ALERTA = "SELECT id, tipo, operador, umbral, notificar_profesional, profesional_id, activa FROM alertas "


def _iso(momento: datetime) -> str:
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _alerta_json(f: dict) -> dict:
    return {
        "id": f["id"],
        "tipo": f["tipo"],
        "operador": f["operador"],
        "umbral": float(f["umbral"]),
        "notificar_profesional": bool(f["notificar_profesional"]),
        "profesional_id": f["profesional_id"],
        "activa": bool(f["activa"]),
    }


def _obtener(alerta_id: int, paciente_id: int) -> dict:
    """Solo alertas propias: una ajena responde 404 igual que una inexistente."""
    fila = consultar(_SELECT_ALERTA + "WHERE id = %s AND paciente_id = %s", (alerta_id, paciente_id), uno=True)
    if not fila:
        abort(404, description="Alerta no encontrada.")
    return fila


@bp.get("")
@rol_requerido("paciente")
def listar():
    filas = consultar(_SELECT_ALERTA + "WHERE paciente_id = %s ORDER BY id DESC", (session["id_cuenta"],))
    return jsonify(alertas=[_alerta_json(f) for f in filas])


@bp.post("")
@rol_requerido("paciente")
def crear():
    cuenta_activa_requerida()
    datos = validacion.cuerpo()
    tipo = validacion.opcion(datos, "tipo", TIPOS)
    operador = validacion.opcion(datos, "operador", OPERADORES)
    umbral = round(validacion.numero(datos, "umbral", minimo=0, maximo=MAX_UMBRAL), 2)
    notificar = validacion.booleano(datos, "notificar_profesional")
    profesional_id = None
    if notificar:
        profesional_id = validacion.entero(datos, "profesional_id", minimo=1, maximo=2**63 - 1)
        if not profesional_vinculado(session["id_cuenta"], profesional_id):
            abort(400, description="El profesional no tiene una cita vigente con usted.")
    try:
        # Se serializa por paciente: sin el bloqueo, peticiones simultáneas podrían pasar el tope.
        consultar("SELECT id FROM cuentas WHERE id = %s FOR UPDATE", (session["id_cuenta"],), uno=True)
        total = consultar(
            "SELECT COUNT(*) AS n FROM alertas WHERE paciente_id = %s FOR SHARE", (session["id_cuenta"],), uno=True
        )["n"]
        if total >= MAX_ALERTAS:
            conexion().rollback()
            return jsonify(error=f"Máximo {MAX_ALERTAS} alertas por paciente."), 409
        nuevo_id = ejecutar(
            "INSERT INTO alertas (paciente_id, tipo, operador, umbral, notificar_profesional, profesional_id) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (session["id_cuenta"], tipo, operador, umbral, notificar, profesional_id),
        )
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return jsonify(alerta=_alerta_json(_obtener(nuevo_id, session["id_cuenta"]))), 201


@bp.put("/<int:alerta_id>")
@rol_requerido("paciente")
def cambiar_estado(alerta_id):
    cuenta_activa_requerida()
    datos = validacion.cuerpo()
    if "activa" not in datos:
        abort(400, description="El campo 'activa' es obligatorio.")
    activa = validacion.booleano(datos, "activa")
    _obtener(alerta_id, session["id_cuenta"])
    ejecutar_filas(
        "UPDATE alertas SET activa = %s WHERE id = %s AND paciente_id = %s", (activa, alerta_id, session["id_cuenta"])
    )
    confirmar()
    return jsonify(alerta=_alerta_json(_obtener(alerta_id, session["id_cuenta"])))


@bp.delete("/<int:alerta_id>")
@rol_requerido("paciente")
def borrar(alerta_id):
    cuenta_activa_requerida()
    if not ejecutar_filas("DELETE FROM alertas WHERE id = %s AND paciente_id = %s", (alerta_id, session["id_cuenta"])):
        abort(404, description="Alerta no encontrada.")
    confirmar()
    return "", 204


@bp.get("/disparos")
@rol_requerido("paciente")
def disparos():
    filas = consultar(
        "SELECT d.id, d.alerta_id, a.tipo, a.operador, a.umbral, m.valor, m.medido_en, d.disparada_en "
        "FROM alertas_disparadas d JOIN alertas a ON a.id = d.alerta_id JOIN metricas m ON m.id = d.metrica_id "
        "WHERE a.paciente_id = %s ORDER BY d.id DESC LIMIT %s",
        (session["id_cuenta"], MAX_DISPAROS),
    )
    return jsonify(
        disparos=[
            {
                "id": f["id"],
                "alerta_id": f["alerta_id"],
                "tipo": f["tipo"],
                "operador": f["operador"],
                "umbral": float(f["umbral"]),
                "valor": float(f["valor"]),
                "medido_en": _iso(f["medido_en"]),
                "disparada_en": _iso(f["disparada_en"]),
            }
            for f in filas
        ]
    )


@bp.get("/profesionales-vinculados")
@rol_requerido("paciente")
def profesionales_vinculados():
    filas = consultar(
        "SELECT DISTINCT c.id, c.nombre FROM citas ci JOIN cuentas c ON c.id = ci.profesional_id "
        "WHERE ci.paciente_id = %s AND ci.estado IN ('confirmada', 'completada') ORDER BY c.nombre, c.id",
        (session["id_cuenta"],),
    )
    return jsonify(profesionales=[{"id": f["id"], "nombre": f["nombre"]} for f in filas])

