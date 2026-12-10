from pathlib import Path

import pytest
from platform_postgres import disposable_url

from voz import connector_inventory
from voz.actions import Action


def test_connector_inventory_matches_registered_surfaces():
    docs = Path(__file__).resolve().parents[2] / "docs/VOZ-CONNECTOR-INVENTORY.md"
    assert docs.read_text() == connector_inventory.markdown()
    assert len(set(connector_inventory.rows())) == len(connector_inventory.rows())
    assert set(connector_inventory.LEGACY_VOICE) == set(Action.model_fields["provider"].annotation.__args__)
    assert {op for ops in connector_inventory.LEGACY_VOICE.values() for op in ops} == set(
        Action.model_fields["action"].annotation.__args__
    )


@pytest.mark.parametrize("dsn", [
    "sqlite:///voz_platform_test",
    "postgresql+psycopg://remote.invalid:55439/voz_platform_test",
    "postgresql+psycopg://127.0.0.1:55439/voz",
    "postgresql+psycopg://127.0.0.1/voz_platform_test",
    "postgresql+psycopg://127.0.0.1:55439/voz_platform_test?host=remote.invalid",
])
def test_acceptance_rejects_unsafe_dsn(dsn):
    with pytest.raises(ValueError, match="voz_platform_test"):
        disposable_url(dsn)
