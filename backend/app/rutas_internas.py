"""Endpoints internos para el robot C++ (servicio "worker").

Cada petición debe traer el encabezado X-Internal-Token con el valor de WORKER_TOKEN.
Rutas del robot de validación (aprobar profesionales, sincronizar wearables) y del de alertas
(evaluables y disparo).
"""
import hmac
import logging

from flask import Blueprint, Response, abort, current_app, request

from .db import confirmar, conexion, consultar
from .servicios import alertas
from .servicios.cuentas import activar_cuenta
from .servicios.wearables import pacientes_con_dispositivo, sincronizar_paciente

registro = logging.getLogger(__name__)
bp = Blueprint("interno", __name__, url_prefix="/api/internal")


@bp.before_request
def verificar_token():
    # Comparación en tiempo constante: evita adivinar el token por tiempos de respuesta.
    recibido = request.headers.get("X-Internal-Token", "").encode()
    esperado = current_app.config["WORKER_TOKEN"].encode()
    # Token vacío = mal configurado: se cierra el acceso en vez de aceptar un encabezado vacío.
    if not esperado or not hmac.compare_digest(recibido, esperado):
        abort(401)


def _limpio(valor) -> str:
    """El formato es texto plano separado por '|': se neutralizan los separadores del contenido."""
    if valor is None:
        return ""
    return str(valor).replace("|", " ").replace("\r", " ").replace("\n", " ")


@bp.get("/profesionales/pendientes")
def profesionales_pendientes():
    """Una línea por profesional pendiente: id|tiene_foto|numero_tarjeta|especialidad|fecha_nacimiento."""
    filas = consultar(
        "SELECT c.id, c.fecha_nacimiento, p.numero_tarjeta, p.especialidad, p.foto_tarjeta FROM cuentas c "
        "LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.rol = 'profesional' AND c.estado = 'pendiente' AND c.email_verificado_en IS NOT NULL ORDER BY c.id"
    )
    lineas = [
        "|".join(
            (
                str(f["id"]),
                "1" if f["foto_tarjeta"] else "0",
                _limpio(f["numero_tarjeta"]),
                _limpio(f["especialidad"]),
                f["fecha_nacimiento"].isoformat() if f["fecha_nacimiento"] else "",
            )
        )
        for f in filas
    ]
    return Response("\n".join(lineas) + ("\n" if lineas else ""), mimetype="text/plain")


@bp.post("/profesionales/<int:id_cuenta>/aprobar")
def aprobar_profesional(id_cuenta):
    """Aprueba solo profesionales aún pendientes; la activación es idempotente."""
    es_profesional = consultar(
        "SELECT 1 AS x FROM cuentas WHERE id = %s AND rol = 'profesional'", (id_cuenta,), uno=True
    )
    if es_profesional and activar_cuenta(id_cuenta):
        return Response("aprobado", mimetype="text/plain")
    return Response("sin cambios", status=409, mimetype="text/plain")


@bp.post("/wearables/sincronizar")
def sincronizar_wearables():
    """Sincroniza a todos los pacientes con dispositivo; cada uno en su propia transacción."""
    correctos = 0
    for paciente_id in pacientes_con_dispositivo():
        try:
            sincronizar_paciente(paciente_id)
            confirmar()
            correctos += 1
        except Exception:  # un paciente fallido no debe frenar al resto
            conexion().rollback()
            registro.exception("Falla la sincronización del paciente %s", paciente_id)
    return Response(f"ok {correctos}", mimetype="text/plain")


@bp.get("/alertas/evaluables")
def alertas_evaluables():
    """Una línea por alerta activa: alerta_id|operador|umbral|metrica_id|valor (decimales planos)."""
    lineas = [
        f"{alerta_id}|{operador}|{umbral:.2f}|{metrica_id}|{valor:.2f}"
        for alerta_id, operador, umbral, metrica_id, valor in alertas.evaluables()
    ]
    return Response("\n".join(lineas) + ("\n" if lineas else ""), mimetype="text/plain")


def _id_positivo(campo: str) -> int | None:
    texto = request.form.get(campo, "")
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 18 and int(texto) > 0 else None


@bp.post("/alertas/disparar")
def alertas_disparar():
    """Registra el disparo de una alerta con una métrica; es idempotente y revalida la condición."""
    alerta_id, metrica_id = _id_positivo("alerta_id"), _id_positivo("metrica_id")
    if alerta_id is None or metrica_id is None:
        return Response("ids inválidos", status=400, mimetype="text/plain")
    resultado = alertas.registrar_disparo(alerta_id, metrica_id)
    return Response(resultado, status=409 if resultado == alertas.NO_CUMPLE else 200, mimetype="text/plain")
