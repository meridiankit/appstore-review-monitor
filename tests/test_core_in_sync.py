from pathlib import Path

import pytest

ACTOR = Path(__file__).resolve().parents[1]
SOURCE = ACTOR.parent / "actor-core" / "meridiankit_core"
COPY = ACTOR / "meridiankit_core"


@pytest.mark.skipif(not SOURCE.exists(), reason="actor-core is not next to this actor")
def test_vendored_core_matches_actor_core():
    source = {p.name: p.read_text() for p in SOURCE.glob("*.py")}
    copy = {p.name: p.read_text() for p in COPY.glob("*.py")}
    assert copy == source, "Run scripts/sync-core.sh appstore-review-monitor"
