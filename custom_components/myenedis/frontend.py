"""Mise à disposition de la carte Lovelace fournie avec l'intégration."""
from __future__ import annotations

import logging
import os

from homeassistant.core import HomeAssistant

from .const import DOMAIN, __VERSION__, __nameMyEnedis__

_LOGGER = logging.getLogger(__nameMyEnedis__)

CARD_FILE = "myenedis-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE}"
_DATA_KEY = f"{DOMAIN}_card_registered"


def cardPath() -> str:
    return os.path.join(os.path.dirname(os.path.realpath(__file__)), "www", CARD_FILE)


async def async_register_card(hass: HomeAssistant) -> bool:
    """Sert le fichier de la carte et le fait charger par l'interface.

    Une seule fois par démarrage, quel que soit le nombre de compteurs. Une
    erreur ici ne doit jamais empêcher les capteurs de fonctionner.
    """
    if hass.data.get(_DATA_KEY):
        return True
    hass.data[_DATA_KEY] = True
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        if getattr(hass, "http", None) is None:
            return False
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, cardPath(), False)]
        )
        # Le numéro de version force le navigateur à recharger la carte
        add_extra_js_url(hass, f"{CARD_URL}?v={__VERSION__}")
        return True
    except Exception as error:  # noqa: BLE001
        _LOGGER.warning("Carte MyEnedis non enregistrée : %s", error)
        return False
