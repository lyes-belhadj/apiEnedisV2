"""Tests des contrôles de saisie des formulaires de configuration."""
from __future__ import annotations

import pytest

import custom_components.apiEnedis.config_flow as CF
import custom_components.apiEnedis.myCallV2 as V2

V2S = "myElectricalDataV2"
V1S = "myElectricalData"
PDL = "12345678901234"


def test_parse_price():
    assert CF.parsePrice("0,2016") == 0.2016
    assert CF.parsePrice(" 0.25 ") == 0.25
    assert CF.parsePrice("") == 0.0
    for bad in ("abc", "-1", "50"):
        with pytest.raises(ValueError):
            CF.parsePrice(bad)


def test_parse_offpeak():
    assert CF.parseOffpeak("") == ""
    assert CF.parseOffpeak("22h30-6h30") == "[['22:30', '24:00'], ['00:00', '06:30']]"
    assert CF.parseOffpeak("01:00-07:00, 12:30-14:30") == (
        "[['01:00', '07:00'], ['12:30', '14:30']]")
    assert CF.parseOffpeak("22h-6h") == "[['22:00', '24:00'], ['00:00', '06:00']]"
    # forme historique conservée
    assert CF.parseOffpeak("[['00:00','05:00'], ['22:00', '24:00']]") == (
        "[['00:00', '05:00'], ['22:00', '24:00']]")
    for bad in ("n'importe quoi", "25:00-26:00", "[1, 2]", "[['a','b']]"):
        with pytest.raises(ValueError):
            CF.parseOffpeak(bad)
    assert CF.offpeakForDisplay("[['22:30', '24:00'], ['00:00', '06:30']]") == (
        "22:30-24:00, 00:00-06:30")


def test_normalize_v2():
    data, errors = CF.normalize(V2S, {
        "client_id": " cli_abc ", "client_secret": " s3cret ", "code": "1234 5678 9012 34",
        "hp_cout": "0,2016", "hc_cout": "", "heuresCreusesON": False, "heures_creuses": ""})
    assert errors == {}
    assert data["token"] == "cli_abc:s3cret"
    assert V2.splitCredentials(data["token"]) == ("cli_abc", "s3cret")
    assert data["code"] == PDL and data["hp_cout"] == "0.2016" and data["hc_cout"] == "0.0"
    assert data["enedisGateway"] == V2S and data["heures_creuses"] == ""


def test_normalize_errors():
    _, errors = CF.normalize(V2S, {
        "client_id": "cli_abc:secret", "client_secret": "", "code": "123",
        "hp_cout": "x", "hc_cout": "0", "heures_creuses": "bof"})
    assert errors == {
        "client_id": "client_id_invalid", "client_secret": "required",
        "code": "pdl_invalid", "hp_cout": "price_invalid",
        "heures_creuses": "offpeak_invalid"}
    _, errors = CF.normalize(V1S, {"token": "", "code": PDL})
    assert errors == {"token": "required"}


def test_form_values_split_token():
    v = CF.formValues(V2S, {"token": "cli_abc:s3:cret", "heures_creuses": ""})
    assert v["client_id"] == "cli_abc" and v["client_secret"] == "s3:cret"
    # un ancien jeton V1 ne remplit pas les champs V2
    v = CF.formValues(V2S, {"token": "vieuxJetonV1"})
    assert v["client_id"] == "" and v["client_secret"] == ""
    # des identifiants V2 ne remplissent pas le champ jeton V1
    assert CF.formValues(V1S, {"token": "cli_abc:secret"})["token"] == ""


def test_user_message():
    assert "pas encore publiées" in V2.errorAnswer("ADAM-ERR0123")["user_message"]
    assert V2.userMessage("X42", "détail") == "détail (X42)"


def test_offpeak_screen_helpers():
    data, errors = CF.normalizeOffpeak({"hc_cout": "0,1579", "heures_creuses": "22h30-6h30"})
    assert errors == {}
    assert data["hc_cout"] == "0.1579"
    assert data["heures_creuses"] == "[['22:30', '24:00'], ['00:00', '06:30']]"
    _, errors = CF.normalizeOffpeak({"hc_cout": "abc", "heures_creuses": "n'importe quoi"})
    assert errors == {"hc_cout": "price_invalid", "heures_creuses": "offpeak_invalid"}


def test_base_tariff_reuses_single_price():
    data, errors = CF.normalize(V2S, {
        "client_id": "cli_a", "client_secret": "s", "code": PDL,
        "hp_cout": "0,2001", "heuresCreusesON": False,
    })
    assert errors == {}
    assert "hc_cout" not in data
    data = CF.withoutOffpeak(data)
    assert data["hc_cout"] == "0.2001" and data["heures_creuses"] == ""
