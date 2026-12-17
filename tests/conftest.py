import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from app.services import pricing  # noqa: E402

SECRET = "clave-de-prueba"
FUTURE = date.today() + timedelta(days=60)


@pytest.fixture
def app():
    return create_app({
        "TESTING": True,
        "SERVICE_SECRET": SECRET,
        "LOBBY_TOKEN": "token-falso",
        "LOBBY_AUTH_MODE": "query",
        "LOBBY_BASE": "https://lobby.test/api/v1",
        "LOBBY_TIMEOUT": 5,
    })


@pytest.fixture
def client(app):
    return app.test_client()


def day(d, rooms=1, prices=None, skip=(), shape="v1"):
    """Fila de available-rooms para una fecha con las 5 cabañas.

    shape="v1": prices directo en la categoría (captura de Postman).
    shape="plans": plans/STANDARD_RATE (forma que usaba n8n).
    """
    cats = []
    for cid in pricing.CABINS:
        if cid in skip:
            continue
        table = prices or ({1: 400000, 2: 400000, 3: 500000} if cid != 45561 else
                           {1: 470000, 2: 470000, 3: 600000, 4: 700000, 5: 800000,
                            6: 900000, 7: 1000000, 8: 1100000})
        plist = [{"people": p, "value": v} for p, v in table.items()]
        if shape == "v1":
            cats.append({"category_id": cid, "name": pricing.CABINS[cid]["name"],
                         "available_rooms": rooms, "prices": plist})
        else:
            cats.append({"category_id": cid, "available_rooms": rooms,
                         "plans": [{"name": "STANDARD_RATE", "prices": plist}]})
    return {"date": d.isoformat(), "categories": cats}


def rows(start, nights, **kw):
    return [day(start + timedelta(days=i), **kw) for i in range(nights)]
