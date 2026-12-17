"""La vista de prueba: plantilla, CSS y JS separados y servidos con el tipo correcto."""
import re

import pytest

ASSETS = [
    ("/static/css/styles.css", "text/css"),
    ("/static/js/main.js", "text/javascript"),
    ("/static/js/api.js", "text/javascript"),
    ("/static/js/view.js", "text/javascript"),
    ("/static/js/format.js", "text/javascript"),
    ("/static/js/demo.js", "text/javascript"),
]


def test_la_pagina_enlaza_css_y_js_sin_mezclarlos(client):
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert response.status_code == 200 and response.mimetype == "text/html"
    assert 'href="/static/css/styles.css"' in html
    assert 'type="module" src="/static/js/main.js"' in html
    # Responsabilidades separadas: el HTML no trae estilos ni código inline.
    assert "<style" not in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)


@pytest.mark.parametrize("path, mimetype", ASSETS)
def test_los_recursos_se_sirven_con_su_tipo(client, path, mimetype):
    response = client.get(path)
    assert response.status_code == 200 and response.mimetype == mimetype
    response.close()


def test_la_pagina_no_contiene_claves(client, app):
    html = client.get("/").get_data(as_text=True)
    assert app.config["SERVICE_SECRET"] not in html
    assert app.config["LOBBY_TOKEN"] not in html
