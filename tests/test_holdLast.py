"""Conservation de la dernière valeur connue."""
from types import SimpleNamespace

from custom_components.myenedis.holdLast import HELD_KEY, Holder, isFresh


def client(value, callOk=None, error=""):
    yesterday = SimpleNamespace(getValue=lambda: value, getCallOk=lambda: callOk)
    return SimpleNamespace(getYesterday=lambda: yesterday, getErrorLastCall=lambda: error)


def test_fresh_rules():
    assert isFresh(client(8115))
    assert isFresh(client(0, callOk=True))  # journée réellement à zéro
    assert not isFresh(client(0))  # veille pas encore chargée
    assert not isFresh(client(0, callOk=True, error="ENEDIS_ERROR"))
    assert isFresh(SimpleNamespace())  # client inattendu : ne bloque rien


def test_holder_keeps_last_valid_state():
    holder = Holder()
    # première mise à jour sans donnée : rien à conserver, on laisse passer
    assert holder.apply(client(0), "0.000", {"yesterday": 0}) == ("0.000", {"yesterday": 0})
    state, attrs = holder.apply(client(8115), "8.115", {"yesterday": 8115, "errorLastCall": ""})
    assert state == "8.115" and HELD_KEY not in attrs
    # nuit suivante : veille non publiée
    state, attrs = holder.apply(client(0), "0.000", {"yesterday": 0, "errorLastCall": "pas publié"})
    assert state == "8.115" and attrs["yesterday"] == 8115
    assert attrs[HELD_KEY] is True and attrs["errorLastCall"] == "pas publié"
    # état invalide alors que la veille est disponible
    state, _ = holder.apply(client(8115), "unavailable", {})
    assert state == "8.115"
    # nouvelle donnée
    state, attrs = holder.apply(client(9500), "9.500", {"yesterday": 9500})
    assert state == "9.500" and HELD_KEY not in attrs


def test_holder_restore_after_restart():
    holder = Holder()
    holder.restore(SimpleNamespace(state="unavailable", attributes={}))
    assert holder.state is None
    holder.restore(
        SimpleNamespace(
            state="8.115",
            attributes={"yesterday": 8115, "friendly_name": "x", HELD_KEY: True},
        )
    )
    state, attrs = holder.apply(client(0), "0.000", {})
    assert state == "8.115" and attrs == {"yesterday": 8115, HELD_KEY: True}
