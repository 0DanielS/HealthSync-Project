"""Panel de administración: revisión manual de solicitudes de profesionales."""
from flask import Blueprint, abort, current_app, jsonify, send_file

from . import correo, validacion
from .db import conexion, confirmar, consultar, ejecutar, ejecutar_filas
from .seguridad import rol_requerido
from .servicios.archivos import ruta_imagen
from .servicios.cuentas import activar_cuenta

bp = Blueprint("admin", __name__, url_prefix="/api/admin")

_MIMETYPES = {"png": "image/png", "jpg": "image/jpeg"}


def _profesional_o_404(id_cuenta: int) -> dict:
    """Solo se actúa sobre profesionales: cualquier otro id (paciente, admin) no existe para el panel."""
    fila = consultar(
        "SELECT c.id, c.nombre, c.email, c.estado, c.email_verificado_en, p.foto_tarjeta FROM cuentas c "
        "LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id WHERE c.id = %s AND c.rol = 'profesional'",
        (id_cuenta,),
        uno=True,
    )
    if not fila:
        abort(404, description="Solicitud no encontrada.")
    return fila


@bp.get("/solicitudes")
@rol_requerido("admin")
def solicitudes():
    filas = consultar(
        "SELECT c.id, c.nombre, c.email, c.fecha_nacimiento, c.creado_en, c.email_verificado_en, "
        "p.numero_tarjeta, p.especialidad, p.foto_tarjeta FROM cuentas c "
        "LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.rol = 'profesional' AND c.estado = 'pendiente' ORDER BY c.id"
    )
    return jsonify(
        solicitudes=[
            {
                "id": f["id"],
                "nombre": f["nombre"],
                "email": f["email"],
                "fecha_nacimiento": f["fecha_nacimiento"].isoformat() if f["fecha_nacimiento"] else None,
                "numero_tarjeta": f["numero_tarjeta"],
                "especialidad": f["especialidad"],
                "tiene_foto": bool(f["foto_tarjeta"]),
                "correo_verificado": f["email_verificado_en"] is not None,
                "creado_en": f["creado_en"].strftime("%Y-%m-%dT%H:%M:%SZ") if f["creado_en"] else None,
            }
            for f in filas
        ]
    )


@bp.get("/solicitudes/<int:id_cuenta>/foto")
@rol_requerido("admin")
def foto(id_cuenta):
    nombre = _profesional_o_404(id_cuenta)["foto_tarjeta"]
    if not nombre:
        abort(404, description="La solicitud no tiene foto.")
    ruta = ruta_imagen(nombre)
    if not ruta.is_file():
        abort(404, description="Archivo no encontrado.")
    return send_file(ruta, mimetype=_MIMETYPES[ruta.suffix.lstrip(".")])


@bp.post("/solicitudes/<int:id_cuenta>/aprobar")
@rol_requerido("admin")
def aprobar(id_cuenta):
    cuenta = _profesional_o_404(id_cuenta)
    if cuenta["estado"] == "pendiente" and cuenta["email_verificado_en"] is None:
        return jsonify(error="El profesional aún no ha confirmado su correo."), 409
    if not activar_cuenta(id_cuenta):
        return jsonify(error="La solicitud ya no está pendiente."), 409
    return jsonify(mensaje="Profesional aprobado.")


@bp.post("/solicitudes/<int:id_cuenta>/rechazar")
@rol_requerido("admin")
def rechazar(id_cuenta):
    motivo = validacion.texto(validacion.cuerpo(), "motivo", max_len=255, min_len=1)
    cuenta = _profesional_o_404(id_cuenta)
    try:
        # El WHERE estado='pendiente' evita pisar una aprobación concurrente.
        if not ejecutar_filas(
            "UPDATE cuentas SET estado = 'rechazado' WHERE id = %s AND estado = 'pendiente' AND rol = 'profesional'",
            (id_cuenta,),
        ):
            conexion().rollback()
            return jsonify(error="La solicitud ya no está pendiente."), 409
        ejecutar("UPDATE perfiles_profesionales SET motivo_rechazo = %s WHERE cuenta_id = %s", (motivo, id_cuenta))
        confirmar()
    except Exception:
        conexion().rollback()
        raise
    if not correo.enviar(
        cuenta["email"], "Solicitud rechazada", f"Hola {cuenta['nombre']}. Su solicitud fue rechazada. Motivo: {motivo}"
    ):
        current_app.logger.warning("No se pudo notificar el rechazo de la cuenta %s", id_cuenta)
    return jsonify(mensaje="Solicitud rechazada.")
