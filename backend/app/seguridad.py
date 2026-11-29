"""Utilidades de autenticación y autorización."""
from functools import wraps

from flask import abort, session
from werkzeug.security import check_password_hash, generate_password_hash


def hash_password(password: str) -> str:
    """Hash con sal y costo (scrypt por defecto en Werkzeug); MD5 se rompe en segundos."""
    return generate_password_hash(password)


def verificar_password(hash_guardado: str, password: str) -> bool:
    return check_password_hash(hash_guardado, password)


def datos_publicos(cuenta: dict) -> dict:
    """Solo lo que el cliente puede ver: nunca password_hash ni estado interno."""
    return {k: cuenta[k] for k in ("id", "nombre", "email", "rol")}


def usuario_actual():
    if "id_cuenta" not in session:
        return None
    return {
        "id": session["id_cuenta"],
        "nombre": session.get("nombre"),
        "email": session.get("email"),
        "rol": session.get("rol"),
    }


def login_requerido(vista):
    @wraps(vista)
    def envoltura(*args, **kwargs):
        if usuario_actual() is None:
            abort(401)
        return vista(*args, **kwargs)

    return envoltura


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
