import hmac
from functools import wraps

from flask import current_app, jsonify, request


def require_secret(view):
    """Exige la clave en la cabecera X-Secret (o en el campo `secret` del cuerpo JSON)."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        expected = current_app.config.get("SERVICE_SECRET", "")
        body = request.get_json(silent=True)
        from_body = body.get("secret") if isinstance(body, dict) else None
        supplied = request.headers.get("X-Secret") or from_body or ""
        # Si no hay clave configurada, nada pasa (falla cerrado).
        if not expected or not hmac.compare_digest(str(supplied).encode(), expected.encode()):
            return jsonify({"ok": False, "error": "UNAUTHORIZED"}), 401
        return view(*args, **kwargs)

    return wrapper
