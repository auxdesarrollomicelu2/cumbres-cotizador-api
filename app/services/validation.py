"""Validación de la solicitud de cotización (misma lógica que NORMALIZE/VALIDATE de n8n)."""
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Optional

MAX_PETS = 3


@dataclass
class Stay:
    check_in: date
    check_out: date
    adults: int
    children: int
    child_ages: list
    pet_count: int


def _to_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    """GHL envía números como texto: acepta 2 y "2". Rechaza 2.5 o letras."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number == int(number) else None


def _to_date(value: Any) -> Optional[date]:
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


_AGE_SEPARATORS = re.compile(r"[,;\s]+")


def _to_ages(value: Any) -> Optional[list]:
    """Edades como lista, texto JSON (`[6,3]`), texto simple (`6,3` o `6`) o un solo número.

    El agente de GHL rellena el campo como texto libre, así que se aceptan estas formas.
    None si no es válida (letras, decimales, corchetes mal cerrados, fuera de 0 a 17).
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return []
    parsed = value
    if isinstance(value, str):
        text = value.strip()
        try:
            parsed = json.loads(text)
        except ValueError:
            # Texto simple sin corchetes: "6,3", "6; 3", "6 3". Con corchetes mal cerrados, se rechaza.
            if "[" in text or "]" in text:
                return None
            parsed = [part for part in _AGE_SEPARATORS.split(text) if part]
    if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
        parsed = [parsed]  # "6" o 6 suelto = un solo niño
    if not isinstance(parsed, list):
        return None
    ages = []
    for item in parsed:
        age = _to_int(item)
        if age is None or not 0 <= age <= 17:
            return None
        ages.append(age)
    return ages


def validate(payload: dict, today: date):
    """Devuelve (Stay, None) o (None, (codigo, mensaje))."""
    check_in, check_out = _to_date(payload.get("check_in")), _to_date(payload.get("check_out"))
    if not check_in or not check_out:
        return None, ("INVALID_DATE_FORMAT", "Las fechas deben tener el formato AAAA-MM-DD.")
    if check_in < today:
        return None, ("PAST_DATE", "La fecha de llegada ya pasó.")
    if check_out <= check_in:
        return None, ("INVALID_DATE_RANGE", "La fecha de salida debe ser posterior a la de llegada.")

    adults = _to_int(payload.get("adults"))
    children = _to_int(payload.get("children"), default=0)
    if adults is None or children is None or adults < 1 or children < 0:
        return None, ("GUEST_COMPOSITION_INVALID",
                      "Debe haber al menos un adulto y un número de niños válido.")

    ages = _to_ages(payload.get("child_ages"))
    if ages is None or len(ages) != children:
        return None, ("CHILD_AGE_REQUIRED", "Se necesita la edad de cada niño (0 a 17).")

    pets = _to_int(payload.get("pet_count"), default=0)
    if pets is None or not 0 <= pets <= MAX_PETS:
        return None, ("INVALID_PET_COUNT", "La cantidad de mascotas no es válida.")

    return Stay(check_in, check_out, adults, children, ages, pets), None
