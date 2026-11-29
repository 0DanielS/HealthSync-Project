"""Saldo, historial y transferencias de créditos."""
from flask import Blueprint, abort, jsonify, session

from . import validacion
from .db import conexion, confirmar, consultar
from .seguridad import login_requerido
from .servicios import creditos

bp = Blueprint("creditos", __name__, url_prefix="/api/creditos")

MONTO_MAXIMO = 10_000


def _activo_requerido() -> None:
    """La sesión puede seguir viva tras suspender la cuenta: se revalida el estado."""
    fila = consultar("SELECT estado FROM cuentas WHERE id = %s", (session["id_cuenta"],), uno=True)
    if not fila or fila["estado"] != "activo":
        abort(403, description="La cuenta no está activa.")


def _saldo(cuenta_id: int) -> int:
    return consultar("SELECT saldo FROM cuentas WHERE id = %s", (cuenta_id,), uno=True)["saldo"]


@bp.get("")
@login_requerido
def resumen():
    _activo_requerido()
    yo = session["id_cuenta"]
    filas = consultar(
        "SELECT m.id, m.tipo, m.monto, m.cita_id, m.creado_en, c.nombre AS contraparte "
        "FROM movimientos m LEFT JOIN cuentas c ON c.id = m.contraparte_id "
        "WHERE m.cuenta_id = %s ORDER BY m.creado_en DESC, m.id DESC LIMIT 50",
        (yo,),
    )
    movimientos = [
        {
            "id": f["id"],
            "tipo": f["tipo"],
            "monto": f["monto"],
            "contraparte": f["contraparte"],
            "cita_id": f["cita_id"],
            "creado_en": f["creado_en"].isoformat() + "Z",
        }
        for f in filas
    ]
    return jsonify(saldo=_saldo(yo), movimientos=movimientos)


@bp.post("/transferir")
@login_requerido
def transferir():
    _activo_requerido()
    datos = validacion.cuerpo()
    email_destino = validacion.email(datos, "email_destino")
    monto = validacion.entero(datos, "monto", minimo=1, maximo=MONTO_MAXIMO)
    yo = session["id_cuenta"]

    destino = consultar("SELECT id, estado FROM cuentas WHERE email = %s", (email_destino,), uno=True)
    # Mismo mensaje para inexistente y no activo: no revela cuentas pendientes.
    if not destino or destino["estado"] != "activo":
        abort(404, description="Destinatario no encontrado.")
    if destino["id"] == yo:
        abort(400, description="No puede transferirse créditos a sí mismo.")

    try:
        creditos.transferir(yo, destino["id"], monto)
        confirmar()
    except creditos.SaldoInsuficiente:
        conexion().rollback()
        return jsonify(error="Saldo insuficiente."), 409
    except Exception:
        conexion().rollback()
        raise
    return jsonify(saldo=_saldo(yo))
