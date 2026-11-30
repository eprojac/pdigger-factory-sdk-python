"""A measured camera crop and a stable row can corroborate the end stone beyond a projected board."""

from __future__ import annotations

import pytest

from pdigger_factory_sdk import Tray
from pdigger_factory_sdk.models import Rect, StoneView, WorldDraw, WorldLayer
from pdigger_factory_sdk.trays import TrayCounts, TrayLedger, TrayPoint, _row_neighbours

from . import synth


def _stone(wid: int, x: float, y: float = 0) -> StoneView:
    stone = StoneView.from_json(synth.stone(wid, x, y))
    stone.mode, stone.solid.dims = "seen", [0.30, 1.20, 0.09]
    px = (x + 1) * 100
    stone.outline = [[px - 12, 10], [px + 12, 10], [px + 12, 90], [px - 12, 90]]
    return stone


@pytest.mark.parametrize(
    "case",
    [
        "normal",
        "axis_swap",
        "few",
        "different_family",
        "wrong_size",
        "turned",
        "too_near",
        "too_far",
        "grid",
        "middle",
        "gap",
    ],
)
def test_only_one_course_of_matching_stones_supports_an_end(case: str) -> None:
    candidate = _stone(9, -0.70)
    anchors = [_stone(1, -0.35), _stone(2, 0), _stone(3, 0.35)]
    if case == "axis_swap":
        candidate.solid.dims[:2] = [1.20, 0.30]
        candidate.solid.q = [0, 0, 1, 1]
    elif case == "few":
        anchors.pop()
    elif case == "different_family":
        anchors[0].family = "other"
    elif case == "wrong_size":
        anchors[0].solid.dims[0] = 0.10
    elif case == "turned":
        candidate.solid.q = [0, 0, 1, 1]
    elif case == "too_near":
        candidate.solid.pos[0] = -0.45
    elif case == "too_far":
        candidate.solid.pos[0] = -1.05
    elif case == "grid":
        anchors.append(_stone(4, 0, 0.4))
    elif case == "middle":
        anchors.append(_stone(4, -1.05))
    elif case == "gap":
        anchors[1].solid.pos[0] = 0.14
    expected = (1, 2, 3) if case in ("normal", "axis_swap") else ()
    assert _row_neighbours(candidate, anchors) == expected


@pytest.mark.parametrize(
    "case",
    [
        "initial",
        "unbounded",
        "off_crop",
        "short_outline",
        "covered",
        "uncertain",
        "remembered",
        "gap",
        "shift",
        "rename",
        "late",
    ],
)
def test_external_stone_needs_a_sustained_sight_in_the_crop(case: str) -> None:
    closed: list[Tray] = []
    bounds = None if case == "unbounded" else (0.0, 0.0, 200.0, 100.0)
    ledger = TrayLedger(TrayCounts(), 1, "sample", closed.append, bounds)
    for g in range(16):
        w = WorldLayer.from_json(synth.world(g, 0.2 * g))
        w.draw = WorldDraw(board=Rect(cx=0, cy=0, theta=0, hw=0.39, hh=0.5))
        y = 0.2 if case == "shift" and g % 2 else 0
        w.stones = [_stone(1, -0.35, y), _stone(2, 0, y), _stone(3, 0.35, y)]
        fixture = _stone(99, -0.82, 0.24)
        fixture.solid.dims[:2] = [0.16, 0.20]
        w.stones.append(fixture)
        if case == "rename":
            w.stones[0].id += 10 * (g % 2)
        candidate = _stone(9, -0.70, y)
        if case == "off_crop":
            candidate.outline[0][0] = -1
        elif case == "short_outline":
            candidate.outline = candidate.outline[:2]
        elif case == "covered":
            candidate.under_sheet = True
        elif case == "uncertain":
            candidate.uncertain = True
        elif case == "remembered":
            candidate.mode, candidate.detected = "kept", False
        if case == "gap" and g % 2:
            ledger.skipped()
        if case != "late" or g >= 8:
            w.stones.append(candidate)
        w.stats.stones = w.stats.confirmed = len(w.stones)
        ledger.feed(w, TrayPoint(g, 0.2 * g, None))
    ledger.close()
    (tray,) = closed
    assert tray.check() == []
    assert all(s.first_footprint and s.first_footprint.world_id != 99 for s in tray.stones)
    recovered = [s for s in tray.stones if s.first_footprint and s.first_footprint.world_id == 9]
    if case in ("initial", "late"):
        (stone,) = recovered
        assert stone.added == (case == "late")
        footprint = stone.first_footprint
        assert footprint is not None
        assert footprint.observed
        assert footprint.outline
        if case == "late":
            assert footprint.g >= 8
        else:
            assert footprint.g == 4
    else:
        assert recovered == []


def test_a_camera_crop_without_an_inferred_board_keeps_the_observed_inventory() -> None:
    closed: list[Tray] = []
    ledger = TrayLedger(TrayCounts(), 1, "sample", closed.append, (0, 0, 200, 100))
    for g in range(12):
        w = WorldLayer.from_json(synth.world(g, 0.2 * g, stones=[synth.stone(7)]))
        w.stones[0].mode = "seen"
        w.draw = WorldDraw() if g % 2 else None
        ledger.feed(w, TrayPoint(g, 0.2 * g, None))
    ledger.close()
    (tray,) = closed
    assert [s.world_id for s in tray.stones] == [7]
    assert tray.check() == []
