"""Formulaires de configuration et d'options de myEnedis.

Trois écrans au plus : le choix de la passerelle, les champs propres à ce
choix (client_id / client_secret pour MyElectricalData V2, jeton pour la V1),
puis, seulement si le contrat a des heures creuses, leur prix et leurs plages.
Un formulaire Home Assistant ne sait pas masquer un champ selon une case :
d'où l'écran séparé.

Les valeurs enregistrées gardent les clés historiques de l'intégration. Pour la
V2, « token » contient ``client_id:client_secret`` : rien ne change pour les
entrées déjà créées ni pour le reste du code.
"""
from __future__ import annotations

import ast
import logging
import re
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

# Import par nom de sous-module : le paquet réaffecte son propre __name__
# (voir __init__.py), ce qui rend « from . import module » fragile.
from .myCallV2 import AuthError, CredentialsError, TokenStore, splitCredentials
from .migration import entryCode, pendingOldEntries
from .const import (  # isort:skip
    DOMAIN,
    CONF_TOKEN,
    CONF_CODE,
    CONF_SERVICE_ENEDIS,
    HC_COST,
    HP_COST,
    HEURESCREUSES_ON,
    HEURES_CREUSES,
    _ENEDIS_EnedisGateway,
    _ENEDIS_MyElectricData,
    _ENEDIS_MyElectricDataV2,
)

_LOGGER = logging.getLogger(__name__)

CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_REPRISE = "reprise"
# Clés recopiées d'une entrée de l'ancien domaine
_STORED_KEYS = (
    CONF_TOKEN,
    CONF_SERVICE_ENEDIS,
    HP_COST,
    HC_COST,
    HEURESCREUSES_ON,
    HEURES_CREUSES,
)

SERVICES = [
    {
        "value": _ENEDIS_MyElectricDataV2,
        "label": "MyElectricalData V2 (www.v2.myelectricaldata.fr)",
    },
    {
        "value": _ENEDIS_MyElectricData,
        "label": "MyElectricalData V1 (ancien jeton)",
    },
    {"value": _ENEDIS_EnedisGateway, "label": "EnedisGateway (historique)"},
]
all_repos_Gateway = [s["value"] for s in SERVICES]

_HOUR_RANGE = re.compile(
    r"(\d{1,2})\s*[hH:]\s*(\d{2})?\s*(?:-|–|à|a)\s*(\d{1,2})\s*[hH:]\s*(\d{2})?"
)

_PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
_TEXT = selector.TextSelector()


# ------------------------------------------------------------- validation


def parsePrice(value: Any) -> float:
    """``"0,2016"`` ou ``"0.2016"`` -> 0.2016 ; lève ValueError sinon."""
    text = str(value if value is not None else "").strip().replace(",", ".")
    price = float(text or "0")
    if price < 0 or price > 10:
        raise ValueError("prix hors limites")
    return price


def parseOffpeak(value: Any) -> str:
    """Heures creuses saisies -> texte de liste lu par l'intégration.

    Accepte la forme historique ``[['22:00','24:00'], ['00:00','06:00']]`` et
    une saisie libre comme ``22h30-6h30`` ou ``01:00-07:00, 12:30-14:30``.
    Une plage qui passe minuit est coupée en deux. Chaîne vide si rien n'est
    saisi (les plages du contrat Enedis sont alors utilisées).
    """
    text = str(value if value is not None else "").strip()
    if text in ("", "[]"):
        return ""

    ranges: list[list[str]] = []
    if text.startswith("["):
        try:
            parsed = ast.literal_eval(text)
        except (ValueError, SyntaxError) as error:
            raise ValueError("liste illisible") from error
        if not isinstance(parsed, (list, tuple)):
            raise ValueError("liste attendue")
        for item in parsed:
            if (
                not isinstance(item, (list, tuple))
                or len(item) != 2
                or not all(isinstance(x, str) for x in item)
            ):
                raise ValueError("plage illisible")
            ranges.append([_hhmm(item[0]), _hhmm(item[1], end=True)])
    else:
        found = _HOUR_RANGE.findall(text)
        if not found:
            raise ValueError("aucune plage reconnue")
        for h1, m1, h2, m2 in found:
            start = _hhmm(f"{h1}:{m1 or '00'}")
            end = _hhmm(f"{h2}:{m2 or '00'}", end=True)
            if start >= end:  # passe minuit
                ranges.append([start, "24:00"])
                if end != "00:00":
                    ranges.append(["00:00", end])
            else:
                ranges.append([start, end])
    return str(ranges)


def _hhmm(value: str, end: bool = False) -> str:
    hour, _, minute = value.strip().partition(":")
    h, m = int(hour), int(minute or 0)
    if end and h == 24 and m == 0:
        return "24:00"
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("heure invalide")
    return f"{h:02d}:{m:02d}"


def offpeakForDisplay(value: Any) -> str:
    """Liste enregistrée -> ``22:30-24:00, 00:00-06:30`` pour le formulaire."""
    text = str(value if value is not None else "").strip()
    if text in ("", "[]"):
        return ""
    try:
        parsed = ast.literal_eval(text)
        return ", ".join(f"{a}-{b}" for a, b in parsed)
    except Exception:
        return text


def normalize(service: str, user_input: dict[str, Any]) -> tuple[dict, dict]:
    """Saisie d'un formulaire -> (données à enregistrer, erreurs par champ)."""
    errors: dict[str, str] = {}
    data: dict[str, Any] = {CONF_SERVICE_ENEDIS: service}

    if service == _ENEDIS_MyElectricDataV2:
        client_id = str(user_input.get(CONF_CLIENT_ID) or "").strip()
        client_secret = str(user_input.get(CONF_CLIENT_SECRET) or "").strip()
        if not client_id:
            errors[CONF_CLIENT_ID] = "required"
        elif ":" in client_id or " " in client_id:
            errors[CONF_CLIENT_ID] = "client_id_invalid"
        if not client_secret:
            errors[CONF_CLIENT_SECRET] = "required"
        data[CONF_TOKEN] = f"{client_id}:{client_secret}"
    else:
        token = str(user_input.get(CONF_TOKEN) or "").strip()
        if not token:
            errors[CONF_TOKEN] = "required"
        data[CONF_TOKEN] = token

    if CONF_CODE in user_input:
        code = re.sub(r"\s", "", str(user_input.get(CONF_CODE) or ""))
        if not re.fullmatch(r"\d{14}", code):
            errors[CONF_CODE] = "pdl_invalid"
        data[CONF_CODE] = code

    for key in (HP_COST, HC_COST):
        if key not in user_input:
            continue
        try:
            data[key] = str(parsePrice(user_input.get(key)))
        except (TypeError, ValueError):
            errors[key] = "price_invalid"
            data[key] = "0.0"

    data[HEURESCREUSES_ON] = bool(user_input.get(HEURESCREUSES_ON, False))
    if HEURES_CREUSES in user_input:
        try:
            data[HEURES_CREUSES] = parseOffpeak(user_input.get(HEURES_CREUSES))
        except (TypeError, ValueError):
            errors[HEURES_CREUSES] = "offpeak_invalid"
            data[HEURES_CREUSES] = ""

    return data, errors


def normalizeOffpeak(user_input: dict[str, Any]) -> tuple[dict, dict]:
    """Saisie de l'écran « heures creuses » -> (données, erreurs par champ)."""
    errors: dict[str, str] = {}
    data: dict[str, Any] = {}
    try:
        data[HC_COST] = str(parsePrice(user_input.get(HC_COST)))
    except (TypeError, ValueError):
        errors[HC_COST] = "price_invalid"
    try:
        data[HEURES_CREUSES] = parseOffpeak(user_input.get(HEURES_CREUSES))
    except (TypeError, ValueError):
        errors[HEURES_CREUSES] = "offpeak_invalid"
    return data, errors


def withoutOffpeak(data: dict[str, Any]) -> dict[str, Any]:
    """Tarif de base : un seul prix, aucune plage.

    Le prix des heures creuses reprend le prix unique, de sorte qu'une
    consommation classée « heures creuses » par erreur soit valorisée au
    même tarif.
    """
    return {**data, HC_COST: data[HP_COST], HEURES_CREUSES: ""}


def checkCredentials(service: str, token: str) -> str | None:
    """Vérifie les identifiants V2 auprès de la passerelle (appel bloquant).

    Renvoie une clé d'erreur, ou None si tout va bien.
    """
    if service != _ENEDIS_MyElectricDataV2:
        return None
    import requests

    try:
        client_id, client_secret = splitCredentials(token)
        TokenStore.get(requests.Session(), client_id, client_secret, force=True)
    except CredentialsError:
        return "invalid_auth"
    except AuthError as error:
        _LOGGER.warning("MyElectricalData V2 : %s", error)
        return "invalid_auth"
    except requests.exceptions.RequestException as error:
        _LOGGER.warning("MyElectricalData V2 injoignable : %s", type(error).__name__)
        return "cannot_connect"
    return None


# ---------------------------------------------------------------- schémas


def serviceSchema(default: str) -> vol.Schema:
    if default not in all_repos_Gateway:
        default = _ENEDIS_MyElectricDataV2
    return vol.Schema(
        {
            vol.Required(CONF_SERVICE_ENEDIS, default=default): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=SERVICES, mode=selector.SelectSelectorMode.LIST
                )
            )
        }
    )


def detailSchema(service: str, values: dict[str, Any], withCode: bool) -> vol.Schema:
    """Champs du second écran, préremplis avec ``values``."""
    fields: dict[Any, Any] = {}
    if service == _ENEDIS_MyElectricDataV2:
        fields[
            vol.Required(CONF_CLIENT_ID, default=values.get(CONF_CLIENT_ID, ""))
        ] = _TEXT
        fields[
            vol.Required(CONF_CLIENT_SECRET, default=values.get(CONF_CLIENT_SECRET, ""))
        ] = _PASSWORD
    else:
        fields[vol.Required(CONF_TOKEN, default=values.get(CONF_TOKEN, ""))] = _PASSWORD
    if withCode:
        fields[vol.Required(CONF_CODE, default=values.get(CONF_CODE, ""))] = _TEXT
    fields[vol.Optional(HP_COST, default=str(values.get(HP_COST, "0.0")))] = _TEXT
    fields[
        vol.Optional(HEURESCREUSES_ON, default=bool(values.get(HEURESCREUSES_ON, True)))
    ] = selector.BooleanSelector()
    return vol.Schema(fields)


def offpeakSchema(values: dict[str, Any]) -> vol.Schema:
    """Écran affiché seulement si le contrat a des heures creuses."""
    return vol.Schema(
        {
            vol.Optional(HC_COST, default=str(values.get(HC_COST, "0.0"))): _TEXT,
            # « suggested_value » plutôt que « default » : le champ peut être vidé
            vol.Optional(
                HEURES_CREUSES,
                description={"suggested_value": values.get(HEURES_CREUSES, "")},
            ): _TEXT,
        }
    )


def formValues(service: str, stored: dict[str, Any]) -> dict[str, Any]:
    """Valeurs enregistrées -> valeurs affichées dans le formulaire."""
    values = dict(stored)
    token = str(stored.get(CONF_TOKEN) or "")
    if service == _ENEDIS_MyElectricDataV2:
        client_id, sep, client_secret = token.partition(":")
        # Un ancien jeton V1 ne doit pas se retrouver dans le champ client_id
        values[CONF_CLIENT_ID] = client_id if sep else ""
        values[CONF_CLIENT_SECRET] = client_secret if sep else ""
    elif ":" in token and token.startswith("cli_"):
        values[CONF_TOKEN] = ""  # identifiants V2 : inutilisables en V1
    values[HEURES_CREUSES] = offpeakForDisplay(stored.get(HEURES_CREUSES))
    return values


def stepFor(service: str) -> str:
    return "v2" if service == _ENEDIS_MyElectricDataV2 else "v1"


# ------------------------------------------------------------ configuration


class myEnedisFlowHandler(  # type: ignore[call-arg]
    config_entries.ConfigFlow, domain=DOMAIN
):
    VERSION = 1

    def __init__(self):
        self._service: str = _ENEDIS_MyElectricDataV2
        self._pending: dict[str, Any] = {}
        self._skipReprise: bool = False

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Get the options flow for this handler."""
        return myEnedisOptionsFlowHandler(config_entry)

    async def async_step_user(self, user_input=None):
        """Premier écran : choix de la passerelle."""
        if user_input is None and not self._skipReprise:
            if pendingOldEntries(self.hass):
                return await self.async_step_reprise(None)
        if user_input is not None:
            self._service = user_input[CONF_SERVICE_ENEDIS]
            return await self._async_step_detail(None)
        return self.async_show_form(
            step_id="user", data_schema=serviceSchema(self._service)
        )

    async def async_step_reprise(self, user_input=None):
        """Une configuration de l'ancienne version (domaine myEnedis) existe."""
        pending = pendingOldEntries(self.hass)
        if not pending:
            self._skipReprise = True
            return await self.async_step_user(None)
        old = pending[0]
        code = entryCode(old)
        if user_input is not None:
            if not user_input.get(CONF_REPRISE, True):
                self._skipReprise = True
                return await self.async_step_user(None)
            stored = {**old.data, **old.options}
            data = {key: stored[key] for key in _STORED_KEYS if key in stored}
            data[CONF_CODE] = code
            await self.async_set_unique_id(code)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=code, data=data)
        return self.async_show_form(
            step_id="reprise",
            data_schema=vol.Schema(
                {vol.Required(CONF_REPRISE, default=True): selector.BooleanSelector()}
            ),
            description_placeholders={"pdl": code},
        )

    async def async_step_v2(self, user_input=None):
        return await self._async_step_detail(user_input)

    async def async_step_v1(self, user_input=None):
        return await self._async_step_detail(user_input)

    async def _async_step_detail(self, user_input):
        """Second écran : identifiants, PDL, tarifs."""
        errors: dict[str, str] = {}
        values: dict[str, Any] = {}
        if user_input is not None:
            values = dict(user_input)
            data, errors = normalize(self._service, user_input)
            if not errors:
                error = await self.hass.async_add_executor_job(
                    checkCredentials, self._service, data[CONF_TOKEN]
                )
                if error:
                    errors["base"] = error
            if not errors:
                await self.async_set_unique_id(data[CONF_CODE])
                self._abort_if_unique_id_configured()
                if data[HEURESCREUSES_ON]:
                    self._pending = data
                    return await self.async_step_offpeak(None)
                data = withoutOffpeak(data)
                return self.async_create_entry(title=data[CONF_CODE], data=data)

        return self.async_show_form(
            step_id=stepFor(self._service),
            data_schema=detailSchema(self._service, values, withCode=True),
            errors=errors,
        )

    async def async_step_offpeak(self, user_input=None):
        """Troisième écran : prix et plages des heures creuses."""
        errors: dict[str, str] = {}
        values: dict[str, Any] = {}
        if user_input is not None:
            values = dict(user_input)
            extra, errors = normalizeOffpeak(user_input)
            if not errors:
                data = {**self._pending, **extra}
                return self.async_create_entry(title=data[CONF_CODE], data=data)
        return self.async_show_form(
            step_id="offpeak", data_schema=offpeakSchema(values), errors=errors
        )

    async def async_step_import(self, user_input):
        """Ancienne configuration YAML : création directe de l'entrée."""
        code = str(user_input.get(CONF_CODE, ""))
        await self.async_set_unique_id(code)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=code,
            data={
                CONF_TOKEN: user_input.get(CONF_TOKEN, ""),
                CONF_CODE: code,
                CONF_SERVICE_ENEDIS: user_input.get(
                    CONF_SERVICE_ENEDIS, _ENEDIS_EnedisGateway
                ),
                HC_COST: user_input.get(HC_COST, "0.0"),
                HP_COST: user_input.get(HP_COST, "0.0"),
                HEURESCREUSES_ON: user_input.get(HEURESCREUSES_ON, True),
                HEURES_CREUSES: user_input.get(HEURES_CREUSES, ""),
            },
        )


# ------------------------------------------------------------------ options


class myEnedisOptionsFlowHandler(config_entries.OptionsFlow):
    """Modification d'une entrée existante (roue dentée)."""

    def __init__(self, config_entry):
        # Ne pas affecter self.config_entry : depuis Home Assistant 2025.12
        # c'est une propriété en lecture seule fournie par le coeur.
        self._entry = config_entry
        stored = {**config_entry.data, **config_entry.options}
        self._stored: dict[str, Any] = stored
        self._service: str = str(
            stored.get(CONF_SERVICE_ENEDIS) or _ENEDIS_MyElectricDataV2
        )
        self._pending: dict[str, Any] = {}

    async def async_step_init(self, user_input=None):
        """Premier écran : choix de la passerelle."""
        if user_input is not None:
            self._service = user_input[CONF_SERVICE_ENEDIS]
            return await self._async_step_detail(None)
        return self.async_show_form(
            step_id="init", data_schema=serviceSchema(self._service)
        )

    async def async_step_v2(self, user_input=None):
        return await self._async_step_detail(user_input)

    async def async_step_v1(self, user_input=None):
        return await self._async_step_detail(user_input)

    async def _async_step_detail(self, user_input):
        errors: dict[str, str] = {}
        if user_input is None:
            values = formValues(self._service, self._stored)
        else:
            values = dict(user_input)
            data, errors = normalize(self._service, user_input)
            if not errors:
                error = await self.hass.async_add_executor_job(
                    checkCredentials, self._service, data[CONF_TOKEN]
                )
                if error:
                    errors["base"] = error
            if not errors:
                # Le PDL identifie l'entrée et ses capteurs : il n'est pas
                # modifiable ici. Les autres options existantes sont conservées.
                options = {**self._stored, **data}
                options[CONF_CODE] = str(self._stored.get(CONF_CODE, ""))
                if options[HEURESCREUSES_ON]:
                    self._pending = options
                    return await self.async_step_offpeak(None)
                return self.async_create_entry(title="", data=withoutOffpeak(options))

        return self.async_show_form(
            step_id=stepFor(self._service),
            data_schema=detailSchema(self._service, values, withCode=False),
            errors=errors,
            description_placeholders={"pdl": str(self._stored.get(CONF_CODE, ""))},
        )

    async def async_step_offpeak(self, user_input=None):
        """Dernier écran : prix et plages des heures creuses."""
        errors: dict[str, str] = {}
        if user_input is None:
            values = formValues(self._service, self._stored)
        else:
            values = dict(user_input)
            extra, errors = normalizeOffpeak(user_input)
            if not errors:
                return self.async_create_entry(
                    title="", data={**self._pending, **extra}
                )
        return self.async_show_form(
            step_id="offpeak", data_schema=offpeakSchema(values), errors=errors
        )
