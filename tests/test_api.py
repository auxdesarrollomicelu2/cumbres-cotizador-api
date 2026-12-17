"""Endpoints: seguridad, validaciones y flujo completo (LobbyPMS simulado)."""
from datetime import timedelta

import pytest

from app.services import lobbypms
from conftest import FUTURE, SECRET, rows


def body(**kw):
    data = {"check_in": FUTURE.isoformat(), "check_out": (FUTURE + timedelta(days=2)).isoformat(),
            "adults": 2, "children": 0, "child_ages": [], "pet_count": 0}
    data.update(kw)
    return data


def post(client, payload, secret=SECRET):
    headers = {"X-Secret": secret} if secret else {}
    return client.post("/cotizar", json=payload, headers=headers)


@pytest.fixture
def lobby_ok(monkeypatch):
    monkeypatch.setattr(lobbypms, "fetch_availability", lambda config, s, e: rows(FUTURE, 2))


def test_health_no_pide_clave(client):
    assert client.get("/health").json == {"ok": True}


def test_sin_secreto_responde_401(client):
    assert post(client, body(), secret=None).status_code == 401
    assert post(client, body(), secret="otra").status_code == 401


def test_sin_secreto_configurado_nadie_pasa(app):
    app.config["SERVICE_SECRET"] = ""
    assert post(app.test_client(), body(), secret="").status_code == 401


def test_ip_pide_clave(client):
    assert client.get("/ip").status_code == 401


def test_secreto_en_el_cuerpo_tambien_sirve(client, lobby_ok):
    r = post(client, body(secret=SECRET), secret=None)
    assert r.status_code == 200 and r.json["ok"] is True


def test_flujo_completo_con_cadenas_de_ghl(client, lobby_ok):
    r = post(client, body(adults="2", children="1", child_ages="[7]", pet_count="1"))
    cabins = {c["name"]: c for c in r.json["available_cabins"]}
    assert r.json["ok"] is True
    assert cabins["Black Forest"]["total_final"] == 800000 + 200000 + 60000


def test_cuerpo_que_no_es_json(client):
    r = client.post("/cotizar", data="hola", headers={"X-Secret": SECRET})
    assert r.json["error"] == "INVALID_JSON"


@pytest.mark.parametrize("patch,code", [
    ({"check_in": "05-03-2027"}, "INVALID_DATE_FORMAT"),
    ({"check_in": "2020-01-01", "check_out": "2020-01-03"}, "PAST_DATE"),
    ({"check_out": FUTURE.isoformat()}, "INVALID_DATE_RANGE"),
    ({"adults": 0}, "GUEST_COMPOSITION_INVALID"),
    ({"adults": "dos"}, "GUEST_COMPOSITION_INVALID"),
    ({"children": 2, "child_ages": [5]}, "CHILD_AGE_REQUIRED"),
    ({"children": 1, "child_ages": [20]}, "CHILD_AGE_REQUIRED"),
    ({"pet_count": 4}, "INVALID_PET_COUNT"),
])
def test_validaciones(client, patch, code):
    r = post(client, body(**patch)).json
    assert r["ok"] is False and r["error"] == code
    assert r["available_cabins"] == []


def test_error_de_lobbypms_no_da_precios(client, monkeypatch):
    def boom(*a):
        raise lobbypms.LobbyError("LobbyPMS respondió 403: not set as a valid ip")
    monkeypatch.setattr(lobbypms, "fetch_availability", boom)
    r = post(client, body()).json
    assert r["ok"] is False and r["error"] == "LOBBYPMS_ERROR"
    assert r["available_cabins"] == []
    assert "token-falso" not in str(r)
