"""Fábrica de la aplicación Flask."""
import logging

from flask import Flask, abort, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import (
    db,
    rutas_admin,
    rutas_alertas,
    rutas_auth,
    rutas_consultas,
    rutas_creditos,
    rutas_generales,
    rutas_internas,
    rutas_referidos,
    rutas_wearables,
)
from .config import cargar_configuracion


def create_app() -> Flask:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = Flask(__name__)
    app.config.update(cargar_configuracion())
    # nginx es el único salto delante del backend y sobrescribe X-Forwarded-For con la IP real del
    # cliente: se confía en un solo salto para que los límites por IP no se puedan falsear.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    app.register_blueprint(rutas_generales.bp)
    app.register_blueprint(rutas_auth.bp)
    app.register_blueprint(rutas_admin.bp)
    app.register_blueprint(rutas_internas.bp)
    app.register_blueprint(rutas_referidos.bp)
    app.register_blueprint(rutas_wearables.bp)
    app.register_blueprint(rutas_creditos.bp)
    app.register_blueprint(rutas_consultas.bp)
    app.register_blueprint(rutas_alertas.bp)
    app.teardown_appcontext(db.cerrar)

    @app.before_request
    def verificar_origen():
        """Defensa CSRF en profundidad: rechaza escrituras que el navegador marca como de otro sitio.

        Sin Origin ni Sec-Fetch-Site (curl, robots, pruebas) la petición pasa: esos clientes no
        llevan la cookie de un navegador ajeno. El robot usa /api/internal con su propio token.
        """
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return
        if not request.path.startswith("/api/") or request.path.startswith("/api/internal/"):
            return
        # Sec-Fetch-Site lo fija el navegador y una página no puede falsearlo: basta para decidir.
        sitio = request.headers.get("Sec-Fetch-Site")
        if sitio:
            if sitio not in ("same-origin", "none"):
                abort(403, description="Origen no permitido.")
            return
        # Sin Sec-Fetch-Site se compara el Origin con el origen público configurado, nunca con la
        # cabecera Host de la petición, que la controla quien la envía.
        origen = request.headers.get("Origin")
        if origen and origen != app.config["URL_PUBLICA"] and origen not in app.config["CORS_ORIGINS"]:
            abort(403, description="Origen no permitido.")

    @app.after_request
    def sin_cache(respuesta):
        # Las respuestas de la API llevan datos personales y de salud: ni el navegador ni un
        # proxy intermedio deben guardarlas.
        if request.path.startswith("/api/"):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    @app.after_request
    def cors(respuesta):
        # Solo orígenes de la lista blanca; reflejar cualquier Origin con credenciales sería inseguro.
        origen = request.headers.get("Origin")
        if origen and origen in app.config["CORS_ORIGINS"]:
            respuesta.headers["Access-Control-Allow-Origin"] = origen
            respuesta.headers["Access-Control-Allow-Credentials"] = "true"
            respuesta.headers["Access-Control-Allow-Headers"] = "Content-Type"
            respuesta.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
            respuesta.headers.add("Vary", "Origin")
        return respuesta

    @app.errorhandler(HTTPException)
    def error_http(error):
        return jsonify(error=error.description or error.name), error.code

    @app.errorhandler(Exception)
    def error_inesperado(error):
        # El detalle va al log; el cliente nunca ve trazas ni mensajes internos.
        app.logger.exception("Error no controlado")
        return jsonify(error="Error interno del servidor."), 500

    return app
