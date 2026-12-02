"""Rutas de soporte y ejemplos: salud, configuración, directorio, perfil y API externa."""
from flask import Blueprint, abort, current_app, jsonify, request, session

from . import api_externa, validacion
from .db import confirmar, consultar, ejecutar
from .seguridad import cuenta_activa_requerida, datos_publicos, login_requerido

bp = Blueprint("general", __name__, url_prefix="/api")


@bp.get("/salud")
def salud():
    consultar("SELECT 1 AS ok", uno=True)
    return jsonify(estado="ok")


@bp.get("/config")
def config_publica():
    caso = current_app.config["CASO"]
    return jsonify(
        caso=caso["clave"],
        nombre=caso["nombre"],
        roles=caso["roles"],
    )


# ----------------------------------------------------------------- Directorio
@bp.get("/directorio")
def directorio():
    """Busca profesionales activos por nombre (S18: nunca expone pacientes ni admins)."""
    termino = request.args.get("q", "")
    # El término viaja como parámetro; los % se escapan para que no actúen como comodines.
    escapado = termino.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    filas = consultar(
        "SELECT c.id, c.nombre, p.especialidad FROM cuentas c "
        "LEFT JOIN perfiles_profesionales p ON p.cuenta_id = c.id "
        "WHERE c.rol = 'profesional' AND c.estado = 'activo' AND c.nombre LIKE %s ORDER BY c.nombre",
        (f"%{escapado}%",),
    )
    return jsonify(
        resultados=[{"id": f["id"], "nombre": f["nombre"], "especialidad": f["especialidad"]} for f in filas]
    )


# --------------------------------------------------------------------- Perfil
@bp.get("/cuentas/<int:id_cuenta>")
@login_requerido
def ver_cuenta(id_cuenta):
    # Anti-IDOR: solo la cuenta propia o el admin.
    if id_cuenta != session["id_cuenta"] and session.get("rol") != "admin":
        abort(403, description="No tiene permiso para ver esta cuenta.")
    cuenta = consultar("SELECT * FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    if not cuenta:
        abort(404, description="La cuenta no existe.")
    fecha = cuenta.get("fecha_nacimiento")
    return jsonify(cuenta={**datos_publicos(cuenta), "fecha_nacimiento": fecha.isoformat() if fecha else None})


@bp.put("/cuentas/<int:id_cuenta>")
@login_requerido
def actualizar_cuenta(id_cuenta):
    if id_cuenta != session["id_cuenta"]:
        abort(403, description="Solo puede editar su propia cuenta.")
    cuenta_activa_requerida()
    datos = validacion.cuerpo()
    # Lista blanca: rol, estado y demás campos nunca se toman del cliente.
    nombre = validacion.texto(datos, "nombre", max_len=120)
    ejecutar("UPDATE cuentas SET nombre = %s WHERE id = %s", (nombre, id_cuenta))
    confirmar()
    session["nombre"] = nombre
    cuenta = consultar("SELECT * FROM cuentas WHERE id = %s", (id_cuenta,), uno=True)
    return jsonify(cuenta=datos_publicos(cuenta))


# ---------------------------------------------------------------- API externa
@bp.get("/ejemplo/api-externa")
@login_requerido
def ejemplo_api_externa():
    """Consulta la API externa del caso. Ignora cualquier 'url' del cliente (S10: SSRF)."""
    caso = current_app.config["CASO"]["clave"]
    try:
        if caso == "healthsync":
            respuesta = api_externa.get(
                api_externa.url("dataPoints"),
                params={"schema": "heart-rate", "usuario": session["id_cuenta"], "dias": 1},
            )
            return jsonify(fuente="Open mHealth (simulada)", muestras=respuesta.json()[:5])
        respuesta = api_externa.post(
            api_externa.url("chat/completions"),
            {"model": "simulado/eco-1", "messages": [{"role": "user", "content": "Hola desde la plantilla"}]},
        )
        return jsonify(fuente="OpenRouter (simulada)", respuesta=respuesta.json()["choices"][0]["message"]["content"])
    except api_externa.ErrorApiExterna:
        # El detalle (URL interna, causa) solo va al log.
        current_app.logger.exception("La API externa no respondió")
        return jsonify(error="La API externa no respondió."), 502
