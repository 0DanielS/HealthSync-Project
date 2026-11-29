"""Registro, inicio y cierre de sesión."""
from datetime import date

from flask import Blueprint, abort, current_app, jsonify, request, session

from mysql.connector.errors import IntegrityError

from . import correo, validacion
from .db import conexion, confirmar, consultar, ejecutar
from .seguridad import datos_publicos, hash_password, login_requerido, usuario_actual, verificar_password

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _datos() -> dict:
    return request.get_json(silent=True) or request.form.to_dict()


@bp.post("/registro")
def registro():
    datos = _datos()
    nombre = validacion.texto(datos, "nombre", max_len=120)
    email = validacion.email(datos)
    password = validacion.texto(datos, "password", max_len=128, min_len=8)
    # Solo los roles de registro público: así nadie se registra como admin.
    roles = current_app.config["CASO"]["roles"]
    publicos = [clave for clave, rol in roles.items() if rol.get("registro_publico")]
    rol = validacion.opcion(datos, "rol", publicos)
    fecha_nacimiento = validacion.fecha(datos, "fecha_nacimiento")
    if fecha_nacimiento > date.today():
        abort(400, description="El campo 'fecha_nacimiento' no puede ser futura.")

    if consultar("SELECT id FROM cuentas WHERE email = %s", (email,), uno=True):
        return jsonify(error="El correo ya está registrado."), 409

    estado = "pendiente" if roles[rol].get("requiere_aprobacion") else "activo"
    try:
        ejecutar(
            "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (nombre, email, hash_password(password), rol, estado, fecha_nacimiento),
        )
        confirmar()
    except IntegrityError as error:
        # Carrera: otro registro con el mismo correo entró entre la consulta y el INSERT.
        conexion().rollback()
        if error.errno != 1062:
            raise
        return jsonify(error="El correo ya está registrado."), 409

    texto = (
        "Su cuenta fue creada y quedó pendiente de aprobación."
        if estado == "pendiente"
        else "Su cuenta fue creada y ya puede iniciar sesión."
    )
    correo.enviar(email, "Registro recibido", f"Hola {nombre}. {texto}")
    return jsonify(mensaje=texto), 201


@bp.post("/ingresar")
def ingresar():
    datos = _datos()
    # Sin validar formato: un correo inválido debe dar el mismo 401 que una clave errada.
    email = str(datos.get("email", "")).strip().lower()
    password = str(datos.get("password", ""))

    cuenta = consultar("SELECT * FROM cuentas WHERE email = %s", (email,), uno=True)
    if not cuenta or not verificar_password(cuenta["password_hash"], password):
        return jsonify(error="Correo o contraseña incorrectos."), 401
    if cuenta["estado"] != "activo":
        return jsonify(error=f"La cuenta está en estado '{cuenta['estado']}'."), 403

    session.permanent = True
    session["id_cuenta"] = cuenta["id"]
    session["nombre"] = cuenta["nombre"]
    session["email"] = cuenta["email"]
    session["rol"] = cuenta["rol"]
    return jsonify(usuario=datos_publicos(cuenta))


@bp.route("/salir", methods=["GET", "POST"])
def salir():
    session.clear()
    return jsonify(mensaje="Sesión cerrada.")


@bp.get("/yo")
@login_requerido
def yo():
    return jsonify(usuario=usuario_actual())
