from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request

from ..security import require_secret
from ..services import lobbypms, pricing, validation

bp = Blueprint("cotizar", __name__)


def fail(error: str, message: str):
    """Error controlado. Se responde 200 con ok:false para que el agente de GHL pueda leer el cuerpo."""
    return jsonify({
        "ok": False,
        "error": error,
        "message": message,
        "available_cabins": [],
        "unavailable_cabins": [],
        "unavailable_details": [],
    })


@bp.post("/cotizar")
@require_secret
def cotizar():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("INVALID_JSON", "El cuerpo debe ser un JSON.")

    today = datetime.now(ZoneInfo(current_app.config["TIMEZONE"])).date()
    stay, error = validation.validate(payload, today)
    if error:
        return fail(*error)

    try:
        rows = lobbypms.fetch_availability(current_app.config, stay.check_in, stay.check_out)
    except lobbypms.LobbyError as exc:
        current_app.logger.warning("LobbyPMS no respondió bien: %s", exc)
        return fail("LOBBYPMS_ERROR", str(exc))

    return jsonify(pricing.compute_quote(rows, stay))
