"""Cálculo de la cotización (sin red). Replica la lógica del flujo de n8n:

- tarifa por noche = precio de LobbyPMS para `people` == adultos;
- niños de 5 años o más: $100.000 por niño y por noche; menores de 5 no pagan;
- mascotas: $60.000 por mascota, una sola vez por estadía;
- una cabaña solo se ofrece si tiene cupo y tarifa en todas las noches y la capacidad es correcta.
"""
from datetime import date, timedelta
from typing import Any, Optional

CHILD_CHARGE_PER_NIGHT = 100_000
PET_CHARGE_PER_STAY = 60_000
FREE_CHILD_MAX_AGE = 4  # menores de 5 no pagan

# category_id de LobbyPMS -> cabaña. Nombre comercial = el que usa el prompt del agente.
CABINS = {
    27822: {"name": "Black Forest", "kind": "standard"},
    27823: {"name": "Rose Dinasty", "kind": "standard"},
    27824: {"name": "Brown Lotus", "kind": "standard"},
    27825: {"name": "Yellow Radiant", "kind": "standard"},
    45561: {"name": "Blue Haven", "kind": "blue"},
}

# Noches (mes, día) en que Blue Haven no se cotiza: se confirma con una persona.
BLUE_HAVEN_ADVISOR_NIGHTS = {(12, 24), (12, 31), (1, 1)}


def stay_nights(check_in: date, check_out: date) -> list:
    nights, current = [], check_in
    while current < check_out:
        nights.append(current)
        current += timedelta(days=1)
    return nights


def capacity_ok(kind: str, adults: int, children: int) -> bool:
    guests = adults + children
    if kind == "blue":
        return 1 <= guests <= 8
    # cabañas de pareja: hasta 3 adultos sin niños, o 2 adultos con 1 o 2 niños
    only_adults = children == 0 and 1 <= adults <= 3
    family = adults == 2 and 1 <= children <= 2 and guests <= 4
    return only_adults or family


def _price_for_people(prices: Any, adults: int) -> Optional[int]:
    for price in prices or []:
        if str(price.get("people")) == str(adults) and price.get("value") is not None:
            try:
                return int(round(float(price["value"])))
            except (TypeError, ValueError):
                return None
    return None


def night_price(category: dict, adults: int) -> Optional[int]:
    """Precio por noche para `adults` personas, o None si no existe.

    Acepta las dos formas de respuesta de LobbyPMS:
      - v1 (captura de Postman): category["prices"] = [{people, value}]
      - n8n: category["plans"] = [{name: "STANDARD_RATE", prices: [...]}]
    """
    if category.get("prices"):
        return _price_for_people(category["prices"], adults)
    for plan in category.get("plans") or []:
        if plan.get("name") == "STANDARD_RATE":
            return _price_for_people(plan.get("prices"), adults)
    return None


def compute_quote(rows: list, stay) -> dict:
    """`rows` es la lista `data` de available-rooms; `stay` es un validation.Stay."""
    nights = stay_nights(stay.check_in, stay.check_out)
    by_date = {str(r.get("date")): r for r in rows if isinstance(r, dict) and r.get("date")}
    paying_children = sum(1 for age in stay.child_ages if age > FREE_CHILD_MAX_AGE)
    child_charge = paying_children * CHILD_CHARGE_PER_NIGHT * len(nights)
    pet_charge = stay.pet_count * PET_CHARGE_PER_STAY
    has_advisor_night = any((n.month, n.day) in BLUE_HAVEN_ADVISOR_NIGHTS for n in nights)

    available, unavailable, advisor = [], [], []
    for category_id, cabin in CABINS.items():
        prices, rooms_ok, price_ok = [], True, True
        for night in nights:
            category = None
            record = by_date.get(night.isoformat())
            if record:
                for item in record.get("categories") or []:
                    if str(item.get("category_id")) == str(category_id):
                        category = item
                        break
            if category is None or int(category.get("available_rooms") or 0) < 1:
                rooms_ok = False
            price = night_price(category, stay.adults) if category else None
            if price is None:
                price_ok = False
            prices.append(price)
        cap_ok = capacity_ok(cabin["kind"], stay.adults, stay.children)

        if cabin["kind"] == "blue" and has_advisor_night:
            advisor.append(cabin["name"])
            continue
        if rooms_ok and price_ok and cap_ok:
            lodging = sum(prices)
            available.append({
                "name": cabin["name"],
                "total_final": lodging + child_charge + pet_charge,
                "lodging_total": lodging,
                "children_charge": child_charge,
                "pets_charge": pet_charge,
            })
        else:
            unavailable.append(cabin["name"])

    result = {
        "ok": True,
        "nights": len(nights),
        "adults_priced": stay.adults,
        "available_cabins": available,
        "unavailable_cabins": unavailable,
    }
    if advisor:
        result["advisor_cabins"] = advisor
        result["advisor_message"] = (
            "Blue Haven en las noches del 24 dic, 31 dic o 1 ene: confirmar con una persona."
        )
    return result
