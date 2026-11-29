"""Código de referido, puntos y canje por meses premium."""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, abort, jsonify, session

from .db import conexion, confirmar, consultar, ejecutar_filas
from .seguridad import login_requerido

bp = Blueprint("referidos", __name__, url_prefix="/api/referidos")

PUNTOS_CANJE = 100
DIAS_PREMIUM = 30


def _activo_requerido() -> None:
    """La sesión puede seguir viva tras suspender la cuenta: se revalida el estado."""
    fila = consultar("SELECT estado FROM cuentas WHERE id = %s", (session["id_cuenta"],), uno=True)
    if not fila or fila["estado"] != "activo":
        abort(403, description="La cuenta no está activa.")


@bp.get("")
@login_requerido
def resumen():
    _activo_requerido()
    cuenta = consultar(
        "SELECT codigo_referido, puntos, premium_hasta FROM cuentas WHERE id = %s", (session["id_cuenta"],), uno=True
    )
    total = consultar(
        "SELECT COUNT(*) AS n FROM cuentas WHERE referido_por = %s", (session["id_cuenta"],), uno=True
    )["n"]
    premium = cuenta["premium_hasta"]
    return jsonify(
        codigo=cuenta["codigo_referido"],
        puntos=cuenta["puntos"],
        premium_hasta=premium.isoformat() if premium else None,
        referidos=total,
    )


@bp.post("/canjear")
@login_requerido
def canjear():
    _activo_requerido()
    try:
        # FOR UPDATE serializa canjes simultáneos de la misma cuenta.
        cuenta = consultar(
            "SELECT puntos, premium_hasta FROM cuentas WHERE id = %s FOR UPDATE", (session["id_cuenta"],), uno=True
        )
        if cuenta["puntos"] < PUNTOS_CANJE:
            conexion().rollback()
            return jsonify(error=f"Se necesitan {PUNTOS_CANJE} puntos para canjear."), 409
        hoy = datetime.now(timezone.utc).date()
        # Si el premium sigue vigente se extiende desde su vencimiento, no desde hoy.
        base = max(hoy, cuenta["premium_hasta"]) if cuenta["premium_hasta"] else hoy
        nuevo = base + timedelta(days=DIAS_PREMIUM)
        ejecutar_filas(
            "UPDATE cuentas SET puntos = puntos - %s, premium_hasta = %s WHERE id = %s",
            (PUNTOS_CANJE, nuevo, session["id_cuenta"]),
        )
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return jsonify(puntos=cuenta["puntos"] - PUNTOS_CANJE, premium_hasta=nuevo.isoformat())
