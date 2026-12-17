"""Cliente de LobbyPMS (solo disponibilidad y tarifas por ahora)."""
from datetime import date
from typing import Any

import requests


class LobbyError(Exception):
    """Error al consultar LobbyPMS. El mensaje nunca incluye el token."""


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


def fetch_availability(config: Any, start: date, end: date) -> list:
    token = config["LOBBY_TOKEN"]
    if not token:
        raise LobbyError("LOBBY_TOKEN no está configurado")

    params = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    headers = {"Accept": "application/json"}
    if config["LOBBY_AUTH_MODE"] == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    else:
        params["api_token"] = token
    url = f"{config['LOBBY_BASE'].rstrip('/')}/available-rooms"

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
                body = response.json()
            except ValueError:
                raise LobbyError("la respuesta de LobbyPMS no es JSON")
            rows = body.get("data") if isinstance(body, dict) else body
            if not isinstance(rows, list):
                raise LobbyError("la respuesta de LobbyPMS no trae la lista de fechas")
            return rows
        last_error = f"LobbyPMS respondió {response.status_code}: {response.text[:200]}"
        if response.status_code < 500:
            break
    raise LobbyError(last_error)
