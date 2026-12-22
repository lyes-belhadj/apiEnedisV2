"""Capteurs destinés au tableau Énergie : compteur, coût cumulé, prix du kWh."""
from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import callback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import counters
from .const import __nameMyEnedis__

_LOGGER = logging.getLogger(__nameMyEnedis__)

ATTR_LAST_DAY = "derniere_journee_comptee"
ATTR_LAST_VALUE = "derniere_valeur_ajoutee"


class _DailyCounter(CoordinatorEntity, RestoreEntity, SensorEntity):
    """Compteur qui ajoute chaque journée publiée une seule fois."""

    _attr_should_poll = False
    _label = ""
    _decimals = 3

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._client = coordinator.clientEnedis
        self._pdl = self._client.contract.get_PDL_ID()
        self._total = 0.0
        self._lastDay: str | None = None
        self._lastValue: float | None = None

    @property
    def unique_id(self):
        return f"myEnedis.{self._label}.{self._pdl}"

    @property
    def name(self):
        return f"myEnedis.{self._label}.{self._pdl}"

    @property
    def native_value(self):
        return round(self._total, self._decimals)

    @property
    def extra_state_attributes(self):
        return {ATTR_LAST_DAY: self._lastDay, ATTR_LAST_VALUE: self._lastValue}

    def _amount(self, day: str, wh: int) -> float:
        raise NotImplementedError

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            try:
                self._total = float(last.state)
                self._lastDay = last.attributes.get(ATTR_LAST_DAY)
                self._lastValue = last.attributes.get(ATTR_LAST_VALUE)
            except (TypeError, ValueError):
                pass
        self._count()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._count()
        self.async_write_ha_state()

    def _count(self) -> None:
        """Ajoute les journées publiées depuis la dernière journée comptée."""
        days = counters.collectDays(self._client)
        if self._lastDay is None:
            # Compteur neuf : on part de la dernière journée connue, sans
            # rattraper l'historique.
            self._lastDay = counters.firstDay(days)
            return
        for day, wh in counters.pendingDays(days, self._lastDay):
            if wh > 0:
                self._lastValue = round(self._amount(day, wh), self._decimals)
                self._total += self._amount(day, wh)
            self._lastDay = day


class myEnedisEnergyCounter(_DailyCounter):
    """Énergie consommée, en kWh, pour le tableau Énergie."""

    _label = "compteur"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 3
    _attr_icon = "mdi:counter"

    def _amount(self, day: str, wh: int) -> float:
        return wh * 0.001


class myEnedisCostCounter(_DailyCounter):
    """Coût cumulé, en euros, pour le tableau Énergie."""

    _label = "compteur.cout"
    _decimals = 4
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "EUR"
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:currency-eur"

    def _amount(self, day: str, wh: int) -> float:
        return wh * 0.001 * counters.dayPrice(self._client, day)


class myEnedisPriceSensor(CoordinatorEntity, SensorEntity):
    """Prix du kWh déclaré dans la configuration de l'intégration."""

    # Interrogé régulièrement : le prix change aux bornes des heures creuses
    _attr_should_poll = True
    _attr_native_unit_of_measurement = "EUR/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:cash"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._client = coordinator.clientEnedis
        self._pdl = self._client.contract.get_PDL_ID()

    @property
    def unique_id(self):
        return f"myEnedis.prix.{self._pdl}"

    @property
    def name(self):
        return f"myEnedis.prix.{self._pdl}"

    @property
    def native_value(self):
        return round(counters.currentPrice(self._client), 5)

    @property
    def extra_state_attributes(self):
        return {
            "prix_heures_pleines": getattr(self._client, "_heuresPleinesCost", None),
            "prix_heures_creuses": getattr(self._client, "_heuresCreusesCost", None),
        }
