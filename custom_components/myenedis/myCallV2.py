"""Accès à la passerelle MyElectricalData V2 (https://www.v2.myelectricaldata.fr).

La V2 diffère de la V1 sur quatre points, tous traités ici :

* authentification OAuth 2.0 « client credentials » : un couple
  ``client_id`` / ``client_secret`` est échangé contre un jeton temporaire ;
* chemins et paramètres des appels ;
* réponses enveloppées dans ``{"success": bool, "data": ..., "error": {...}}`` ;
* mesures au format Enedis Data Connect 2026 (``grandeur[].points[]``).

Tout est reconverti dans la forme que le reste de l'intégration sait déjà lire
(``meter_reading`` / ``interval_reading``, ``customer.usage_points``), de sorte
qu'aucun capteur n'a besoin d'être modifié.

Dans la configuration, le champ « token » reçoit ``client_id:client_secret``.
"""
from __future__ import annotations

import base64
import datetime
import json
import logging
import re
import threading
from typing import Any

from . import apiconst as API

try:
    from .const import __nameMyEnedis__
except ImportError:  # pragma: no cover
    from const import __nameMyEnedis__  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__nameMyEnedis__)

BASE_URL = "https://www.v2.myelectricaldata.fr/api"
TOKEN_PATH = "/accounts/token"

# Sans cet en-tête, la passerelle sert l'ancien format, annoncé comme obsolète.
FORMAT_HEADER = "X-MED-Format"
FORMAT_2026 = "2026"

# Nom du service V1 -> chemin V2
PATHS = {
    "contracts": "/enedis/contract/{pdl}",
    "daily_consumption": "/enedis/consumption/daily/{pdl}",
    "daily_consumption_max_power": "/enedis/power/{pdl}",
    "daily_production": "/enedis/production/daily/{pdl}",
    "consumption_load_curve": "/enedis/consumption/detail/{pdl}",
}
# Au-delà de 7 jours, Enedis refuse la courbe de charge en un seul appel :
# la passerelle propose un chemin « batch » qui découpe la période.
BATCH_PATHS = {
    "consumption_load_curve": "/enedis/consumption/detail/batch/{pdl}",
}
LOAD_CURVE_MAX_DAYS = 7
LOAD_CURVE_TYPES = ("consumption_load_curve",)
DAILY_TYPES = ("daily_consumption", "daily_production")

TEMPO_TYPE = "rte/tempo"
ECOWATT_TYPE = "rte/ecowatt"

# Code Enedis « pas de mesure sur la période », déjà géré par myCheckData
NO_DATA_CODE = "ADAM-ERR0123"

# Refus de quota renvoyés par la passerelle
QUOTA_CODES = ("RATE_LIMIT_EXCEEDED", "ENEDIS_RATE_LIMITED")

# Marge de renouvellement du jeton avant son expiration
TOKEN_MARGIN = datetime.timedelta(minutes=5)
TOKEN_DEFAULT_LIFETIME = datetime.timedelta(hours=1)

REQUEST_TIMEOUT = 30

# Pause aléatoire avant chaque appel, en secondes
MIN_CALL_DELAY = 1.0
MAX_CALL_DELAY = 5.0

_FORMAT_YMD = "%Y-%m-%d"
_FORMAT_YMD_HMS = "%Y-%m-%d %H:%M:%S"
_ADAM_CODE = re.compile(r"ADAM-[A-Z]+-?\d+")
_INTERVAL = re.compile(r"PT(\d+)M")
_HC_RANGE = re.compile(r"(\d{1,2})\s*[hH:]\s*(\d{2})\s*-\s*(\d{1,2})\s*[hH:]\s*(\d{2})")


class CredentialsError(Exception):
    """Le champ « token » n'a pas la forme client_id:client_secret."""


class AuthError(Exception):
    """La passerelle a refusé de délivrer un jeton."""


def maskSecret(value: Any) -> str:
    """Rend une valeur sensible affichable dans un journal."""
    text = "" if value is None else str(value)
    if len(text) <= 8:
        return "***"
    return f"{text[:4]}***{text[-2:]}"


def splitCredentials(token: Any) -> tuple[str, str]:
    """``"cli_xxx:secret"`` -> ``("cli_xxx", "secret")``."""
    text = "" if token is None else str(token).strip()
    client_id, sep, client_secret = text.partition(":")
    client_id, client_secret = client_id.strip(), client_secret.strip()
    if not sep or not client_id or not client_secret:
        raise CredentialsError(
            "Pour MyElectricalData V2, le champ token doit contenir "
            "client_id:client_secret (identifiants visibles dans "
            "Paramètres > API sur www.v2.myelectricaldata.fr)."
        )
    return client_id, client_secret


# Clé ajoutée aux erreurs V2 : phrase courte affichée telle quelle par la carte
USER_MESSAGE = "user_message"

_USER_MESSAGES = {
    "ADAM-ERR0123": "Données pas encore publiées par Enedis, nouvel essai plus tard.",
    "V2_AUTH": "Identifiants MyElectricalData V2 refusés : vérifiez le Client ID "
    "et le Client Secret.",
    "V2_CONFIG": "Identifiants MyElectricalData V2 manquants : ouvrez les options "
    "de l'intégration.",
    "UNAVAILABLE": "Appels suspendus pour le moment, nouvel essai plus tard.",
    "UNKERROR_TIMEOUT": "MyElectricalData ne répond pas, nouvel essai plus tard.",
    "UNKERROR_NETWORK": "MyElectricalData est injoignable, nouvel essai plus tard.",
    "500": "MyElectricalData est momentanément indisponible, nouvel essai plus tard.",
}


def userMessage(code: Any, message: Any = "") -> str:
    """Phrase lisible pour une erreur, à afficher sur la carte."""
    known = _USER_MESSAGES.get(str(code))
    if known:
        return known
    text = str(message or "").strip()
    # Réponse d'Enedis pour une journée qui n'est pas encore publiée
    if "sous-ressource" in text or "Not Found" in text:
        return _USER_MESSAGES[NO_DATA_CODE]
    return f"{text} ({code})" if text else f"Erreur {code}"


class QuotaPause:
    """Pause demandée par la passerelle après un refus de quota.

    La passerelle interroge Enedis avec un identifiant partagé entre tous ses
    utilisateurs. Quand le quota est atteint, elle indique à partir de quelle
    heure redemander : insister avant ne ferait que consommer ce quota commun.
    """

    until: datetime.datetime | None = None
    account: bool = False

    @classmethod
    def note(cls, body: Any, now: datetime.datetime | None = None) -> bool:
        """Enregistre la pause si la réponse est un refus de quota."""
        error = body.get("error") if isinstance(body, dict) else None
        if not isinstance(error, dict) or error.get("code") not in QUOTA_CODES:
            return False
        now = now or datetime.datetime.now(datetime.timezone.utc)
        cls.account = error.get("code") == "RATE_LIMIT_EXCEEDED"
        until = None
        try:
            if error.get("retry_at"):
                until = datetime.datetime.fromisoformat(
                    str(error["retry_at"]).replace("Z", "+00:00")
                )
                if until.tzinfo is None:
                    until = until.replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            until = None
        if until is None and cls.account:
            # Quota du compte sur la passerelle : remis à zéro à minuit UTC
            until = (now + datetime.timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
        cls.until = until or now + datetime.timedelta(hours=1)
        return True

    @classmethod
    def active(cls, now: datetime.datetime | None = None) -> bool:
        now = now or datetime.datetime.now(datetime.timezone.utc)
        if cls.until is not None and now >= cls.until:
            cls.until = None
        return cls.until is not None

    @classmethod
    def message(cls) -> str:
        """Phrase à afficher sur la carte, avec l'heure locale de reprise."""
        origin = "de la passerelle" if cls.account else "Enedis"
        if cls.until is None:
            return f"Quota {origin} atteint, nouvel essai plus tard."
        try:
            # Fuseau configuré dans Home Assistant, pas celui du système
            from homeassistant.util import dt as dt_util

            local = dt_util.as_local(cls.until)
        except ImportError:
            local = cls.until.astimezone()
        return f"Quota {origin} atteint, reprise prévue vers {local:%H:%M}."

    @classmethod
    def clear(cls) -> None:
        cls.until = None
        cls.account = False


def errorAnswer(code: Any, message: Any = "", text: str | None = None) -> dict[str, Any]:
    """Erreur dans la forme attendue par myCheckData et myContrat.

    ``text`` remplace la phrase affichée à l'utilisateur.
    """
    return {
        API.ERROR_CODE: code,
        USER_MESSAGE: text or userMessage(code, message),
        API.TAG: str(code),
        API.DESCRIPTION: str(message),
        API.ENEDIS_RETURN: {
            API.ENEDIS_RETURN_ERROR: str(code),
            API.ENEDIS_RETURN_MESSAGE: str(message),
        },
    }


# --------------------------------------------------------------------- jeton


def _jwtExpiry(token: str) -> datetime.datetime | None:
    """Date d'expiration portée par un JWT (signature non vérifiée)."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
        return datetime.datetime.fromtimestamp(
            int(claims["exp"]), datetime.timezone.utc
        )
    except Exception:
        return None


class TokenStore:
    """Jetons d'accès en mémoire, un par client_id, partagés entre capteurs."""

    _tokens: dict[str, tuple[str, datetime.datetime]] = {}
    _lock = threading.Lock()

    @staticmethod
    def _now() -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc)

    @classmethod
    def invalidate(cls, client_id: str) -> None:
        with cls._lock:
            cls._tokens.pop(client_id, None)

    @classmethod
    def get(
        cls,
        session,
        client_id: str,
        client_secret: str,
        base_url: str = BASE_URL,
        force: bool = False,
    ) -> str:
        """Renvoie un jeton valide, en en demandant un nouveau si nécessaire."""
        with cls._lock:
            cached = cls._tokens.get(client_id)
            if not force and cached and cls._now() < cached[1] - TOKEN_MARGIN:
                return cached[0]

            _LOGGER.debug("MyElectricalData V2 : demande d'un jeton d'accès")
            response = session.post(
                base_url + TOKEN_PATH,
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=REQUEST_TIMEOUT,
            )
            try:
                body = response.json()
            except ValueError:
                body = {}
            if isinstance(body, dict) and isinstance(body.get("data"), dict):
                body = {**body, **body["data"]}
            access_token = body.get("access_token") if isinstance(body, dict) else None
            if response.status_code >= 400 or not access_token:
                raise AuthError(
                    f"jeton refusé (HTTP {response.status_code}) : "
                    f"{_errorMessage(body) or 'vérifiez client_id et client_secret'}"
                )

            access_token = str(access_token)
            try:
                expires_in = int(body.get("expires_in") or 0)
            except (TypeError, ValueError):
                expires_in = 0
            if expires_in > 0:
                expiry = cls._now() + datetime.timedelta(seconds=expires_in)
            else:
                expiry = _jwtExpiry(access_token) or (
                    cls._now() + TOKEN_DEFAULT_LIFETIME
                )
            cls._tokens[client_id] = (access_token, expiry)
            return access_token


# ------------------------------------------------------------------- requête


def _parseDate(value: Any) -> datetime.date | None:
    try:
        return datetime.datetime.strptime(str(value)[:10], _FORMAT_YMD).date()
    except (TypeError, ValueError):
        return None


def buildRequest(data: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """Charge utile V1 (``type``, ``usage_point_id``, ``start``, ``end``)
    -> chemin et paramètres V2."""
    kind = data["type"]
    start, end = data.get("start"), data.get("end")

    if kind in (TEMPO_TYPE, ECOWATT_TYPE):
        # La passerelle filtre sur un jour stocké en UTC, ce qui peut écarter
        # le premier jour demandé : on élargit d'un jour de chaque côté et on
        # filtre ensuite sur la date renvoyée.
        first, last = _parseDate(start), _parseDate(end)
        params = {}
        if first and last:
            params = {
                "start_date": (first - datetime.timedelta(days=1)).isoformat(),
                "end_date": (last + datetime.timedelta(days=1)).isoformat(),
            }
        return ("/tempo/days" if kind == TEMPO_TYPE else "/ecowatt/history"), params

    if kind not in PATHS:
        raise ValueError(f"service inconnu pour MyElectricalData V2 : {kind}")

    template = PATHS[kind]
    params = {"use_cache": "true"}
    if kind != "contracts" and start and end:
        params["start"] = str(start)[:10]
        params["end"] = str(end)[:10]
        first, last = _parseDate(start), _parseDate(end)
        if (
            kind in BATCH_PATHS
            and first
            and last
            and (last - first).days > LOAD_CURVE_MAX_DAYS
        ):
            template = BATCH_PATHS[kind]
    return template.format(pdl=data["usage_point_id"]), params


# ------------------------------------------------------------------- réponse


def _errorMessage(body: Any) -> str:
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error.get("code") or "")
        if isinstance(error, str):
            return error
        for key in ("detail", "message"):
            if body.get(key):
                return str(body[key])
    return ""


def _errorCode(body: Any, status: int) -> Any:
    """Code d'erreur le plus utile pour le reste de l'intégration."""
    message = _errorMessage(body)
    # Les contrôles existants reconnaissent les codes Enedis (ADAM-ERR0069...)
    found = _ADAM_CODE.search(json.dumps(body, default=str) if body else "")
    if found:
        return found.group(0)
    code = None
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        code = body["error"].get("code")
    if code in QUOTA_CODES:
        return "UNAVAILABLE"
    if code:
        return str(code)
    if status >= 500:
        return 500  # traité comme une indisponibilité passagère
    if status >= 400:
        return f"HTTP_{status}"
    return message or "UNKERROR"


def summarize(body: Any, depth: int = 0) -> Any:
    """Forme d'une réponse brute, pour le diagnostic : clés, tailles des
    listes et premier élément, sans recopier toutes les mesures."""
    if depth > 6:
        return "..."
    if isinstance(body, dict):
        return {str(k): summarize(v, depth + 1) for k, v in list(body.items())[:25]}
    if isinstance(body, list):
        return {
            "liste": len(body),
            "premier": summarize(body[0], depth + 1) if body else None,
            "dernier": summarize(body[-1], depth + 1) if len(body) > 1 else None,
        }
    if isinstance(body, str) and len(body) > 80:
        return body[:80] + "..."
    return body


def decodeResponse(kind: str, status: int, body: Any, data: dict[str, Any]) -> Any:
    """Réponse brute de la passerelle -> forme attendue par l'intégration."""
    if status >= 400:
        return errorAnswer(_errorCode(body, status), _errorMessage(body))

    payload = body
    if isinstance(body, dict) and "success" in body:
        if body["success"] is not True:
            return errorAnswer(_errorCode(body, status), _errorMessage(body))
        if isinstance(body.get("error"), dict) and body["error"].get("code"):
            # Exemple : PARTIAL_DATA, la passerelle a servi son cache.
            _LOGGER.warning(
                "MyElectricalData V2 : réponse partielle (%s)", _errorMessage(body)
            )
        payload = body.get("data")

    try:
        if kind == "contracts":
            return contractFromV2(payload, str(data.get("usage_point_id")))
        if kind == TEMPO_TYPE:
            return tempoFromV2(payload, data.get("start"), data.get("end"))
        if kind == ECOWATT_TYPE:
            return ecowattFromV2(payload, data.get("start"), data.get("end"))
        return measureFromV2(payload, kind)
    except Exception as error:  # réponse inattendue : ne jamais faire tomber HA
        _LOGGER.error(
            "MyElectricalData V2 : réponse %s illisible (%s) : %s",
            kind,
            repr(error),
            summarize(payload),
        )
        return errorAnswer("UNKERROR_PAYLOAD", repr(error))


# ----------------------------------------------------------------- mesures


def _intervalMinutes(interval: Any) -> int:
    found = _INTERVAL.search(str(interval or ""))
    return int(found.group(1)) if found else 30


def _value(raw: Any) -> str | None:
    """L'intégration fait ``int(valeur)`` : on garantit un entier en texte."""
    try:
        return str(int(round(float(raw))))
    except (TypeError, ValueError):
        return None


def _endOfInterval(date: Any, interval: Any) -> str:
    """La passerelle V2 date chaque point de courbe de charge au DÉBUT de
    l'intervalle ; l'intégration attend, comme en V1, la FIN de l'intervalle."""
    text = str(date)[:19].replace("T", " ")
    try:
        start = datetime.datetime.strptime(text, _FORMAT_YMD_HMS)
    except ValueError:
        return text
    return (start + datetime.timedelta(minutes=_intervalMinutes(interval))).strftime(
        _FORMAT_YMD_HMS
    )


def measureFromV2(payload: Any, kind: str) -> Any:
    """Mesure V2 -> ``{"meter_reading": {"interval_reading": [...]}}``."""
    if not isinstance(payload, dict):
        return payload

    meta: dict[str, Any] = {}
    if isinstance(payload.get("grandeur"), list):  # format 2026
        grandeurs = payload["grandeur"]
        grandeur = grandeurs[0] if grandeurs and isinstance(grandeurs[0], dict) else {}
        periode = payload.get("periode") or {}
        points = [
            {
                "value": p.get("v"),
                "date": p.get("d"),
                "interval_length": p.get("p"),
                "measure_type": p.get("n"),
            }
            for p in grandeur.get("points") or []
            if isinstance(p, dict)
        ]
        meta = {
            "usage_point_id": payload.get("idPrm"),
            "start": periode.get("dateDebut"),
            "end": periode.get("dateFin"),
            "quality": payload.get("etapeMetier"),
            "reading_type": {
                "unit": grandeur.get("unite"),
                "measurement_kind": grandeur.get("grandeurPhysique"),
            },
        }
    elif isinstance(payload.get(API.METER_READING), dict):  # ancien format
        meta = {
            k: v for k, v in payload[API.METER_READING].items() if k != "interval_reading"
        }
        points = [
            p
            for p in payload[API.METER_READING].get("interval_reading") or []
            if isinstance(p, dict)
        ]
    else:
        return payload

    readings = []
    for point in points:
        value = _value(point.get("value"))
        date = point.get("date")
        if value is None or not date:
            continue
        reading: dict[str, Any] = {"value": value}
        if kind in LOAD_CURVE_TYPES:
            interval = point.get("interval_length") or "PT30M"
            reading["date"] = _endOfInterval(date, interval)
            reading["interval_length"] = interval
        elif kind in DAILY_TYPES:
            reading["date"] = str(date)[:10]
        else:
            reading["date"] = str(date)[:19].replace("T", " ")
        if point.get("measure_type"):
            reading["measure_type"] = point["measure_type"]
        readings.append(reading)

    if not readings:
        # La V1 signalait une période sans mesure par ce code Enedis ; la V2
        # renvoie une liste vide, que le reste de l'intégration ne sait pas
        # lire (« list index out of range »). Cas courant : les données de la
        # veille ne sont publiées par Enedis que dans la matinée.
        return errorAnswer(
            NO_DATA_CODE,
            "aucune mesure pour cette période (données pas encore publiées "
            "par Enedis ?)",
        )

    readings.sort(key=lambda r: r["date"])
    meta["interval_reading"] = readings
    return {API.METER_READING: meta}


# ------------------------------------------------------------------ contrat


def _strings(raw: Any) -> list[str]:
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, dict):
        raw = list(raw.values())
    if isinstance(raw, (list, tuple)):
        return [text for item in raw for text in _strings(item)]
    return []


def offpeakText(raw: Any) -> str | None:
    """Heures creuses -> ``"HC (22H00-06H00;12H00-14H00)"``, forme que
    ``myContrat.getcleanoffpeak_hours`` sait découper. ``None`` si illisible."""
    ranges: list[str] = []
    for text in _strings(raw):
        for h1, m1, h2, m2 in _HC_RANGE.findall(text):
            item = f"{h1.zfill(2)}H{m1}-{h2.zfill(2)}H{m2}"
            if item not in ranges:
                ranges.append(item)
    return f"HC ({';'.join(ranges)})" if ranges else None


def _power(raw: Any) -> str:
    unit = "kVA"
    if isinstance(raw, dict):
        unit = raw.get("unit") or unit
        raw = raw.get("value")
    if raw is None or raw == "":
        return "???"
    return f"{str(raw).replace('kVA', '').strip()} {unit}"


def _isInjection(contract: dict[str, Any]) -> bool:
    return "GRD-A" in str(contract.get("contract_type") or "") or str(
        contract.get("segment") or ""
    ).startswith("P")


def contractFromV2(payload: Any, pdl: str) -> Any:
    """Contrat V2 -> ``{"customer": {"usage_points": [...]}}``."""
    if not isinstance(payload, dict) or "customer" in payload:
        return payload
    if "situation_contrat" not in payload:
        return payload

    situations = payload.get("situation_contrat") or []
    if isinstance(situations, dict):
        situations = [situations]
    situations = [s for s in situations if isinstance(s, dict)]
    # Un site en autoconsommation porte deux contrats : on garde le soutirage.
    consumption = next(
        (s for s in situations if not _isInjection(s)),
        situations[0] if situations else {},
    )
    synthese = payload.get("synthese_contrat") or {}
    comptage = payload.get("comptage") or {}

    activation = (
        synthese.get("consumption_last_activation_date")
        or synthese.get("generation_last_activation_date")
        or consumption.get("contract_start")
        # myContrat tronque cette date sans vérifier qu'elle existe : on
        # fournit une date ancienne plutôt que rien, pour ne borner aucune période.
        or "2000-01-01"
    )
    contracts = {
        "segment": consumption.get("segment"),
        "subscribed_power": _power(consumption.get("subscribed_power")),
        "distribution_tariff": consumption.get("distribution_tariff"),
        "contract_type": consumption.get("contract_type"),
        "last_activation_date": str(activation)[:10],
    }
    offpeak = offpeakText((comptage.get("relais") or {}).get("plageHeuresCreuses"))
    if offpeak:
        contracts["offpeak_hours"] = offpeak
    return {
        "customer": {
            "usage_points": [
                {"usage_point": {"usage_point_id": pdl}, "contracts": contracts}
            ]
        }
    }


# ---------------------------------------------------------- Tempo / EcoWatt


def _inRange(day: str, start: Any, end: Any) -> bool:
    first = str(start)[:10] if start else None
    last = str(end)[:10] if end else None
    return (first is None or day >= first) and (last is None or day <= last)


def tempoFromV2(payload: Any, start: Any, end: Any) -> Any:
    """``[{"date": ..., "color": ...}]`` -> ``{"AAAA-MM-JJ": couleur}``."""
    if not isinstance(payload, list):
        return payload if isinstance(payload, dict) else {}
    result = {}
    for day in payload:
        if isinstance(day, dict) and day.get("date") and day.get("color"):
            date = str(day["date"])[:10]
            if _inRange(date, start, end):
                result[date] = day["color"]
    return result


def ecowattFromV2(payload: Any, start: Any, end: Any) -> Any:
    """Signaux EcoWatt V2 -> ``{jour: {"value", "message", "detail": {heure: v}}}``."""
    if not isinstance(payload, list):
        return payload if isinstance(payload, dict) else {}
    try:
        from zoneinfo import ZoneInfo

        paris: Any = ZoneInfo("Europe/Paris")
    except Exception:  # pragma: no cover
        paris = None

    result = {}
    for signal in payload:
        if not isinstance(signal, dict) or not signal.get("periode"):
            continue
        try:
            periode = datetime.datetime.fromisoformat(
                str(signal["periode"]).replace("Z", "+00:00")
            )
        except ValueError:
            continue
        # « periode » est le minuit local stocké en UTC (le 13 = le 12 à 23:00Z)
        if periode.tzinfo is None:
            periode = periode.replace(tzinfo=datetime.timezone.utc)
        day = (periode.astimezone(paris) if paris else periode).date().isoformat()
        if not _inRange(day, start, end):
            continue
        result[day] = {
            "value": signal.get("dvalue"),
            "message": signal.get("message") or "",
            "detail": {
                f"{day} {hour:02d}:00:00": value
                for hour, value in enumerate(signal.get("values") or [])
            },
        }
    return result
