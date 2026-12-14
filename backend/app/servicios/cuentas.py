"""Ciclo de vida de las cuentas: verificación del correo, activación única y códigos de referido."""
import hashlib
import secrets

from flask import current_app

from .. import correo
from ..db import conexion, confirmar, consultar, ejecutar, ejecutar_filas

_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin 0/O/1/I para evitar confusiones
PUNTOS_POR_REFERIDO = 10


def generar_codigo_referido() -> str:
    while True:
        codigo = "".join(secrets.choice(_ALFABETO) for _ in range(8))
        if not consultar("SELECT 1 AS x FROM cuentas WHERE codigo_referido = %s", (codigo,), uno=True):
            return codigo


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def emitir_verificacion(id_cuenta: int, email: str, nombre: str) -> None:
    """Envía al buzón el enlace de confirmación; invalida los enlaces anteriores de la cuenta."""
    token = secrets.token_urlsafe(32)
    horas = current_app.config["VERIFICACION_HORAS"]
    ejecutar_filas("DELETE FROM verificaciones_correo WHERE cuenta_id = %s", (id_cuenta,))
    ejecutar(
        "INSERT INTO verificaciones_correo (token_hash, cuenta_id, expira_en) "
        "VALUES (%s, %s, UTC_TIMESTAMP() + INTERVAL %s HOUR)",
        (_huella(token), id_cuenta, horas),
    )
    confirmar()
    # El token va en el fragmento (#): el navegador no lo envía al servidor ni queda en sus registros.
    enlace = f"{current_app.config['URL_PUBLICA']}/verificar#token={token}"
    correo.enviar(
        email,
        "Confirme su correo",
        f"Hola {nombre}. Para terminar su registro abra este enlace (vence en {horas} horas): {enlace}\n"
        "Si usted no pidió esta cuenta, ignore este mensaje.",
    )


def verificar_correo(token: str) -> dict | None:
    """Marca el correo como verificado. Devuelve {cuenta_id, rol} o None si el token no vale."""
    try:
        fila = consultar(
            "SELECT v.cuenta_id, c.rol FROM verificaciones_correo v JOIN cuentas c ON c.id = v.cuenta_id "
            "WHERE v.token_hash = %s AND v.expira_en > UTC_TIMESTAMP() FOR UPDATE",
            (_huella(token),),
            uno=True,
        )
        if not fila:
            conexion().rollback()
            return None
        ejecutar_filas(
            "UPDATE cuentas SET email_verificado_en = UTC_TIMESTAMP() WHERE id = %s AND email_verificado_en IS NULL",
            (fila["cuenta_id"],),
        )
        ejecutar_filas("DELETE FROM verificaciones_correo WHERE cuenta_id = %s", (fila["cuenta_id"],))
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    return fila


def activar_cuenta(id_cuenta: int, *, enviar_correo: bool = True) -> bool:
    """Única vía hacia 'activo'. Idempotente: la segunda llamada devuelve False sin acreditar de nuevo.

    Exige el correo verificado: sin eso no hay cuenta activa ni puntos para el referidor, sea
    cual sea el camino (registro de paciente, panel del administrador o robot de validación).
    """
    codigo = generar_codigo_referido()
    try:
        # El WHERE estado='pendiente' hace de cerrojo: solo una llamada concurrente gana.
        if not ejecutar_filas(
            "UPDATE cuentas SET estado = 'activo', codigo_referido = %s "
            "WHERE id = %s AND estado = 'pendiente' AND email_verificado_en IS NOT NULL",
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
