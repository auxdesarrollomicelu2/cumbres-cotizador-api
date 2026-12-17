"""Diagnóstico: hace el GET real a LobbyPMS y valida la solicitud y la respuesta.

Uso (desde la raíz del proyecto, con el venv activo y el .env lleno):

    python scripts/smoke_lobbypms.py
    python scripts/smoke_lobbypms.py --start 2027-03-05 --nights 2 --adults 2
    python scripts/smoke_lobbypms.py --raw        # imprime también el JSON de la primera fecha

Solo hace lecturas (GET). Nunca imprime el token.
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import load_config  # noqa: E402
from app.services import lobbypms, pricing, validation  # noqa: E402

OK, FAIL, WARN = "[ OK ]", "[FALLA]", "[AVISO]"


def check(label: str, passed: bool, detail: str = "") -> bool:
    print(f"{OK if passed else FAIL} {label}" + (f" — {detail}" if detail else ""))
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", help="llegada AAAA-MM-DD (por defecto: mañana)")
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--adults", type=int, default=2)
    parser.add_argument("--raw", action="store_true", help="muestra el JSON crudo de la primera fecha")
    args = parser.parse_args()

    config = load_config()
    results = []

    print("== 1. Configuración ==")
    results.append(check("LOBBY_TOKEN definido", bool(config["LOBBY_TOKEN"])))
    results.append(check("LOBBY_BASE usa https", config["LOBBY_BASE"].startswith("https://"), config["LOBBY_BASE"]))
    results.append(check("LOBBY_AUTH_MODE válido", config["LOBBY_AUTH_MODE"] in ("query", "bearer"), config["LOBBY_AUTH_MODE"]))
    if not all(results):
        print("\nCorrige la configuración antes de llamar a LobbyPMS.")
        return 1

    today = datetime.now(ZoneInfo(config["TIMEZONE"])).date()
    start = date.fromisoformat(args.start) if args.start else today + timedelta(days=1)
    end = start + timedelta(days=args.nights)

    print("\n== 2. Validación de la estadía (misma regla que /cotizar) ==")
    stay, error = validation.validate(
        {"check_in": start.isoformat(), "check_out": end.isoformat(), "adults": args.adults,
         "children": 0, "child_ages": [], "pet_count": 0},
        today,
    )
    if not check("entrada válida", error is None, f"{error[0]}: {error[1]}" if error else f"{start} → {end}"):
        return 1

    print(f"\n== 3. GET {config['LOBBY_BASE'].rstrip('/')}/available-rooms (modo {config['LOBBY_AUTH_MODE']}) ==")
    try:
        rows = lobbypms.fetch_availability(config, stay.check_in, stay.check_out)
    except lobbypms.LobbyError as exc:
        check("LobbyPMS respondió 200 con JSON", False, str(exc))
        if "403" in str(exc):
            print(f"{WARN} 403 suele ser IP no autorizada: pide a LobbyPMS autorizar la IP de este equipo.")
        if "401" in str(exc):
            print(f"{WARN} 401: prueba LOBBY_AUTH_MODE=bearer (o query) en el .env.")
        return 1
    check("LobbyPMS respondió 200 con JSON", True, f"{len(rows)} fecha(s)")

    print("\n== 4. Forma de la respuesta ==")
    problems = lobbypms.validate_availability_shape(rows)
    check("estructura esperada (date, categories, available_rooms, prices)", not problems)
    for p in problems[:15]:
        print(f"        · {p}")
    if len(problems) > 15:
        print(f"        · … y {len(problems) - 15} más")

    expected_dates = {d.isoformat() for d in pricing.stay_nights(stay.check_in, stay.check_out)}
    got_dates = {str(r.get("date")) for r in rows if isinstance(r, dict)}
    missing = sorted(expected_dates - got_dates)
    check("trae todas las noches pedidas", not missing, f"faltan: {missing}" if missing else "")

    seen_ids = {int(c["category_id"]) for r in rows if isinstance(r, dict)
                for c in r.get("categories") or [] if isinstance(c, dict) and c.get("category_id") is not None}
    unknown = sorted(seen_ids - set(pricing.CABINS))
    absent = sorted(set(pricing.CABINS) - seen_ids)
    check("todas las cabañas conocidas aparecen", not absent, f"no aparecen: {absent}" if absent else "")
    if unknown:
        print(f"{WARN} category_id que el servicio no conoce (se ignoran): {unknown}")

    print("\n== 5. Cotización con esos datos ==")
    quote = pricing.compute_quote(rows, stay)
    check("compute_quote ejecuta sin error", quote.get("ok") is True)
    print(f"        {quote['nights']} noche(s), {args.adults} adulto(s)")
    for cabin in quote["available_cabins"]:
        print(f"        {cabin['name']:<16} total {cabin['total_final']:>10,}".replace(",", "."))
    if quote["unavailable_cabins"]:
        print(f"        No disponibles: {', '.join(quote['unavailable_cabins'])}")
    if quote.get("advisor_cabins"):
        print(f"        Con asesor: {', '.join(quote['advisor_cabins'])}")

    if args.raw and rows:
        print("\n== JSON crudo (primera fecha) ==")
        print(json.dumps(rows[0], indent=2, ensure_ascii=False)[:3000])

    passed = not problems and not missing
    print("\nResultado:", "TODO CORRECTO" if passed else "HAY PROBLEMAS (ver arriba)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
