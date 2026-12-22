import logging

from flask import Flask, jsonify

from .config import load_config


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(load_config())
    if test_config:
        app.config.update(test_config)

    # INFO como máximo: a nivel DEBUG las librerías HTTP podrían registrar la URL con el token.
    logging.basicConfig(level=logging.INFO)

    from .routes import cotizar, health, reservas, ui
    from .services.idempotency import IdempotencyGuard

    # Una por aplicación (no global): cada app de pruebas empieza limpia.
    app.extensions["booking_guard"] = IdempotencyGuard()

    app.register_blueprint(health.bp)
    app.register_blueprint(cotizar.bp)
    app.register_blueprint(reservas.bp)
    app.register_blueprint(ui.bp)

    @app.errorhandler(404)
    def not_found(_):
        return jsonify({"ok": False, "error": "NOT_FOUND"}), 404

    @app.errorhandler(405)
    def not_allowed(_):
        return jsonify({"ok": False, "error": "METHOD_NOT_ALLOWED"}), 405

    @app.errorhandler(Exception)
    def unexpected(exc):
        app.logger.exception("Error no controlado: %s", type(exc).__name__)
        return jsonify({"ok": False, "error": "INTERNAL_ERROR",
                        "message": "Error interno del servicio."}), 500

    return app
