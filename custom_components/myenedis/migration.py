"""Reprise d'une installation faite avec l'ancien domaine ``myEnedis``.

Jusqu'à la version 2.x, le domaine de l'intégration comportait une majuscule.
Home Assistant ne sait pas renommer un domaine : l'ancienne entrée de
configuration et ses entités restent enregistrées sous l'ancien nom. Ce module
rattache ces entités à la nouvelle entrée, sans changer leurs identifiants,
pour que l'historique, les statistiques et les tableaux de bord soient
conservés, puis supprime l'ancienne entrée.
"""
from __future__ import annotations

import logging
import os
import shutil
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONF_CODE, DOMAIN, OLD_DOMAIN, __nameMyEnedis__

_LOGGER = logging.getLogger(__nameMyEnedis__)

OLD_FOLDER = "apiEnedis"
CACHE_FOLDER = "myEnedis"


def entryCode(entry: ConfigEntry) -> str:
    """Numéro de PDL d'une entrée, ancienne ou nouvelle."""
    stored: dict[str, Any] = {**entry.data, **entry.options}
    return str(stored.get(CONF_CODE) or entry.unique_id or "")


def oldEntries(hass: HomeAssistant) -> list[ConfigEntry]:
    """Entrées encore enregistrées sous l'ancien domaine."""
    return [e for e in hass.config_entries.async_entries() if e.domain == OLD_DOMAIN]


def pendingOldEntries(hass: HomeAssistant) -> list[ConfigEntry]:
    """Anciennes entrées dont le PDL n'est pas encore configuré ici."""
    done = {entryCode(e) for e in hass.config_entries.async_entries(DOMAIN)}
    return [e for e in oldEntries(hass) if entryCode(e) and entryCode(e) not in done]


def copyOldCache(code: str) -> bool:
    """Copie le cache de l'ancien dossier, s'il existe (appel bloquant)."""
    here = os.path.dirname(os.path.realpath(__file__))
    source = os.path.join(os.path.dirname(here), OLD_FOLDER, CACHE_FOLDER, code)
    target = os.path.join(here, CACHE_FOLDER, code)
    if not os.path.isdir(source) or os.path.isdir(target):
        return False
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copytree(source, target)
    return True


async def async_adopt_old_entry(hass: HomeAssistant, entry: ConfigEntry) -> int:
    """Rattache à ``entry`` les entités de l'ancienne entrée du même PDL.

    Renvoie le nombre d'entités reprises. À appeler avant la création des
    capteurs de ``entry``.
    """
    code = entryCode(entry)
    registry = er.async_get(hass)
    adopted = 0
    for old in oldEntries(hass):
        if entryCode(old) != code:
            continue
        # L'ancien dossier est encore installé et son entrée tourne : on
        # l'arrête d'abord, une entité chargée ne peut pas changer de domaine.
        if old.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(old.entry_id)
        for entity in er.async_entries_for_config_entry(registry, old.entry_id):
            state = hass.states.get(entity.entity_id)
            if state is not None and state.state != STATE_UNKNOWN:
                # État « indisponible » laissé par l'ancienne entrée
                hass.states.async_remove(entity.entity_id)
            try:
                registry.async_update_entity_platform(
                    entity.entity_id, DOMAIN, new_config_entry_id=entry.entry_id
                )
                adopted += 1
            except (ValueError, KeyError) as error:
                _LOGGER.warning(
                    "Reprise impossible pour %s : %s", entity.entity_id, error
                )
        try:
            if await hass.async_add_executor_job(copyOldCache, code):
                _LOGGER.info("Cache de l'ancienne version repris pour %s", code)
        except OSError as error:
            _LOGGER.warning("Cache de l'ancienne version non repris : %s", error)
        await hass.config_entries.async_remove(old.entry_id)
        _LOGGER.warning(
            "Ancienne configuration myEnedis reprise pour le PDL %s (%s entités)."
            " Le dossier custom_components/%s peut être supprimé.",
            code,
            adopted,
            OLD_FOLDER,
        )
    return adopted
