"""Utilidades de autenticación y autorización."""
from functools import wraps

from flask import abort, g, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import consultar
from .servicios import sesiones


def hash_password(password: str) -> str:
    """Hash con sal y costo (scrypt por defecto en Werkzeug); MD5 se rompe en segundos."""
    return generate_password_hash(password)


def verificar_password(hash_guardado: str, password: str) -> bool:
    return check_password_hash(hash_guardado, password)


def datos_publicos(cuenta: dict) -> dict:
    """Solo lo que el cliente puede ver: nunca password_hash ni estado interno."""
    return {k: cuenta[k] for k in ("id", "nombre", "email", "rol")}


_CAMPOS_SESION = (("id_cuenta", "id"), ("nombre", "nombre"), ("email", "email"), ("rol", "rol"))


def usuario_actual():
    """Usuario de la petición, validado contra la tabla de sesiones (una vez por petición).

    La cookie firmada ya no basta: debe nombrar una sesión viva. Así cerrar sesión, la
    inactividad o suspender la cuenta invalidan de inmediato cualquier copia de la cookie.
    """
    if "usuario" in g:
        return g.usuario
    g.usuario = None
    sid = session.get("sid")
    cuenta = sesiones.vigente(sid) if isinstance(sid, str) else None
    if cuenta is None:
        if session:
            session.clear()
        return None
    # Las rutas leen session["id_cuenta"] y session["rol"]: se alinean con la base si cambiaron.
    for campo_sesion, campo_cuenta in _CAMPOS_SESION:
        if session.get(campo_sesion) != cuenta[campo_cuenta]:
            session[campo_sesion] = cuenta[campo_cuenta]
    g.usuario = cuenta
    return cuenta


def login_requerido(vista):
    @wraps(vista)
    def envoltura(*args, **kwargs):
        if usuario_actual() is None:
            abort(401)
        return vista(*args, **kwargs)

    return envoltura


def cuenta_activa_requerida() -> dict:
    """La sesión puede seguir viva tras suspender la cuenta: se revalida el estado en la BD.

    Devuelve la fila fresca de la cuenta; aborta 403 si no está activa.
    """
    fila = consultar("SELECT id, nombre, email, rol, estado FROM cuentas WHERE id = %s", (session["id_cuenta"],), uno=True)
    if not fila or fila["estado"] != "activo":
        abort(403, description="La cuenta no está activa.")
    return fila


def rol_requerido(*roles):
    """Uso: @rol_requerido("admin") debajo de la definición de la ruta."""

    def decorador(vista):
        @wraps(vista)
        def envoltura(*args, **kwargs):
            usuario = usuario_actual()
            if usuario is None:
                abort(401)
            if usuario["rol"] not in roles:
                abort(403)
            return vista(*args, **kwargs)

        return envoltura

    return decorador
