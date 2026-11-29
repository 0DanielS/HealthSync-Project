"""Ciclo de vida de las cuentas: activación única y códigos de referido."""
import secrets

from flask import current_app

from .. import correo
from ..db import conexion, confirmar, consultar, ejecutar_filas

_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin 0/O/1/I para evitar confusiones
PUNTOS_POR_REFERIDO = 10


def generar_codigo_referido() -> str:
    while True:
        codigo = "".join(secrets.choice(_ALFABETO) for _ in range(8))
        if not consultar("SELECT 1 AS x FROM cuentas WHERE codigo_referido = %s", (codigo,), uno=True):
            return codigo


def activar_cuenta(id_cuenta: int, *, enviar_correo: bool = True) -> bool:
    """Única vía hacia 'activo'. Idempotente: la segunda llamada devuelve False sin acreditar de nuevo."""
    codigo = generar_codigo_referido()
    try:
        # El WHERE estado='pendiente' hace de cerrojo: solo una llamada concurrente gana.
        if not ejecutar_filas(
            "UPDATE cuentas SET estado = 'activo', codigo_referido = %s WHERE id = %s AND estado = 'pendiente'",
            (codigo, id_cuenta),
        ):
            conexion().rollback()
            return False
        # Un solo UPDATE acredita al referidor y marca el crédito: sin ventana para duplicar puntos.
        ejecutar_filas(
            "UPDATE cuentas r JOIN cuentas c ON c.referido_por = r.id "
            "SET r.puntos = r.puntos + %s, c.referido_acreditado = TRUE "
            "WHERE c.id = %s AND c.referido_acreditado = FALSE AND r.estado = 'activo'",
            (PUNTOS_POR_REFERIDO, id_cuenta),
        )
        confirmar()
    except Exception:
        conexion().rollback()
        raise

    if enviar_correo:
        cuenta = consultar("SELECT nombre, email FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
        if cuenta:
            correo.enviar(cuenta["email"], "Cuenta activada", f"Hola {cuenta['nombre']}. Su cuenta fue activada.")
        else:
            current_app.logger.warning("Cuenta %s activada pero no encontrada para el correo", id_cuenta)
    return True


def codigo_referido_valido(codigo: str) -> int | None:
    fila = consultar(
        "SELECT id FROM cuentas WHERE codigo_referido = %s AND estado = 'activo'", (codigo,), uno=True
    )
    return fila["id"] if fila else None
