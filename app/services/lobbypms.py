"""Cliente de LobbyPMS: disponibilidad (lectura) y reservas (lectura y escritura).

Reglas de este módulo:
- Ningún mensaje de error incluye el token.
- Las LECTURAS (GET) reintentan una vez ante error de red o 5xx.
- Las ESCRITURAS (POST) NUNCA se reintentan: si no se sabe si LobbyPMS aplicó el cambio,
  un reintento podría duplicarlo. Ese caso se señala con LobbyUnknownState.
"""
import re
from datetime import date
from typing import Any, Optional

import requests


class LobbyError(Exception):
    """Error al consultar LobbyPMS. El mensaje nunca incluye el token."""


class LobbyRejected(LobbyError):
    """LobbyPMS respondió 4xx: rechazó la solicitud, así que NO se creó ni cambió nada."""

    def __init__(self, message: str, status: int, error_code: Optional[str] = None):
        super().__init__(message)
        self.status = status
        self.error_code = error_code


class LobbyUnknownState(LobbyError):
    """No se sabe si la escritura se aplicó (timeout, red, 5xx o respuesta ilegible). NO reintentar."""


_ERROR_CODE = re.compile(r"^[A-Z][A-Z_]{2,39}$")
_TEXT_MAX = 200


def _base_url(config: Any) -> str:
    return config["LOBBY_BASE"].rstrip("/")


def _require_token(config: Any) -> str:
    token = config["LOBBY_TOKEN"]
    if not token:
        raise LobbyError("LOBBY_TOKEN no está configurado")
    return token


def _safe_text(value: Any, token: str) -> str:
    """Texto corto y sin el token, para mensajes que vienen de LobbyPMS."""
    return str(value).replace(token, "***")[:_TEXT_MAX]


def validate_availability_shape(rows: list) -> list:
    """Revisa que `rows` tenga la forma que espera pricing.compute_quote.

    Devuelve una lista de problemas en texto (vacía = forma correcta). No lanza
    excepciones ni toca la red: sirve tanto para diagnóstico como para pruebas.
    """
    problems = []
    if not rows:
        return ["la lista de fechas viene vacía"]
    for i, row in enumerate(rows):
        where = f"fila {i}"
        if not isinstance(row, dict):
            problems.append(f"{where}: no es un objeto")
            continue
        if not row.get("date"):
            problems.append(f"{where}: falta `date`")
        categories = row.get("categories")
        if not isinstance(categories, list) or not categories:
            problems.append(f"{where} ({row.get('date')}): `categories` ausente o vacía")
            continue
        for cat in categories:
            name = f"{where} categoría {cat.get('category_id') if isinstance(cat, dict) else '?'}"
            if not isinstance(cat, dict):
                problems.append(f"{where}: una categoría no es un objeto")
                continue
            if cat.get("category_id") is None:
                problems.append(f"{name}: falta `category_id`")
            if cat.get("available_rooms") is None:
                problems.append(f"{name}: falta `available_rooms`")
            has_prices = bool(cat.get("prices")) or any(
                isinstance(p, dict) and p.get("prices") for p in cat.get("plans") or []
            )
            if not has_prices:
                problems.append(f"{name}: sin `prices` ni `plans[].prices`")
    return problems


def _get_json(config: Any, path: str, params: Optional[dict] = None) -> Any:
    """GET con el token según LOBBY_AUTH_MODE. Un reintento ante error de red o 5xx."""
    token = _require_token(config)
    params = dict(params or {})
    headers = {"Accept": "application/json"}
    if config["LOBBY_AUTH_MODE"] == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    else:
        params["api_token"] = token
    url = f"{_base_url(config)}/{path}"

    last_error = "sin respuesta"
    for _ in range(2):  # un reintento ante errores de red o 5xx
        try:
            response = requests.get(url, params=params, headers=headers, timeout=config["LOBBY_TIMEOUT"])
        except requests.RequestException as exc:
            # Solo el tipo de error: el texto de la excepción puede traer la URL con el token.
            last_error = f"error de red: {type(exc).__name__}"
            continue
        if response.status_code == 200:
            try:
                return response.json()
            except ValueError:
                raise LobbyError("la respuesta de LobbyPMS no es JSON")
        last_error = f"LobbyPMS respondió {response.status_code}: {_safe_text(response.text, token)}"
        if response.status_code < 500:
            raise LobbyRejected(last_error, response.status_code)
    raise LobbyError(last_error)


def _post_json(config: Any, path: str, body: dict) -> dict:
    """POST con el token. SIN reintentos. Éxito = 200 o 201 con un objeto JSON.

    Según la documentación de LobbyPMS el token va en el cuerpo JSON (`api_token`);
    con LOBBY_AUTH_MODE=bearer va en la cabecera Authorization.
    """
    token = _require_token(config)
    body = dict(body)
    headers = {"Accept": "application/json"}
    if config["LOBBY_AUTH_MODE"] == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    else:
        body["api_token"] = token
    url = f"{_base_url(config)}/{path}"

    try:
        response = requests.post(url, json=body, headers=headers, timeout=config["LOBBY_TIMEOUT"])
    except requests.RequestException as exc:
        raise LobbyUnknownState(f"sin confirmación de LobbyPMS ({type(exc).__name__})")

    status = response.status_code
    try:
        data = response.json()
    except ValueError:
        data = None

    if status in (200, 201):
        if not isinstance(data, dict):
            raise LobbyUnknownState(f"LobbyPMS respondió {status} con un cuerpo ilegible")
        return data
    if 400 <= status < 500:
        code = data.get("error_code") if isinstance(data, dict) else None
        code = code if isinstance(code, str) and _ERROR_CODE.match(code) else None
        detail = ""
        if isinstance(data, dict):
            detail = _safe_text(data.get("error") or data.get("code") or data.get("message") or "", token)
        raise LobbyRejected(f"LobbyPMS respondió {status}" + (f": {detail}" if detail else ""), status, code)
    raise LobbyUnknownState(f"LobbyPMS respondió {status}")


def fetch_availability(config: Any, start: date, end: date) -> list:
    body = _get_json(config, "available-rooms", {"start_date": start.isoformat(), "end_date": end.isoformat()})
    rows = body.get("data") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        raise LobbyError("la respuesta de LobbyPMS no trae la lista de fechas")
    return rows


def get_booking(config: Any, booking_id: int) -> dict:
    """Detalle de una reserva (`data` de GET /bookings/{id})."""
    body = _get_json(config, f"bookings/{int(booking_id)}")
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise LobbyError("la respuesta de LobbyPMS no trae el detalle de la reserva")
    return data


def create_booking(config: Any, payload: dict) -> dict:
    """POST /bookings. Devuelve {booking_id, room_id, distributed: [{booking_id, room_id}]}."""
    data = _post_json(config, "bookings", payload)
    booking = data.get("booking")
    if not isinstance(booking, dict) or booking.get("booking_id") is None:
        # Respuesta 2xx sin código de reserva: pudo haberse creado. No se da por fallida.
        raise LobbyUnknownState("LobbyPMS respondió con éxito pero sin el código de la reserva")
    distributed = booking.get("distributed")
    parts = [
        {"booking_id": d.get("booking_id"), "room_id": d.get("room_id")}
        for d in (distributed if isinstance(distributed, list) else [])
        if isinstance(d, dict)
    ]
    return {"booking_id": booking["booking_id"], "room_id": booking.get("room_id"), "distributed": parts}


def cancel_booking(config: Any, booking_id: int, reason: str, description: str = "") -> int:
    """POST /cancel-booking/{id}. Devuelve el id cancelado."""
    body = {"cancellation_reason": reason}
    if description:
        body["description"] = description
    data = _post_json(config, f"cancel-booking/{int(booking_id)}", body)
    if "cancel_booking" not in data:
        raise LobbyUnknownState("LobbyPMS respondió con éxito pero sin confirmar la cancelación")
    return data["cancel_booking"]
