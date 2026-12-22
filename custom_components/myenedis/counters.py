"""Compteurs pour le tableau Énergie de Home Assistant.

Les capteurs historiques ne conviennent pas bien au tableau Énergie : le cumul
annuel dépend d'une demande portant sur toute l'année et peut reculer ou
bondir, le détail horaire est recalculé à chaque rafraîchissement.

Les compteurs définis ici ajoutent chaque journée publiée par Enedis une seule
fois, dans l'ordre. Ils ne peuvent ni reculer ni compter une journée deux fois.
Ce module ne contient que le calcul, sans dépendance à Home Assistant.
"""
from __future__ import annotations

import datetime
from typing import Any

try:
    from . import apiconst as API
except ImportError:
    import apiconst as API  # type: ignore[no-redef]

# Délai minimal entre deux mises à jour forcées (événement update_enedis)
FORCE_MIN_DELAY = datetime.timedelta(minutes=10)


def _day(value: Any) -> str | None:
    """Date au format AAAA-MM-JJ, ou None si la valeur n'en est pas une."""
    text = str(value or "")[:10]
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return None
    return text


def collectDays(client: Any) -> dict[str, int]:
    """Consommations journalières connues du client, en Wh, par date.

    Sources : le relevé des sept derniers jours, puis la veille.
    """
    days: dict[str, int] = {}
    try:
        data = getattr(client.getLast7Days(), "_data", None)
        if isinstance(data, dict) and API.METER_READING in data:
            for reading in data[API.METER_READING].get("interval_reading", []):
                day = _day(reading.get("date"))
                if day is not None:
                    days[day] = int(float(reading.get("value", 0)))
    except Exception:  # noqa: BLE001 - une donnée illisible ne bloque pas le compteur
        pass
    try:
        yesterday = client.getYesterday()
        day = _day(yesterday.getDateDeb())
        if day is not None and yesterday.getValue() > 0:
            days[day] = int(yesterday.getValue())
    except Exception:  # noqa: BLE001
        pass
    return days


def pendingDays(days: dict[str, int], lastDay: str | None) -> list[tuple[str, int]]:
    """Journées à ajouter, dans l'ordre, après ``lastDay``.

    Les journées à zéro en fin de liste sont ignorées : il peut s'agir de
    journées pas encore publiées, qui seront reprises quand leur valeur
    arrivera.
    """
    if lastDay is None:
        return []
    pending = sorted((d, v) for d, v in days.items() if d > lastDay)
    while pending and pending[-1][1] <= 0:
        pending.pop()
    return pending


def firstDay(days: dict[str, int]) -> str | None:
    """Point de départ d'un compteur neuf : la dernière journée déjà publiée.

    Rien n'est ajouté pour l'historique, afin de ne pas créer une barre de
    rattrapage dans le tableau Énergie le jour de l'installation.
    """
    known = [d for d, v in days.items() if v > 0]
    return max(known) if known else None


def dayPrice(client: Any, day: str) -> float:
    """Prix moyen du kWh pour une journée, selon la part d'heures creuses."""
    hp = float(getattr(client, "_heuresPleinesCost", 0) or 0)
    hc = float(getattr(client, "_heuresCreusesCost", 0) or 0)
    try:
        details = client.getLast7DaysDetails()
        whHP = float(details.getDaysHP().get(day, 0) or 0)
        whHC = float(details.getDaysHC().get(day, 0) or 0)
    except Exception:  # noqa: BLE001
        whHP = whHC = 0.0
    if whHP + whHC <= 0:
        return hp
    return (whHP * hp + whHC * hc) / (whHP + whHC)


def currentPrice(client: Any, now: datetime.datetime | None = None) -> float:
    """Prix du kWh à l'instant donné (heures pleines ou creuses)."""
    hp = float(getattr(client, "_heuresPleinesCost", 0) or 0)
    hc = float(getattr(client, "_heuresCreusesCost", 0) or 0)
    now = now or datetime.datetime.now()
    try:
        peak = client.contract._getHCHPfromHour(now.strftime("%H:%M"))
    except Exception:  # noqa: BLE001
        peak = True
    return hp if peak else hc


def forceAllowed(
    last: datetime.datetime | None, now: datetime.datetime | None = None
) -> bool:
    """Une mise à jour forcée est-elle permise ?"""
    now = now or datetime.datetime.now()
    return last is None or now - last >= FORCE_MIN_DELAY
