"""Cliente de LobbyPMS con `requests.get` simulado."""
from datetime import date

import pytest
import requests

from app.services import lobbypms

CFG = {"LOBBY_TOKEN": "tok-secreto", "LOBBY_AUTH_MODE": "query",
       "LOBBY_BASE": "https://lobby.test/api/v1/", "LOBBY_TIMEOUT": 5}
S, E = date(2027, 3, 5), date(2027, 3, 7)


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def fake_get(monkeypatch, *responses):
    calls = []
    queue = list(responses)

    def _get(url, params=None, headers=None, timeout=None):
        calls.append({"url": url, "params": params, "headers": headers})
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(requests, "get", _get)
    return calls


def test_modo_query_envia_api_token_en_la_url(monkeypatch):
    calls = fake_get(monkeypatch, FakeResponse(payload={"data": [{"date": "2027-03-05"}]}))
    assert lobbypms.fetch_availability(CFG, S, E) == [{"date": "2027-03-05"}]
    assert calls[0]["url"] == "https://lobby.test/api/v1/available-rooms"
    assert calls[0]["params"] == {"start_date": "2027-03-05", "end_date": "2027-03-07", "api_token": "tok-secreto"}
    assert "Authorization" not in calls[0]["headers"]


def test_modo_bearer_envia_cabecera(monkeypatch):
    calls = fake_get(monkeypatch, FakeResponse(payload={"data": []}))
    lobbypms.fetch_availability({**CFG, "LOBBY_AUTH_MODE": "bearer"}, S, E)
    assert calls[0]["headers"]["Authorization"] == "Bearer tok-secreto"
    assert "api_token" not in calls[0]["params"]


def test_acepta_lista_en_la_raiz(monkeypatch):
    fake_get(monkeypatch, FakeResponse(payload=[{"date": "2027-03-05"}]))
    assert lobbypms.fetch_availability(CFG, S, E) == [{"date": "2027-03-05"}]


def test_403_no_se_reintenta_y_no_filtra_el_token(monkeypatch):
    calls = fake_get(monkeypatch, FakeResponse(403, text="IP not set as a valid ip"))
    with pytest.raises(lobbypms.LobbyError) as err:
        lobbypms.fetch_availability(CFG, S, E)
    assert len(calls) == 1
    assert "403" in str(err.value) and "tok-secreto" not in str(err.value)


def test_error_5xx_se_reintenta_una_vez(monkeypatch):
    calls = fake_get(monkeypatch, FakeResponse(500, text="x"), FakeResponse(payload={"data": []}))
    assert lobbypms.fetch_availability(CFG, S, E) == []
    assert len(calls) == 2


def test_error_de_red_no_filtra_el_token(monkeypatch):
    boom = requests.ConnectionError("fallo en https://x?api_token=tok-secreto")
    fake_get(monkeypatch, boom, boom)
    with pytest.raises(lobbypms.LobbyError) as err:
        lobbypms.fetch_availability(CFG, S, E)
    assert "ConnectionError" in str(err.value) and "tok-secreto" not in str(err.value)


def test_respuesta_sin_lista(monkeypatch):
    fake_get(monkeypatch, FakeResponse(payload={"data": "x"}))
    with pytest.raises(lobbypms.LobbyError):
        lobbypms.fetch_availability(CFG, S, E)


def test_sin_token_configurado():
    with pytest.raises(lobbypms.LobbyError):
        lobbypms.fetch_availability({**CFG, "LOBBY_TOKEN": ""}, S, E)
