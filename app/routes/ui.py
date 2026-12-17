from flask import Blueprint, render_template

bp = Blueprint("ui", __name__)


@bp.get("/")
def index():
    """Vista de prueba del cotizador. No lleva claves: la X-Secret se escribe en la pantalla."""
    return render_template("index.html")
