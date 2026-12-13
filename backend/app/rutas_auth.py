"""Registro, inicio y cierre de sesión."""
import re
from datetime import date

from flask import Blueprint, abort, current_app, jsonify, request, session

from mysql.connector.errors import IntegrityError

from . import correo, validacion
from .db import conexion, confirmar, consultar, ejecutar
from .servicios import archivos, cuentas, limites, sesiones
from .servicios.cuentas import activar_cuenta
from .seguridad import datos_publicos, hash_password, login_requerido, usuario_actual, verificar_password

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


_TARJETA = re.compile(r"^[A-Za-z0-9-]{4,20}$")
# Hash de relleno: si la cuenta no existe se verifica igual, para que el tiempo de respuesta
# no delate qué correos están registrados.
_HASH_RELLENO = hash_password("relleno-sin-cuenta")


MENSAJE_REGISTRO = "Registro recibido. Revise su correo y abra el enlace de confirmación para continuar."
VENTANA_REGISTRO_SEGUNDOS = 3600


def _registro_aceptado():
    """Misma respuesta para un correo nuevo y para uno ya registrado: no revela qué cuentas existen."""
    return jsonify(mensaje=MENSAJE_REGISTRO), 201


def _descartar_registro_sin_confirmar(cuenta: dict) -> None:
    """Un registro que nadie confirmó se reemplaza por el nuevo.

    Así quien controla el buzón siempre activa la cuenta con SU contraseña, y no con la que
    dejó puesta un tercero que se adelantó a registrar ese correo.
    """
    perfil = consultar(
        "SELECT foto_tarjeta FROM perfiles_profesionales WHERE cuenta_id = %s", (cuenta["id"],), uno=True
    )
    ejecutar("DELETE FROM cuentas WHERE id = %s AND email_verificado_en IS NULL", (cuenta["id"],))
    confirmar()
    if perfil and perfil["foto_tarjeta"]:
        archivos.borrar_imagen(perfil["foto_tarjeta"])


@bp.post("/registro")
def registro():
    # Única ruta que acepta multipart (sube la foto de la tarjeta profesional).
    datos = validacion.cuerpo_multipart()
    nombre = validacion.texto(datos, "nombre", max_len=120)
    email = validacion.email(datos)
    password = validacion.password(datos)
    # Solo los roles de registro público: así nadie se registra como admin.
    roles = current_app.config["CASO"]["roles"]
    publicos = [clave for clave, rol in roles.items() if rol.get("registro_publico")]
    rol = validacion.opcion(datos, "rol", publicos)
    fecha_nacimiento = validacion.fecha(datos, "fecha_nacimiento")
    if fecha_nacimiento > date.today():
        abort(400, description="El campo 'fecha_nacimiento' no puede ser futura.")

    referidor = None
    codigo = validacion.texto(datos, "codigo_referido", max_len=12, obligatorio=False).upper()
    if codigo:
        referidor = cuentas.codigo_referido_valido(codigo)
        if referidor is None:
            abort(400, description="El código de referido no es válido.")

    es_profesional = rol == "profesional"
    if es_profesional:
        numero_tarjeta = validacion.texto(datos, "numero_tarjeta", max_len=20)
        if not _TARJETA.match(numero_tarjeta):
            abort(400, description="El campo 'numero_tarjeta' solo admite letras, números y guion (4 a 20).")
        especialidad = validacion.texto(datos, "especialidad", max_len=80)

    # Tope de altas por IP: frena las cuentas desechables en serie y el envío masivo de correos.
    ip = request.remote_addr or ""
    altas, espera = limites.sumar(limites.clave("registro-ip", ip), VENTANA_REGISTRO_SEGUNDOS)
    if altas > current_app.config["REGISTRO_MAX_POR_HORA"]:
        current_app.logger.warning("Registro bloqueado por exceso de altas desde %s", ip)
        respuesta = jsonify(error="Demasiados registros desde este origen. Intente más tarde.")
        respuesta.headers["Retry-After"] = str(max(espera, 1))
        return respuesta, 429

    # El hash se calcula siempre, exista o no la cuenta, para que el tiempo de respuesta sea el mismo.
    hash_nuevo = hash_password(password)
    existente = consultar(
        "SELECT id, nombre, email_verificado_en FROM cuentas WHERE email = %s", (email,), uno=True
    )
    if existente and existente["email_verificado_en"] is not None:
        correo.enviar(
            email,
            "Intento de registro con su correo",
            f"Hola {existente['nombre']}. Alguien intentó crear una cuenta con este correo, que ya está "
            "registrado. Si fue usted, inicie sesión con su contraseña. Si no, puede ignorar este mensaje.",
        )
        return _registro_aceptado()
    if existente:
        _descartar_registro_sin_confirmar(existente)

    # La foto se valida y guarda al final de las validaciones: un 400 previo no deja archivos huérfanos.
    foto = request.files.get("foto_tarjeta") if es_profesional else None
    nombre_foto = archivos.guardar_imagen(foto) if foto and foto.filename else None

    try:
        if referidor is not None:
            # Bloqueo exclusivo del referidor antes del INSERT: la FK referido_por toma un lock
            # compartido y, junto al UPDATE de puntos, dos registros simultáneos se interbloquearían.
            consultar("SELECT id FROM cuentas WHERE id = %s FOR UPDATE", (referidor,), uno=True)
        # Toda cuenta nace 'pendiente': activar_cuenta la activa solo con el correo ya verificado.
        id_cuenta = ejecutar(
            "INSERT INTO cuentas (nombre, email, password_hash, rol, estado, fecha_nacimiento, referido_por)"
            " VALUES (%s, %s, %s, %s, 'pendiente', %s, %s)",
            (nombre, email, hash_nuevo, rol, fecha_nacimiento, referidor),
        )
        if es_profesional:
            ejecutar(
                "INSERT INTO perfiles_profesionales (cuenta_id, numero_tarjeta, especialidad, foto_tarjeta)"
                " VALUES (%s, %s, %s, %s)",
                (id_cuenta, numero_tarjeta, especialidad, nombre_foto),
            )
        confirmar()
    except IntegrityError as error:
        # Carrera: otro registro con el mismo correo entró entre la consulta y el INSERT.
        conexion().rollback()
        if nombre_foto:
            archivos.borrar_imagen(nombre_foto)
        if error.errno != 1062:
            raise
        return _registro_aceptado()
    except Exception:
        conexion().rollback()
        if nombre_foto:
            archivos.borrar_imagen(nombre_foto)
        raise

    cuentas.emitir_verificacion(id_cuenta, email, nombre)
    return _registro_aceptado()


@bp.post("/verificar")
def verificar():
    """Confirma el correo con el token del enlace. Los pacientes quedan activos; los profesionales, a la espera de aprobación."""
    token = validacion.texto(validacion.cuerpo(), "token", max_len=128)
    verificada = cuentas.verificar_correo(token)
    if verificada is None:
        return jsonify(error="El enlace de confirmación no es válido o ya venció. Regístrese de nuevo para recibir otro."), 400
    if current_app.config["CASO"]["roles"][verificada["rol"]].get("requiere_aprobacion"):
        return jsonify(mensaje="Correo confirmado. Su cuenta queda pendiente de aprobación por un administrador.")
    activar_cuenta(verificada["cuenta_id"], enviar_correo=False)
    return jsonify(mensaje="Correo confirmado. Ya puede iniciar sesión.")


@bp.post("/ingresar")
def ingresar():
    datos = validacion.cuerpo()
    # Sin validar formato: un correo inválido debe dar el mismo 401 que una clave errada.
    email = str(datos.get("email", "")).strip().lower()
    password = str(datos.get("password", ""))

    # Freno a la fuerza bruta: tope de intentos por cuenta y de fallos por IP en la misma ventana.
    # El bloqueo aplica igual a correos inexistentes, así que no revela qué cuentas existen.
    config = current_app.config
    ventana = config["LOGIN_VENTANA_SEGUNDOS"]
    ip = request.remote_addr or ""
    clave_ip = limites.clave("ingreso-ip", ip)
    clave_cuenta = limites.clave("ingreso-cuenta", email)
    fallos_ip, espera = limites.intentos(clave_ip, ventana)
    bloqueado = fallos_ip >= config["LOGIN_MAX_FALLOS_IP"]
    if not bloqueado:
        intentos_cuenta, espera = limites.sumar(clave_cuenta, ventana, tope=config["LOGIN_MAX_INTENTOS"])
        bloqueado = intentos_cuenta > config["LOGIN_MAX_INTENTOS"]
    if bloqueado:
        current_app.logger.warning("Ingreso bloqueado por exceso de intentos desde %s", ip)
        respuesta = jsonify(error="Demasiados intentos. Espere unos minutos e intente de nuevo.")
        respuesta.headers["Retry-After"] = str(max(espera, 1))
        return respuesta, 429

    cuenta = consultar("SELECT * FROM cuentas WHERE email = %s", (email,), uno=True)
    hash_guardado = cuenta["password_hash"] if cuenta else _HASH_RELLENO
    # Se evalúa siempre (sin cortocircuito) para igualar el costo con y sin cuenta.
    clave_correcta = verificar_password(hash_guardado, password)
    if not cuenta or not clave_correcta:
        limites.sumar(clave_ip, ventana)
        current_app.logger.warning("Ingreso fallido desde %s", ip)
        return jsonify(error="Correo o contraseña incorrectos."), 401
    # La clave correcta ya prueba que es el titular: quien consulta si lo aprobaron no se bloquea.
    limites.reiniciar(clave_cuenta)
    if cuenta["estado"] == "pendiente" and cuenta["email_verificado_en"] is None:
        return jsonify(error="Debe confirmar su correo antes de ingresar. Revise su buzón."), 403
    if cuenta["estado"] != "activo":
        return jsonify(error=f"La cuenta está en estado '{cuenta['estado']}'."), 403

    # Se parte de una cookie limpia y de un identificador nuevo en cada ingreso.
    session.clear()
    session.permanent = True
    session["sid"] = sesiones.abrir(cuenta["id"])
    session["id_cuenta"] = cuenta["id"]
    session["nombre"] = cuenta["nombre"]
    session["email"] = cuenta["email"]
    session["rol"] = cuenta["rol"]
    return jsonify(usuario=datos_publicos(cuenta))


@bp.post("/salir")
def salir():
    sid = session.get("sid")
    if isinstance(sid, str):
        sesiones.cerrar(sid)
    session.clear()
    return jsonify(mensaje="Sesión cerrada.")


@bp.get("/yo")
@login_requerido
def yo():
    return jsonify(usuario=usuario_actual())
