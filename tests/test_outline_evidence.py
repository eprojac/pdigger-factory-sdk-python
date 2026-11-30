from __future__ import annotations

import pytest

from pdigger_factory_sdk import Frame, InterpreterCore

from .support import recording_lines


@pytest.mark.parametrize("evidence", [None, "foreground", "partial_foreground", "unavailable"])
def test_first_footprint_keeps_the_source_outline_evidence(evidence: str | None) -> None:
    core = InterpreterCore(trays_kept=None)
    for raw in recording_lines("trays-synthetic"):
        if "g" not in raw or "cursor" not in raw:
            continue
        for source in (raw.get("world") or {}).get("stones", []):
            if evidence is not None:
                source["outline_evidence"] = evidence
            if evidence == "unavailable":
                source["outline"] = []
        frame = Frame.from_json(raw)
        if frame.world is not None:
            assert all(stone.outline_evidence == evidence for stone in frame.world.stones)
        core.feed(frame)
    core.end()
    footprints = [footprint for tray in core.trays() for footprint in tray.footprints().values()]
    assert footprints
    for footprint in footprints:
        assert footprint.get("outline_evidence") == evidence
        assert ("outline_evidence" in footprint) == (evidence is not None)
        if evidence == "unavailable":
            assert footprint["outline"] == []
