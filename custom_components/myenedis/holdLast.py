"""Conservation de la dernière valeur connue.

Enedis publie les données d'une journée le lendemain matin. Entre minuit et
cette publication, ou après un appel en échec, l'intégration n'a rien pour
« la veille » et les capteurs retombaient à 0 : carte vide, historique en
« donnée indisponible », et consommation négative dans le tableau Énergie
quand le cumul annuel passait de sa valeur à 0.

Tant que la veille n'est pas disponible, un capteur garde l'état et les
attributs de sa dernière mise à jour réussie, dates comprises (l'attribut
``yesterdayDate`` indique donc la journée réellement affichée).
"""
from __future__ import annotations

from typing import Any

INVALID_STATES = (None, "", "unavailable", "unknown")
# Attributs toujours pris dans la mise à jour en cours, même en conservation
LIVE_KEYS = ("errorLastCall", "lastSensorCall", "version", "versionGit")
# Attributs ajoutés par Home Assistant, à ne pas recopier d'un état restauré
HA_KEYS = ("friendly_name", "icon")
HELD_KEY = "donnees_conservees"


def isFresh(client: Any) -> bool:
    """La dernière mise à jour a-t-elle fourni la journée de la veille ?"""
    try:
        yesterday = client.getYesterday()
        if yesterday.getValue() > 0:
            return True
        # Journée réellement à zéro : l'appel a réussi et aucune erreur
        return yesterday.getCallOk() is True and not client.getErrorLastCall()
    except Exception:  # noqa: BLE001 - ne jamais bloquer un capteur
        return True


class Holder:
    """Dernier état valide d'un capteur."""

    def __init__(self) -> None:
        self.state: Any = None
        self.attrs: dict[str, Any] | None = None

    def restore(self, last_state: Any) -> None:
        """Reprend l'état enregistré par Home Assistant avant un redémarrage."""
        if last_state is None or last_state.state in INVALID_STATES:
            return
        self.state = last_state.state
        self.attrs = {
            key: value
            for key, value in dict(last_state.attributes).items()
            if key not in HA_KEYS and key != HELD_KEY
        }

    def apply(
        self, client: Any, state: Any, attrs: dict[str, Any]
    ) -> tuple[Any, dict[str, Any]]:
        """Renvoie l'état à publier : le nouveau s'il est valide, sinon l'ancien."""
        if isFresh(client) and state not in INVALID_STATES:
            self.state, self.attrs = state, dict(attrs)
            return state, attrs
        if self.state is None or self.attrs is None:
            return state, attrs
        held = dict(self.attrs)
        for key in LIVE_KEYS:
            if key in attrs:
                held[key] = attrs[key]
        held[HELD_KEY] = True
        return self.state, held
