from pathlib import Path

import pytest
from platform_postgres import disposable_url
from voz import connector_coverage, connector_inventory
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



def test_normalized_coverage_excludes_lifecycle_and_catalog_claims():
    path = Path(__file__).resolve().parents[2] / "docs/VOZ-CONNECTOR-COVERAGE.md"
    assert path.read_text() == connector_coverage.markdown()
    rows = connector_coverage.report()
    keyed = {row[:3]: row[3:] for row in rows}
    assert len(keyed) == len(rows)
    assert ("notion", "configuration", "create-child") not in keyed
    state, evidence, _ = keyed["notion", "voice", "create-child"]
    assert state == "fixture" and {"postgres", "synthetic-voice"} <= set(evidence)
    state, evidence, sources = keyed["google-drive", "composer", "rename-file"]
    assert state == "fixture" and "contract" in evidence and len(sources) == 4
    assert not any({"staging", "real"} & row[4].keys() for row in rows)
    assert not any("/" in row[2] for row in rows if row[1] == "composer")
