"""Cálculo de la cotización, sin red ni token."""
from datetime import date, timedelta

from app.services.validation import Stay
from app.services import pricing
from conftest import FUTURE, day, rows


def quote(start, nights, adults=2, children=0, ages=(), pets=0, data=None):
    end = start + timedelta(days=nights)
    stay = Stay(start, end, adults, children, list(ages), pets)
    return pricing.compute_quote(data if data is not None else rows(start, nights), stay)


def names(result):
    return {c["name"]: c for c in result["available_cabins"]}


def test_dos_adultos_dos_noches():
    r = quote(FUTURE, 2)
    cabins = names(r)
    assert cabins["Black Forest"]["total_final"] == 800000
    assert cabins["Blue Haven"]["total_final"] == 940000
    assert r["nights"] == 2 and r["adults_priced"] == 2
    assert len(r["available_cabins"]) == 5


def test_tres_adultos_usa_tarifa_de_tres():
    assert names(quote(FUTURE, 1, adults=3))["Black Forest"]["total_final"] == 500000


def test_nino_de_5_paga_y_menor_de_5_no():
    r = quote(FUTURE, 2, adults=2, children=2, ages=[6, 3])
    assert names(r)["Black Forest"]["total_final"] == 800000 + 200000
    assert names(r)["Black Forest"]["children_charge"] == 200000


def test_mascota_se_cobra_una_vez_por_estadia():
    assert names(quote(FUTURE, 3, adults=2, pets=2))["Black Forest"]["total_final"] == 1200000 + 120000


def test_tres_adultos_y_un_nino_no_cabe_en_cabana_de_pareja():
    r = quote(FUTURE, 1, adults=3, children=1, ages=[8])
    assert "Black Forest" not in names(r)
    assert "Black Forest" in r["unavailable_cabins"]
    assert "Blue Haven" in names(r)


def test_cinco_adultos_solo_blue_haven():
    r = quote(FUTURE, 1, adults=5)
    assert list(names(r)) == ["Blue Haven"]
    assert names(r)["Blue Haven"]["total_final"] == 800000


def test_sin_cupo_una_noche_la_cabana_no_se_ofrece():
    data = rows(FUTURE, 2)
    data[1] = day(FUTURE + timedelta(days=1), rooms=0)
    r = quote(FUTURE, 2, data=data)
    assert r["available_cabins"] == []
    assert len(r["unavailable_cabins"]) == 5


def test_sin_tarifa_para_ese_numero_de_adultos():
    r = quote(FUTURE, 1, adults=7)
    assert list(names(r)) == ["Blue Haven"] or r["available_cabins"] == []
    assert "Black Forest" in r["unavailable_cabins"]


def test_falta_una_fecha_en_la_respuesta():
    assert quote(FUTURE, 2, data=rows(FUTURE, 2)[:1])["available_cabins"] == []


def test_categoria_ausente_en_una_fecha():
    r = quote(FUTURE, 1, data=rows(FUTURE, 1, skip=(27822,)))
    assert "Black Forest" in r["unavailable_cabins"]
    assert "Rose Dinasty" in names(r)


def test_blue_haven_en_24_de_diciembre_va_con_asesor():
    start = date(FUTURE.year + 1, 12, 23)
    r = quote(start, 2, adults=2)
    assert "Blue Haven" not in names(r)
    assert r["advisor_cabins"] == ["Blue Haven"]
    assert "Black Forest" in names(r)


def test_forma_v1_y_forma_plans_dan_lo_mismo():
    a = quote(FUTURE, 2, data=rows(FUTURE, 2, shape="v1"))
    b = quote(FUTURE, 2, data=rows(FUTURE, 2, shape="plans"))
    assert a == b
    assert names(a)["Black Forest"]["total_final"] == 800000


def test_nombre_de_rose_dinasty():
    assert "Rose Dinasty" in names(quote(FUTURE, 1))
