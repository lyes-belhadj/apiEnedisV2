"""Compteurs du tableau Énergie."""
import datetime
from types import SimpleNamespace

import custom_components.myenedis.counters as C


def client(readings=None, yesterday=None, hp=0.25, hc=0.15, daysHP=None, daysHC=None, peak=True):
    data = None
    if readings is not None:
        data = {"meter_reading": {"interval_reading": [{"date": d, "value": str(v)} for d, v in readings]}}
    y = yesterday or (None, 0)
    return SimpleNamespace(
        getLast7Days=lambda: SimpleNamespace(_data=data),
        getYesterday=lambda: SimpleNamespace(getDateDeb=lambda: y[0], getValue=lambda: y[1]),
        getLast7DaysDetails=lambda: SimpleNamespace(
            getDaysHP=lambda: daysHP or {}, getDaysHC=lambda: daysHC or {}
        ),
        contract=SimpleNamespace(_getHCHPfromHour=lambda h: peak),
        _heuresPleinesCost=hp,
        _heuresCreusesCost=hc,
    )


def test_collect_days_merges_week_and_yesterday():
    c = client([("2026-12-19", 7000), ("2026-12-20 00:00:00", 8115)], ("2026-12-21", 6429))
    assert C.collectDays(c) == {"2026-12-19": 7000, "2026-12-20": 8115, "2026-12-21": 6429}
    # données absentes ou illisibles : aucune exception
    assert C.collectDays(SimpleNamespace()) == {}
    assert C.collectDays(client([("n'importe quoi", 5)])) == {}


def test_new_counter_starts_without_backlog():
    days = {"2026-12-19": 7000, "2026-12-20": 8115, "2026-12-21": 0}
    assert C.firstDay(days) == "2026-12-20"
    assert C.firstDay({}) is None
    assert C.pendingDays(days, None) == []


def test_each_day_counted_once_in_order():
    days = {"2026-12-19": 7000, "2026-12-20": 8115, "2026-12-21": 6429}
    assert C.pendingDays(days, "2026-12-19") == [("2026-12-20", 8115), ("2026-12-21", 6429)]
    assert C.pendingDays(days, "2026-12-21") == []
    # une journée finale à zéro n'est pas encore publiée : on l'attend
    days["2026-12-22"] = 0
    assert C.pendingDays(days, "2026-12-20") == [("2026-12-21", 6429)]
    # une journée à zéro suivie d'une journée publiée est une vraie journée nulle
    days["2026-12-23"] = 500
    assert C.pendingDays(days, "2026-12-21") == [("2026-12-22", 0), ("2026-12-23", 500)]


def test_day_price_base_and_offpeak():
    assert C.dayPrice(client(), "2026-12-20") == 0.25  # pas de détail : prix heures pleines
    c = client(daysHP={"2026-12-20": 6000}, daysHC={"2026-12-20": 2000})
    assert abs(C.dayPrice(c, "2026-12-20") - (6000 * 0.25 + 2000 * 0.15) / 8000) < 1e-9


def test_current_price():
    assert C.currentPrice(client(peak=True)) == 0.25
    assert C.currentPrice(client(peak=False)) == 0.15
    assert C.currentPrice(SimpleNamespace(_heuresPleinesCost=0.2001)) == 0.2001


def test_force_delay():
    now = datetime.datetime(2026, 12, 22, 5, 0)
    assert C.forceAllowed(None, now)
    assert not C.forceAllowed(now - datetime.timedelta(minutes=9), now)
    assert C.forceAllowed(now - datetime.timedelta(minutes=10), now)
