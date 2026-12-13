"""Sesiones del lado del servidor: la cookie solo lleva un identificador que se puede revocar."""
import hashlib
import secrets

from flask import current_app

from ..db import confirmar, consultar, ejecutar, ejecutar_filas

# El último uso se reescribe como mucho una vez por minuto para no convertir cada lectura en escritura.
_REFRESCO_SEGUNDOS = 60


def _huella(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()


def abrir(cuenta_id: int) -> str:
    """Crea la sesión y devuelve el identificador que viajará en la cookie firmada."""
    sid = secrets.token_urlsafe(32)
    vigencia = int(current_app.config["PERMANENT_SESSION_LIFETIME"].total_seconds())
    ejecutar("DELETE FROM sesiones WHERE cuenta_id = %s AND expira_en <= UTC_TIMESTAMP()", (cuenta_id,))
    ejecutar(
        "INSERT INTO sesiones (id_hash, cuenta_id, creada_en, ultimo_uso, expira_en) "
        "VALUES (%s, %s, UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP() + INTERVAL %s SECOND)",
        (_huella(sid), cuenta_id, vigencia),
    )
    confirmar()
    return sid


def vigente(sid: str) -> dict | None:
    """Datos frescos de la cuenta si la sesión existe, no venció, no está inactiva y la cuenta sigue activa."""
    huella = _huella(sid)
    inactividad = int(current_app.config["SESION_INACTIVIDAD"].total_seconds())
    fila = consultar(
        "SELECT c.id, c.nombre, c.email, c.rol, "
        "s.ultimo_uso < UTC_TIMESTAMP() - INTERVAL %s SECOND AS refrescar "
        "FROM sesiones s JOIN cuentas c ON c.id = s.cuenta_id "
        "WHERE s.id_hash = %s AND s.expira_en > UTC_TIMESTAMP() "
        "AND s.ultimo_uso > UTC_TIMESTAMP() - INTERVAL %s SECOND AND c.estado = 'activo'",
        (_REFRESCO_SEGUNDOS, huella, inactividad),
        uno=True,
    )
    if fila and fila.pop("refrescar"):
        ejecutar_filas("UPDATE sesiones SET ultimo_uso = UTC_TIMESTAMP() WHERE id_hash = %s", (huella,))
    # Se cierra la transacción de esta lectura: la ruta empieza la suya con datos al día.
    confirmar()
    return fila


def cerrar(sid: str) -> None:
    ejecutar_filas("DELETE FROM sesiones WHERE id_hash = %s", (_huella(sid),))
    confirmar()
