"""Tests du service MyElectricalData V2 (passerelle simulée, aucun appel réel)."""
from __future__ import annotations

import datetime
import logging

import pytest
import requests_mock

from custom_components.myenedis import myCallV2 as V2
from custom_components.myenedis.myCall import myCall
from custom_components.myenedis.myClientEnedis import myClientEnedis

PDL = "12345678901234"
CLIENT_ID = "cli_abcdef123456"
CLIENT_SECRET = "s3cr3t-tres-confidentiel"
TOKEN = f"{CLIENT_ID}:{CLIENT_SECRET}"
SERVICE = "myElectricalDataV2"
BASE = V2.BASE_URL


@pytest.fixture(autouse=True)
def _reset():
    V2.TokenStore._tokens.clear()
    myCall._MyCallsSinceRestart = 0
    myCall._noRecentTimeout = True
    yield


def envelope(data):
    return {"success": True, "data": data, "error": None}


def daily(points):
    return {
        "idPrm": PDL,
        "etapeMetier": "BRUT",
        "periode": {"dateDebut": points[0][0], "dateFin": points[-1][0]},
        "grandeur": [
            {
                "grandeurMetier": "CONS",
                "grandeurPhysique": "EA",
                "unite": "Wh",
                "points": [{"v": v, "d": d} for d, v in points],
            }
        ],
    }


def detail(day, watts):
    """Courbe de charge d'un jour, pas de 30 min, dates au DÉBUT de l'intervalle."""
    start = datetime.datetime.strptime(day, "%Y-%m-%d")
    return {
        "idPrm": PDL,
        "grandeur": [
            {
                "grandeurPhysique": "PA",
                "unite": "W",
                "points": [
                    {
                        "v": str(w),
                        "d": (start + datetime.timedelta(minutes=30 * i)).strftime(
                            "%Y-%m-%d %H:%M:%S"
                        ),
                        "p": "PT30M",
                        "n": "B",
                    }
                    for i, w in enumerate(watts)
                ],
            }
        ],
    }


CONTRACT = {
    "situation_contrat": [
        {"segment": "P4", "contract_type": "Contrat GRD-A", "subscribed_power": None},
        {
            "segment": "C5",
            "contract_type": "Contrat GRD-F",
            "subscribed_power": {"value": "9", "unit": "kVA"},
            "distribution_tariff": "BTINFCUST",
            "contract_start": "2019-05-02T00:00:00+0200",
        },
    ],
    "synthese_contrat": {"consumption_last_activation_date": "2019-05-02T00:00:00+0200"},
    "comptage": {"relais": {"plageHeuresCreuses": "HC (22H30-6H30)"}},
}


def mockToken(m, token="jeton-1", expires_in=3600):
    return m.post(
        BASE + V2.TOKEN_PATH,
        json={"access_token": token, "token_type": "bearer", "expires_in": expires_in},
    )


# ------------------------------------------------------------ unitaires


def test_split_credentials():
    assert V2.splitCredentials(" cli_x : abc:def ") == ("cli_x", "abc:def")
    for bad in ("", None, "untokenV1", "cli_x:", ":secret"):
        with pytest.raises(V2.CredentialsError):
            V2.splitCredentials(bad)


def test_mask_secret():
    assert CLIENT_SECRET not in V2.maskSecret(TOKEN)
    assert V2.maskSecret("court") == "***"


def test_build_request():
    path, params = V2.buildRequest(
        {"type": "daily_consumption", "usage_point_id": PDL,
         "start": "2026-12-01", "end": "2026-12-08"}
    )
    assert path == f"/enedis/consumption/daily/{PDL}"
    assert params == {"use_cache": "true", "start": "2026-12-01", "end": "2026-12-08"}

    path, params = V2.buildRequest({"type": "contracts", "usage_point_id": PDL})
    assert path == f"/enedis/contract/{PDL}" and "start" not in params

    # 7 jours : chemin simple ; au-delà : chemin « batch »
    short = {"type": "consumption_load_curve", "usage_point_id": PDL,
             "start": "2026-12-01", "end": "2026-12-08"}
    assert V2.buildRequest(short)[0] == f"/enedis/consumption/detail/{PDL}"
    long = dict(short, end="2026-12-20")
    assert V2.buildRequest(long)[0] == f"/enedis/consumption/detail/batch/{PDL}"

    path, params = V2.buildRequest(
        {"type": "rte/tempo", "usage_point_id": PDL,
         "start": "2026-12-10", "end": "2026-12-12"}
    )
    assert path == "/tempo/days"
    assert params == {"start_date": "2026-12-09", "end_date": "2026-12-13"}

    with pytest.raises(ValueError):
        V2.buildRequest({"type": "inconnu", "usage_point_id": PDL})


def test_measure_daily():
    out = V2.measureFromV2(
        daily([("2026-12-02", "5200.0"), ("2026-12-01", "4100")]), "daily_consumption"
    )
    readings = out["meter_reading"]["interval_reading"]
    assert readings == [
        {"value": "4100", "date": "2026-12-01"},
        {"value": "5200", "date": "2026-12-02"},
    ]


def test_measure_load_curve_end_of_interval():
    out = V2.measureFromV2(detail("2026-12-01", [1000] * 48), "consumption_load_curve")
    readings = out["meter_reading"]["interval_reading"]
    assert len(readings) == 48
    # 00:00 (début) devient 00:30 (fin) ; le dernier point finit à minuit le lendemain
    assert readings[0]["date"] == "2026-12-01 00:30:00"
    assert readings[-1]["date"] == "2026-12-02 00:00:00"
    assert readings[0]["interval_length"] == "PT30M"


def test_measure_legacy_passthrough():
    legacy = {"meter_reading": {"usage_point_id": PDL, "interval_reading": [
        {"value": "12", "date": "2026-12-01"}]}}
    out = V2.measureFromV2(legacy, "daily_consumption")
    assert out["meter_reading"]["interval_reading"] == [
        {"value": "12", "date": "2026-12-01"}]
    assert V2.measureFromV2(None, "daily_consumption") is None


def test_offpeak_text():
    assert V2.offpeakText("HC (22H30-6H30)") == "HC (22H30-06H30)"
    assert V2.offpeakText({"ranges": ["00:54-06:54", "14:24-16:24"]}) == (
        "HC (00H54-06H54;14H24-16H24)")
    assert V2.offpeakText(["22h00-06h00"]) == "HC (22H00-06H00)"
    assert V2.offpeakText("illisible") is None
    assert V2.offpeakText(None) is None


def test_contract_conversion():
    out = V2.contractFromV2(CONTRACT, PDL)
    contracts = out["customer"]["usage_points"][0]["contracts"]
    assert contracts["subscribed_power"] == "9 kVA"   # contrat de soutirage retenu
    assert contracts["segment"] == "C5"
    assert contracts["last_activation_date"] == "2019-05-02"
    assert contracts["offpeak_hours"] == "HC (22H30-06H30)"
    # sans date ni heures creuses : valeurs sûres pour myContrat
    bare = V2.contractFromV2({"situation_contrat": []}, PDL)
    c = bare["customer"]["usage_points"][0]["contracts"]
    assert c["last_activation_date"] == "2000-01-01" and "offpeak_hours" not in c


def test_tempo_ecowatt():
    tempo = V2.tempoFromV2(
        [{"date": "2026-12-09", "color": "BLUE"}, {"date": "2026-12-10T00:00:00", "color": "RED"}],
        "2026-12-10", "2026-12-12")
    assert tempo == {"2026-12-10": "RED"}
    eco = V2.ecowattFromV2(
        [{"periode": "2026-12-12T23:00:00", "dvalue": 1, "message": "ok",
          "values": [1] * 24}], "2026-12-13", "2026-12-14")
    assert list(eco) == ["2026-12-13"]
    assert eco["2026-12-13"]["detail"]["2026-12-13 07:00:00"] == 1


def test_decode_errors():
    out = V2.decodeResponse("daily_consumption", 200, {
        "success": False,
        "error": {"code": "ENEDIS_ERROR", "message": "ADAM-ERR0123 : periode invalide"}}, {})
    assert out["error_code"] == "ADAM-ERR0123"
    out = V2.decodeResponse("daily_consumption", 200, {
        "success": False, "error": {"code": "RATE_LIMIT_EXCEEDED", "message": "quota"}}, {})
    assert out["error_code"] == "UNAVAILABLE"
    assert V2.decodeResponse("daily_consumption", 503, None, {})["error_code"] == 500
    assert V2.decodeResponse("daily_consumption", 404, {"detail": "x"}, {})[
        "error_code"] == "HTTP_404"
    # réponse inattendue : erreur propre, pas d'exception
    out = V2.decodeResponse("contracts", 200, envelope({"situation_contrat": 3}), {})
    assert isinstance(out, dict)


# ------------------------------------------------------- appels simulés


def makeCall():
    call = myCall()
    call.setParam(PDL, TOKEN, "test", SERVICE)
    return call


def test_call_daily_and_token_reuse(caplog):
    caplog.set_level(logging.DEBUG)
    with requests_mock.Mocker() as m:
        tok = mockToken(m)
        get = m.get(
            f"{BASE}/enedis/consumption/daily/{PDL}",
            json=envelope(daily([("2026-12-19", "7300")])),
        )
        call = makeCall()
        data, done = call.getDataPeriod("2026-12-19", "2026-12-20")
        assert done and data["meter_reading"]["interval_reading"][0]["value"] == "7300"
        call.getDataPeriod("2026-12-18", "2026-12-19")

        assert tok.call_count == 1, "le jeton doit être réutilisé"
        assert get.call_count == 2
        req = get.request_history[0]
        assert req.headers["Authorization"] == "Bearer jeton-1"
        assert req.headers[V2.FORMAT_HEADER] == "2026"
        assert req.qs == {"use_cache": ["true"], "start": ["2026-12-19"],
                          "end": ["2026-12-20"]}
        assert "client_secret=" + CLIENT_SECRET in tok.request_history[0].text

    # aucun secret ni jeton dans les journaux
    assert CLIENT_SECRET not in caplog.text
    assert "jeton-1" not in caplog.text


def test_call_token_refresh_on_401():
    with requests_mock.Mocker() as m:
        tok = m.post(BASE + V2.TOKEN_PATH, [
            {"json": {"access_token": "vieux"}},
            {"json": {"access_token": "neuf"}},
        ])
        get = m.get(f"{BASE}/enedis/consumption/daily/{PDL}", [
            {"status_code": 401, "json": {"detail": "token expired"}},
            {"json": envelope(daily([("2026-12-19", "10")]))},
        ])
        data, _ = makeCall().getDataPeriod("2026-12-19", "2026-12-20")
        assert data["meter_reading"]["interval_reading"][0]["value"] == "10"
        assert tok.call_count == 2 and get.call_count == 2
        assert get.request_history[1].headers["Authorization"] == "Bearer neuf"


def test_call_bad_credentials():
    with requests_mock.Mocker() as m:
        m.post(BASE + V2.TOKEN_PATH, status_code=401,
               json={"detail": "invalid client"})
        data, _ = makeCall().getDataPeriod("2026-12-19", "2026-12-20")
        assert data["error_code"] == "V2_AUTH"

    call = myCall()
    call.setParam(PDL, "ancienTokenV1", "test", SERVICE)
    with requests_mock.Mocker() as m:
        data, _ = call.getDataPeriod("2026-12-19", "2026-12-20")
        assert data["error_code"] == "V2_CONFIG"
        assert m.call_count == 0


def test_v1_untouched():
    """Le service V1 continue d'utiliser ses propres adresses et en-têtes."""
    with requests_mock.Mocker() as m:
        get = m.get(requests_mock.ANY, json={"meter_reading": {"interval_reading": [
            {"value": "1", "date": "2026-12-19"}]}})
        call = myCall()
        call.setParam(PDL, "tokenV1", "test", "myElectricalData")
        call.saveApiReturn = lambda *a, **k: None
        data, _ = call.getDataPeriod("2026-12-19", "2026-12-20")
        assert data["meter_reading"]["interval_reading"][0]["value"] == "1"
        assert get.request_history[0].url.startswith(
            "https://www.myelectricaldata.fr/daily_consumption/")
        assert get.request_history[0].headers["Authorization"] == "tokenV1"


# ------------------------------------------- bout en bout via le client


def test_end_to_end_client():
    today = datetime.date.today()
    hier = (today - datetime.timedelta(1)).strftime("%Y-%m-%d")
    # 22h30-06h30 en heures creuses : 16 demi-heures creuses, 32 pleines
    watts = [2000] * 48
    with requests_mock.Mocker() as m:
        mockToken(m)
        m.get(f"{BASE}/enedis/contract/{PDL}", json=envelope(CONTRACT))
        m.get(f"{BASE}/enedis/consumption/daily/{PDL}",
              json=envelope(daily([(hier, "48000")])))
        m.get(f"{BASE}/enedis/consumption/detail/{PDL}",
              json=envelope(detail(hier, watts)))

        myE = myClientEnedis(TOKEN, PDL, serviceEnedis=SERVICE)
        myE.updateContract()
        assert myE.contract.isLoaded
        assert myE.contract.getsubscribed_power() == "9 kVA"
        myE.contract.updateHCHP()
        assert myE.contract.getHeuresCreuses() == [
            ["22:30", "23:59"], ["00:00", "06:30"]]

        myE.updateYesterday(withControl=False)
        assert myE.getYesterday().getValue() == 48000

        myE.updateDataYesterdayHCHP(withControl=False)
        hchp = myE.getYesterdayHCHP()
        # 2000 W par demi-heure = 1000 Wh ; 16 créneaux creux, 32 pleins
        assert hchp.getHC() == 16000
        assert hchp.getHP() == 32000


def test_force_update_ignores_time_window(monkeypatch):
    myE = myClientEnedis(TOKEN, PDL, serviceEnedis=SERVICE)
    monkeypatch.setattr(myE, "getHoraireMin", lambda: 2359)  # plage fermée
    monkeypatch.setattr(myE, "getTimeLastCall", lambda: datetime.datetime.now())
    assert myE.getHorairePossible() is False
    assert myE.getCallPossible() is False
    myE.setForceUpdate(True)
    assert myE.getHorairePossible() is True
    assert myE.getCallPossible() is True
    myE.setForceUpdate(False)
    assert myE.getCallPossible() is False


def test_summarize_hides_bulk():
    out = V2.summarize(envelope(daily([("2026-12-01", "1"), ("2026-12-02", "2")])))
    points = out["data"]["grandeur"]["premier"]["points"]
    assert points["liste"] == 2 and points["premier"] == {"v": "1", "d": "2026-12-01"}


def test_measure_empty_is_no_data_error():
    """Liste de points vide : erreur lisible, jamais d'IndexError en aval."""
    from custom_components.myenedis.myCheckData import myCheckData

    empty = {"idPrm": PDL, "grandeur": [{"unite": "Wh", "points": []}]}
    out = V2.measureFromV2(empty, "daily_consumption")
    assert out["error_code"] == V2.NO_DATA_CODE
    # sur une période, c'est traité comme « pas de donnée », sans exception
    assert myCheckData().checkDataPeriod(out) is False
    out = V2.measureFromV2({"meter_reading": {"interval_reading": []}},
                           "daily_consumption")
    assert out["error_code"] == V2.NO_DATA_CODE


def test_user_message_unpublished_day():
    text = V2.userMessage(
        "ENEDIS_ERROR",
        "Failed to fetch 2026-12-21 to 2026-12-22: Not Found: "
        "La sous-ressource demandée n existe pas.",
    )
    assert text == V2.userMessage(V2.NO_DATA_CODE)
    assert V2.userMessage("ENEDIS_ERROR", "autre panne") == "autre panne (ENEDIS_ERROR)"


def test_quota_pause_enedis_retry_at():
    import datetime as dt

    V2.QuotaPause.clear()
    now = dt.datetime(2026, 12, 22, 4, 20, tzinfo=dt.timezone.utc)
    assert not V2.QuotaPause.note({"success": True, "data": {}}, now)
    assert not V2.QuotaPause.note({"error": {"code": "ENEDIS_ERROR"}}, now)
    body = {"success": False, "error": {"code": "ENEDIS_RATE_LIMITED", "message": "x",
            "retry_at": "2026-12-22T05:00:00Z", "reason": "hourly_limit"}}
    assert V2.QuotaPause.note(body, now)
    assert V2.QuotaPause.until == dt.datetime(2026, 12, 22, 5, 0, tzinfo=dt.timezone.utc)
    assert V2.QuotaPause.active(now)
    assert "Quota Enedis atteint, reprise prévue vers" in V2.QuotaPause.message()
    # l'heure de reprise passée, la pause tombe d'elle-même
    assert not V2.QuotaPause.active(now + dt.timedelta(minutes=41))
    assert V2.QuotaPause.until is None


def test_quota_pause_without_retry_at():
    import datetime as dt

    V2.QuotaPause.clear()
    now = dt.datetime(2026, 12, 22, 4, 20, tzinfo=dt.timezone.utc)
    # refus d'Enedis sans heure : une heure d'attente
    V2.QuotaPause.note({"error": {"code": "ENEDIS_RATE_LIMITED"}}, now)
    assert V2.QuotaPause.until == now + dt.timedelta(hours=1)
    # quota du compte sur la passerelle : jusqu'à minuit UTC
    V2.QuotaPause.note({"error": {"code": "RATE_LIMIT_EXCEEDED"}}, now)
    assert V2.QuotaPause.until == dt.datetime(2026, 12, 23, 0, 0, tzinfo=dt.timezone.utc)
    assert "Quota de la passerelle atteint" in V2.QuotaPause.message()
    V2.QuotaPause.clear()


def test_error_answer_custom_text():
    answer = V2.errorAnswer("UNAVAILABLE", "interne", "Phrase affichée.")
    assert answer[V2.USER_MESSAGE] == "Phrase affichée."
    assert V2.errorAnswer("UNAVAILABLE")[V2.USER_MESSAGE].startswith("Appels suspendus")
