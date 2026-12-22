"""Armado de una reserva (sin red): validación del pedido, precio por noche y cuerpo para LobbyPMS.

Principios:
- El total NUNCA lo manda el cliente: se recalcula aquí con la disponibilidad de LobbyPMS.
- `rates_per_day` suma exactamente el total cotizado (hospedaje + niños + mascotas), de modo que
  la reserva en LobbyPMS queda con el mismo valor que se le dijo al huésped.
- Datos del huésped (opción A): solo `holder_name`; teléfono, correo y edades de los niños van en `note`.
"""
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from . import pricing, validation

CANCEL_REASONS = {
    "NS": "No show",
    "RC": "Cambio de habitación",
    "RE": "Errores en el registro",
    "TTC": "Cancelación oportuna del cliente",
    "CC": "Cliente sin comunicación",
    "OTH": "Otros",
}

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_text(value, limit: int) -> str:
    """Texto de una línea, sin caracteres de control ni espacios repetidos."""
    return re.sub(r"\s+", " ", _CONTROL.sub(" ", str(value or ""))).strip()[:limit]


def _norm(text) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


_CABIN_BY_NAME = {_norm(c["name"]): cid for cid, c in pricing.CABINS.items()}


def resolve_cabin(value) -> Optional[int]:
    """category_id a partir del nombre (sin importar mayúsculas ni tildes) o del propio id."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        number = validation._to_int(value)
        return number if number in pricing.CABINS else None
    return _CABIN_BY_NAME.get(_norm(value))


@dataclass
class Guest:
    name: str
    phone: str
    email: str = ""


@dataclass
class BookingRequest:
    stay: validation.Stay
    category_id: int
    guest: Guest
    expected_total: Optional[int] = None
    dry_run: bool = False

    @property
    def key(self) -> str:
        """Identifica una misma solicitud (para no crear la reserva dos veces)."""
        s = self.stay
        raw = "|".join([
            str(self.category_id), s.check_in.isoformat(), s.check_out.isoformat(),
            str(s.adults), str(s.children), re.sub(r"\D", "", self.guest.phone), _norm(self.guest.name),
        ])
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass
class BookingPlan:
    cabin: str
    total_final: int
    nights: int
    rates_per_day: list = field(default_factory=list)  # [{"date": "AAAA-MM-DD", "price": int}]
    payload: dict = field(default_factory=dict)         # cuerpo para LobbyPMS, SIN el token


def _to_bool(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "si", "sí")


def validate_booking_request(payload: dict, today: date):
    """Devuelve (BookingRequest, None) o (None, (codigo, mensaje))."""
    stay, error = validation.validate(payload, today)
    if error:
        return None, error

    if payload.get("cabin") in (None, ""):
        return None, ("CABIN_REQUIRED", "Indica la cabaña a reservar (nombre o category_id).")
    category_id = resolve_cabin(payload.get("cabin"))
    if category_id is None:
        names = ", ".join(c["name"] for c in pricing.CABINS.values())
        return None, ("CABIN_NOT_FOUND", f"Cabaña desconocida. Opciones: {names}.")

    name = clean_text(payload.get("guest_name"), 100)
    if len(name) < 3 or not re.search(r"[^\W\d_]", name):
        return None, ("GUEST_NAME_INVALID", "Falta el nombre completo del titular de la reserva.")

    phone = clean_text(payload.get("guest_phone"), 30)
    digits = re.sub(r"\D", "", phone)
    if not 7 <= len(digits) <= 15 or re.search(r"[^\d+\s()\-]", phone):
        return None, ("GUEST_PHONE_INVALID", "El teléfono debe tener entre 7 y 15 dígitos (con código de país si es posible).")
    phone = ("+" if phone.startswith("+") else "") + digits

    email = clean_text(payload.get("guest_email"), 120)
    if email and not _EMAIL.match(email):
        return None, ("GUEST_EMAIL_INVALID", "El correo no tiene un formato válido.")

    expected = payload.get("expected_total")
    expected_total = validation._to_int(expected)
    if expected not in (None, "") and expected_total is None:
        return None, ("EXPECTED_TOTAL_INVALID", "expected_total debe ser un número entero.")

    return BookingRequest(
        stay=stay,
        category_id=category_id,
        guest=Guest(name=name, phone=phone, email=email),
        expected_total=expected_total,
        dry_run=_to_bool(payload.get("dry_run")),
    ), None


def _money(value: int) -> str:
    return f"${value:,}".replace(",", ".")


def _build_note(req: BookingRequest, total: int) -> str:
    s = req.stay
    parts = ["Reserva creada por el asistente (WhatsApp).", f"Tel: {req.guest.phone}."]
    if req.guest.email:
        parts.append(f"Correo: {req.guest.email}.")
    parts.append(f"Adultos: {s.adults}.")
    if s.children:
        parts.append(f"Niños: {s.children} (edades: {', '.join(str(a) for a in s.child_ages)}).")
    if s.pet_count:
        parts.append(f"Mascotas: {s.pet_count}.")
    parts.append(f"Total cotizado: {_money(total)} COP.")
    return " ".join(parts)[:500]


def build_booking(req: BookingRequest, rows: list):
    """Con la disponibilidad de LobbyPMS arma la reserva.

    Devuelve (BookingPlan, None) o (None, (codigo, mensaje, extras)).
    """
    stay = req.stay
    cabin = pricing.CABINS[req.category_id]
    quote = pricing.compute_quote(rows, stay)

    if cabin["name"] in quote.get("advisor_cabins", []):
        return None, ("ADVISOR_REQUIRED", quote["advisor_message"], {})

    offer = next((c for c in quote["available_cabins"] if c["name"] == cabin["name"]), None)
    if offer is None:
        detail = next((d for d in quote["unavailable_details"] if d["name"] == cabin["name"]), None)
        extras = {"reason": detail["reason"], "nights": detail["nights"]} if detail else {}
        message = detail["message"] if detail else "La cabaña no está disponible para esas fechas."
        return None, ("CABIN_UNAVAILABLE", message, extras)

    total = offer["total_final"]
    if req.expected_total is not None and req.expected_total != total:
        return None, ("PRICE_CHANGED",
                      f"El precio cambió: ahora es {_money(total)}. Confirma con el huésped.",
                      {"current_total": total, "expected_total": req.expected_total})

    prices = pricing.nightly_prices(rows, stay, req.category_id)
    if prices is None:  # no debería pasar si la cabaña salió disponible
        return None, ("CABIN_UNAVAILABLE", "La cabaña no está disponible para esas fechas.", {})

    paying_children = sum(1 for age in stay.child_ages if age > pricing.FREE_CHILD_MAX_AGE)
    children_per_night = paying_children * pricing.CHILD_CHARGE_PER_NIGHT
    rates = []
    for index, (night, price) in enumerate(prices):
        extra = pricing.PET_CHARGE_PER_STAY * stay.pet_count if index == 0 else 0  # mascotas: una vez por estadía
        rates.append({"date": night.isoformat(), "price": price + children_per_night + extra})

    if sum(r["price"] for r in rates) != total:  # protección: nunca enviar un total distinto al cotizado
        return None, ("PRICE_MISMATCH", "No se pudo armar la tarifa por noche; no se creó la reserva.", {})

    payload = {
        "category_id": req.category_id,
        "start_date": stay.check_in.isoformat(),
        "end_date": stay.check_out.isoformat(),
        "total_adults": stay.adults,
        "total_children": stay.children,
        "holder_name": req.guest.name,
        "rates_per_day": rates,
        "note": _build_note(req, total),
    }
    return BookingPlan(cabin=cabin["name"], total_final=total, nights=len(rates),
                       rates_per_day=rates, payload=payload), None


def summarize_booking(data: dict) -> dict:
    """Resumen del detalle de LobbyPMS, sin datos personales del huésped."""

    def day(value):
        return str(value)[:10] if value else None

    total = 0.0
    for rate in data.get("tarifas_por_dia") or []:
        try:
            total += float(rate.get("precio"))
        except (TypeError, ValueError, AttributeError):
            pass
    return {
        "ok": True,
        "booking_id": data.get("id_reserva"),
        "status": data.get("estatus"),
        "check_in": day(data.get("fecha_ingreso")),
        "check_out": day(data.get("fecha_salida")),
        "category": data.get("categoria"),
        "room": data.get("cuarto"),
        "people": data.get("numero_personas"),
        "lodging_total": int(round(total)),
        "plan": data.get("plan"),
        "policies": data.get("policies") or [],
        "checked_in": bool(data.get("checkin_realizado")),
        "checked_out": bool(data.get("checkout_realizado")),
    }
