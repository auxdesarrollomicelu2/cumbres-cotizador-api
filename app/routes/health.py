import requests
from flask import Blueprint, jsonify

from ..security import require_secret

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    return jsonify({"ok": True})


@bp.get("/ip")
@require_secret
def egress_ip():
    """IP pública de salida de este servicio: la que debe autorizar LobbyPMS."""
    try:
        response = requests.get("https://api.ipify.org?format=json", timeout=10)
        return jsonify(response.json())
    except (requests.RequestException, ValueError) as exc:
        return jsonify({"ok": False, "error": "IP_LOOKUP_FAILED", "message": type(exc).__name__}), 502
