from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request

from ..security import require_secret
from ..services import booking, lobbypms

bp = Blueprint("reservas", __name__)

# Mensajes en español para los códigos que LobbyPMS devuelve al cancelar.
CANCEL_ERRORS = {
    "RECORD_NOT_FOUND": "No existe una reserva con ese código.",
    "UNAUTHORIZED_BOOKING": "Esa reserva no fue creada por la API, así que no se puede cancelar desde aquí.",
    "BOOKING_CHECK_IN_COMPLETE": "La reserva ya tiene check-in y no se puede cancelar.",
    "RESTRICTED_RESERVATION": "La reserva tiene pagos o cargos extra y no se puede cancelar desde la API.",
}


def fail(error: str, message: str, **extra):
    """Error controlado. Se responde 200 con ok:false para que el agente de GHL pueda leer el cuerpo."""
    return jsonify({"ok": False, "error": error, "message": message, **extra})


def _disabled():
    return fail("BOOKINGS_DISABLED", "Las reservas están deshabilitadas en este servicio.")


@bp.post("/reservar")
@require_secret
def reservar():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("INVALID_JSON", "El cuerpo debe ser un JSON.")

    config = current_app.config
    today = datetime.now(ZoneInfo(config["TIMEZONE"])).date()
    req, error = booking.validate_booking_request(payload, today)
    if error:
        return fail(*error)

    # dry_run solo LEE (consulta disponibilidad): se permite aunque las reservas estén apagadas.
    if not req.dry_run and not config["BOOKINGS_ENABLED"]:
        return _disabled()

    try:
        rows = lobbypms.fetch_availability(config, req.stay.check_in, req.stay.check_out)
    except lobbypms.LobbyError as exc:
        current_app.logger.warning("LobbyPMS no respondió bien: %s", exc)
        return fail("LOBBYPMS_ERROR", str(exc))

    plan, error = booking.build_booking(req, rows)
    if error:
        code, message, extras = error
        return fail(code, message, **extras)

    summary = {
        "cabin": plan.cabin,
        "category_id": req.category_id,
        "check_in": req.stay.check_in.isoformat(),
        "check_out": req.stay.check_out.isoformat(),
        "nights": plan.nights,
        "adults": req.stay.adults,
        "children": req.stay.children,
        "pet_count": req.stay.pet_count,
        "total_final": plan.total_final,
        "rates_per_day": plan.rates_per_day,
    }
    if req.dry_run:
        return jsonify({"ok": True, "dry_run": True, **summary, "request_preview": plan.payload})

    guard = current_app.extensions["booking_guard"]
    state, previous = guard.begin(req.key)
    if state == "done":
        return jsonify({**previous, "duplicate": True})
    if state == "running":
        return fail("REQUEST_IN_PROGRESS", "Ya hay una solicitud igual en proceso. Espera su resultado; no la repitas.")

    try:
        created = lobbypms.create_booking(config, plan.payload)
    except lobbypms.LobbyRejected as exc:
        guard.release(req.key)  # LobbyPMS no creó nada: se puede reintentar tras corregir
        current_app.logger.warning("LobbyPMS rechazó la reserva: %s %s", exc.status, exc.error_code)
        return fail("LOBBYPMS_REJECTED", str(exc), lobby_status=exc.status, lobby_error_code=exc.error_code)
    except lobbypms.LobbyUnknownState as exc:
        # No se sabe si se creó. Se recuerda el resultado para NO volver a enviar el POST.
        current_app.logger.error("Reserva en estado desconocido: %s", exc)
        response = {
            "ok": False,
            "error": "BOOKING_STATE_UNKNOWN",
            "message": "No se pudo confirmar si la reserva se creó. NO la repitas: verifica en LobbyPMS.",
            "do_not_retry": True,
            **summary,
        }
        guard.finish(req.key, response)
        return jsonify(response)
    except lobbypms.LobbyError as exc:  # p. ej. token sin configurar: no se envió nada
        guard.release(req.key)
        return fail("LOBBYPMS_ERROR", str(exc))
    except Exception:
        guard.release(req.key)
        raise

    response = {"ok": True, "booking_id": created["booking_id"], "room_id": created["room_id"], **summary}
    if created["distributed"]:
        response["needs_review"] = True
        response["booking_ids"] = [p["booking_id"] for p in created["distributed"]]
        response["message"] = "La reserva quedó repartida en varios cuartos. Debe revisarla una persona en LobbyPMS."
    guard.finish(req.key, response)
    # Sin datos personales en el registro: solo códigos, cabaña y fechas.
    current_app.logger.info("Reserva creada booking_id=%s cabin=%s %s->%s",
                            created["booking_id"], plan.cabin, summary["check_in"], summary["check_out"])
    return jsonify(response)


@bp.get("/reserva/<int:booking_id>")
@require_secret
def detalle(booking_id: int):
    try:
        data = lobbypms.get_booking(current_app.config, booking_id)
    except lobbypms.LobbyRejected as exc:
        if exc.status == 404:
            return fail("BOOKING_NOT_FOUND", "No existe una reserva con ese código.")
        return fail("LOBBYPMS_REJECTED", str(exc), lobby_status=exc.status)
    except lobbypms.LobbyError as exc:
        current_app.logger.warning("LobbyPMS no respondió bien: %s", exc)
        return fail("LOBBYPMS_ERROR", str(exc))
    return jsonify(booking.summarize_booking(data))


@bp.post("/reserva/<int:booking_id>/cancelar")
@require_secret
def cancelar(booking_id: int):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("INVALID_JSON", "El cuerpo debe ser un JSON.")
    if not current_app.config["BOOKINGS_ENABLED"]:
        return _disabled()

    reason = str(payload.get("reason") or "").strip().upper()
    if reason not in booking.CANCEL_REASONS:
        return fail("INVALID_CANCEL_REASON", "El motivo debe ser uno de: " + ", ".join(booking.CANCEL_REASONS) + ".")
    description = booking.clean_text(payload.get("description"), 200)

    try:
        lobbypms.cancel_booking(current_app.config, booking_id, reason, description)
    except lobbypms.LobbyRejected as exc:
        message = CANCEL_ERRORS.get(exc.error_code or "", str(exc))
        return fail("LOBBYPMS_REJECTED", message, lobby_status=exc.status, lobby_error_code=exc.error_code)
    except lobbypms.LobbyUnknownState as exc:
        current_app.logger.error("Cancelación en estado desconocido: %s", exc)
        return fail("CANCEL_STATE_UNKNOWN", "No se pudo confirmar la cancelación. Verifica el estado en LobbyPMS.")
    except lobbypms.LobbyError as exc:
        return fail("LOBBYPMS_ERROR", str(exc))

    current_app.logger.info("Reserva cancelada booking_id=%s motivo=%s", booking_id, reason)
    return jsonify({"ok": True, "booking_id": booking_id, "cancelled": True, "reason": reason})
