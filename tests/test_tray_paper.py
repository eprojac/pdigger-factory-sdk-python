"""Paper on the tray (SDK-DESIGN.md 4.6.14).

On a camera whose world reports paper (a stone `under_sheet` or a `sheet` event), the arrival takes the stones the
camera saw while the board moved in although paper covers them when it stops, and the stones just past the board as the
world draws it, and leaves out what the camera does not see off the camera's tray bounds. What the world retires of a
settling board that the camera has not seen there does not hold the arrival back. Only a hand takes a stone off: a
track that ends with no hand taking it, or with a hand the world does not trust on the board while paper is handled,
leaves the stone on, not sure, and the unidentified stone seen at its place is that stone. What the world only
remembers, a stone seen again at a tray stone's place and one outside the bounds are no stone more.
"""

from __future__ import annotations

import copy
import dataclasses
from typing import Any, cast

import pytest

from pdigger_factory_sdk import Tray
from pdigger_factory_sdk.models import StoneView, WorldLayer
from pdigger_factory_sdk.trays import (
    BOUNDS_SLACK,
    EDGE_D,
    PAPER_GAP,
    TWIN_D,
    TrayCounts,
    TrayLedger,
    TrayPoint,
    TrayStone,
    _Look,
    _Tray,
    _Unid,
)

from . import synth

Bounds = tuple[float, float, float, float]
BOUNDS: Bounds = (0.0, 0.0, 100.0, 100.0)
"""The camera's tray bounds in these scenes (outline pixels)."""
OFF = [[200.0, 200.0], [208.0, 200.0], [208.0, 208.0], [200.0, 208.0]]
"""An outline well outside BOUNDS."""
TRUSTED = {"state": "touch", "stone": None}
UNTRUSTED = {"state": "touch", "stone": None, "untrusted": True}
AWAY = {"state": "free", "stone": None, "away": True}


def _crossing(by: float) -> list[list[float]]:
    """An outline that crosses the bounds' right edge by `by` pixels."""
    x1 = BOUNDS[2] + by
    return [[x1 - 9.0, 40.0], [x1, 40.0], [x1, 48.0], [x1 - 9.0, 48.0]]


def _stone(sid: int, x: float, y: float = 0.0, **kw: Any) -> dict[str, Any]:
    """A stone at (x, y) m whose 8 px outline sits at its own place (50 px + 40 px per metre): only stones at the same
    place overlap."""
    s = synth.stone(sid, x, y)
    px, py = 50.0 + 40.0 * x, 50.0 + 40.0 * y
    s["outline"] = [[px - 4.0, py - 4.0], [px + 4.0, py - 4.0], [px + 4.0, py + 4.0], [px - 4.0, py + 4.0]]
    s.update(kw)
    return s


def _sheet(why: str, *ids: int) -> dict[str, Any]:
    return synth.ev("sheet", why=why, ids=list(ids))


class _Scene:
    """Frames 0.2 s apart; `on` holds the world's stones by id (each frame shows a copy)."""

    def __init__(self, *stones: dict[str, Any]) -> None:
        self.g = 0
        self.on: dict[int, dict[str, Any]] = {s["id"]: s for s in stones}
        self.frames: list[dict[str, Any]] = []

    def step(
        self,
        n: int = 1,
        events: list[dict[str, Any]] | None = None,
        *,
        motion: str = "static",
        confirmed: int | None = None,
        left: dict[str, Any] | None = None,
        right: dict[str, Any] | None = None,
    ) -> None:
        """`n` frames; `events` on the first; the hands given on all of them."""
        for k in range(n):
            w = synth.world(
                self.g,
                round(self.g * 0.2, 6),
                stones=copy.deepcopy(list(self.on.values())),
                events=(events or []) if k == 0 else [],
                confirmed=confirmed,
            )
            w["motion"] = motion
            for side, hand in (("left", left), ("right", right)):
                if hand is not None:
                    w["hands"][side] = dict(hand)
            self.frames.append(w)
            self.g += 1

    def cover(self, *ids: int) -> None:
        for sid in ids:
            self.on[sid].update(under_sheet=True, mode="kept", detected=False)


def _run(
    frames: list[dict[str, Any]], bounds: Bounds | None = None, *, paper: bool = False
) -> tuple[list[Tray], TrayLedger]:
    closed: list[Tray] = []
    ledger = TrayLedger(TrayCounts(), 1, "dry1", closed.append, bounds, paper=paper)
    for w in frames:
        ledger.feed(WorldLayer.from_json(w), TrayPoint(w["g"], w["t"], None))
    return closed, ledger


def _trays(frames: list[dict[str, Any]], bounds: Bounds | None = None, *, paper: bool = False) -> list[Tray]:
    closed, ledger = _run(frames, bounds, paper=paper)
    ledger.close()
    return closed


def _stone_of(tray: Tray, wid: int) -> TrayStone:
    """The tray stone born from world stone `wid`."""
    (s,) = (s for s in tray.stones if s.id.endswith(f"-{tray.n}-{wid}"))
    return s


def _arrived(tray: Tray) -> int | None:
    (f,) = (f for f in tray.facts if f.kind == "arrived")
    return f.stones


def _facts(tray: Tray, kind: str) -> list[tuple[str | None, str | None]]:
    return [(f.stone, f.code) for f in tray.facts if f.kind == kind]


def _board(paper: bool = True) -> _Scene:
    """Stones 1 to 3 arrive at g4; with `paper` a sheet goes over stone 3 at g10 and stays. The scene stands at g20."""
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(3, 0.6))
    sc.step(10)
    if paper:
        sc.cover(3)
        sc.step(1, [_sheet("laid", 3)])
    sc.step(9 if paper else 10)
    return sc


def _lose(
    sc: _Scene,
    wid: int,
    events: list[dict[str, Any]],
    left: dict[str, Any] | None = None,
    right: dict[str, Any] | None = None,
) -> None:
    """Stone `wid` leaves the world on the next frame with `events` (an `absent` delete unless one ends its track),
    then twenty quiet frames."""
    del sc.on[wid]
    if not any(e["type"] in ("drop", "delete", "gone") for e in events):
        events = [*events, synth.ev("delete", wid, why="absent")]
    sc.step(1, events, left=left, right=right)
    sc.step(20)


@pytest.mark.parametrize("paper", [True, False])
def test_a_stone_lost_with_no_hand_taking_it_stays_on_a_tray_with_paper(paper: bool) -> None:
    sc = _board(paper)
    _lose(sc, 2, [])
    (tray,) = _trays(sc.frames)
    lost = _stone_of(tray, 2)
    assert tray.check() == []
    assert tray.paper is paper
    if paper:
        assert tray.to_dict()["paper"] is True
        assert not _facts(tray, "removed")
        assert (lost.status, lost.sure, lost.world_id) == ("on", False, None)
        assert [(f.stone, f.code, f.why) for f in tray.facts if f.kind == "unsure"] == [
            (lost.id, "unseen", "its track ended with no hand taking it")
        ]
    else:
        assert "paper" not in tray.to_dict()
        assert _facts(tray, "removed") == [(lost.id, "not_found")]


def test_a_station_that_lays_paper_has_the_paper_rules_before_the_world_shows_paper() -> None:
    sc = _board(False)
    _lose(sc, 2, [])
    (tray,) = _trays(sc.frames, paper=True)
    assert tray.paper
    assert not _facts(tray, "removed")
    assert _stone_of(tray, 2).status == "on"


@pytest.mark.parametrize(
    ("event", "left", "right", "took"),
    [
        (synth.ev("push", 2, "left"), TRUSTED, None, True),
        (synth.ev("push", 2, "right"), None, TRUSTED, True),
        (synth.ev("push", 2, "left"), UNTRUSTED, None, False),
        (synth.ev("push", 2, "right"), TRUSTED, UNTRUSTED, False),
        (synth.ev("push", 2, "left"), AWAY, None, False),
        (synth.ev("push", 2, "both"), TRUSTED, TRUSTED, True),
        (synth.ev("push", 2, "both"), TRUSTED, UNTRUSTED, False),
        (synth.ev("lift", 2), TRUSTED, TRUSTED, False),  # no side: no hand of the world's took it
        (synth.ev("drop", 2, "right", why="t-release"), None, UNTRUSTED, False),  # no carry before it
        (synth.ev("delete", 2, why="hand"), TRUSTED, TRUSTED, False),  # paper laid on a stone empties its slot
        (synth.ev("delete", 2, why="carried-away"), TRUSTED, TRUSTED, False),  # a delete names no hand
    ],
)
def test_in_paper_time_only_a_hand_the_world_trusts_on_the_board_touches_a_stone(
    event: dict[str, Any], left: dict[str, Any] | None, right: dict[str, Any] | None, took: bool
) -> None:
    sc = _board()
    _lose(sc, 2, [event], left=left, right=right)
    (tray,) = _trays(sc.frames)
    lost = _stone_of(tray, 2)
    assert lost.status == ("removed" if took else "on")
    assert [s for s, _ in _facts(tray, "removed")] == ([lost.id] if took else [])
    assert tray.check() == []


def test_after_paper_time_a_slot_a_hand_emptied_is_a_removal_again() -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(3, 0.6))
    sc.step(10)
    sc.cover(3)
    sc.step(2, [_sheet("laid", 3)])  # g10 and g11 show paper
    sc.on[3].update(under_sheet=False, mode="seen", detected=True)
    sc.step(1, [_sheet("lifted", 3)])  # g12 (t 2.4): paper time lasts until t 7.4
    sc.step(28)
    _lose(sc, 2, [synth.ev("delete", 2, why="hand")], left=TRUSTED)  # g41, t 8.2
    (tray,) = _trays(sc.frames)
    assert tray.paper
    assert _stone_of(tray, 2).status == "removed"  # in paper time it would stay on
    assert _facts(tray, "removed") == [(_stone_of(tray, 2).id, "not_found")]


def test_paper_time_begins_at_the_frame_that_shows_paper() -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(3, 0.6))
    sc.step(10)
    sc.cover(3)
    sc.step(2, [_sheet("laid", 3)])
    sc.on[3].update(under_sheet=False, mode="seen", detected=True)
    sc.step(1, [_sheet("lifted", 3)])  # g12 (t 2.4): paper time lasts until t 7.4
    sc.step(28)
    del sc.on[2]
    sc.step(1, [synth.ev("delete", 2, why="hand")], left=TRUSTED)  # g41 (t 8.2)
    sc.cover(3)
    sc.step(1, [_sheet("laid", 3)])  # g42 (t 8.4): paper again, after the hand emptied stone 2's slot
    sc.step(20)
    (tray,) = _trays(sc.frames)
    assert _stone_of(tray, 2).status == "removed"
    assert [s for s, _ in _facts(tray, "removed")] == [_stone_of(tray, 2).id]


def test_a_covered_stone_keeps_paper_time_after_the_sheet_event() -> None:
    sc = _board()  # the sheet event at g10 (t 2.0); stone 3 stays covered
    sc.step(20)
    _lose(sc, 2, [synth.ev("push", 2, "left")], left=UNTRUSTED)  # g40 (t 8.0): stone 3 is still covered
    (tray,) = _trays(sc.frames)
    assert _stone_of(tray, 2).status == "on"
    assert not _facts(tray, "removed")


@pytest.mark.parametrize(("drop", "removed"), [(UNTRUSTED, False), (AWAY, True), (TRUSTED, True)])
def test_a_carry_that_a_hand_the_world_does_not_trust_drops_touched_nothing(
    drop: dict[str, Any], removed: bool
) -> None:
    # a trusted hand that drops the stone off the board (`away`) carried it off
    sc = _board()
    sc.on[2]["mode"] = "carry"
    sc.step(2, [synth.ev("lift", 2, "right")], right={"state": "carry", "stone": 2})
    _lose(sc, 2, [synth.ev("drop", 2, "right", why="t-release")], right=drop)
    (tray,) = _trays(sc.frames)
    assert _stone_of(tray, 2).status == ("removed" if removed else "on")
    assert tray.check() == []


def test_a_carry_that_did_not_count_takes_back_no_earlier_touch() -> None:
    sc = _board()
    sc.step(1, [synth.ev("push", 2, "left")], left=TRUSTED)  # counts
    sc.on[2]["mode"] = "carry"
    sc.step(2, [synth.ev("lift", 2, "right")], right={"state": "carry", "stone": 2, "untrusted": True})
    _lose(sc, 2, [synth.ev("drop", 2, "right", why="t-release")], right=UNTRUSTED)
    (tray,) = _trays(sc.frames)
    assert _stone_of(tray, 2).status == "removed"


def test_a_drop_that_does_not_count_leaves_a_touch_after_the_lift() -> None:
    sc = _board()
    sc.on[2]["mode"] = "carry"
    carrying = {"state": "carry", "stone": 2}
    sc.step(2, [synth.ev("lift", 2, "right")], right=carrying)  # a counted lift
    sc.step(1, [synth.ev("carry", 2, "left")], left=TRUSTED, right=carrying)  # a counted touch after it
    _lose(sc, 2, [synth.ev("drop", 2, "right", why="t-release")], right=UNTRUSTED)
    (tray,) = _trays(sc.frames)
    assert _stone_of(tray, 2).status == "removed"


def test_paper_time_merges_the_frames_showing_paper_within_the_gap() -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0))
    for g in (10, 30, 70):  # t 2.0, 6.0 (4 s later: the same span) and 14.0 (8 s later: a new one)
        sc.step(g - sc.g)
        sc.step(1, [_sheet("laid")])
    _, ledger = _run(sc.frames)
    tr = ledger._tray
    assert tr is not None
    assert tr.paper
    assert tr.paper_spans == [[2.0, 6.0], [14.0, 14.0]]
    paper_time, span = TrayLedger._paper_time, _Tray(n=1, paper_spans=[[2.0, 6.0]])
    assert PAPER_GAP == 5.0
    assert paper_time(span, 11.0)
    assert not paper_time(span, 11.1)
    assert paper_time(_Tray(n=1, paper_spans=[[2.0, 6.0], [14.0, 14.0]]), 19.0)
    assert not paper_time(_Tray(n=1), 0.0)


@pytest.mark.parametrize(
    ("moving", "taken"),
    [
        ({}, True),
        ({"under_sheet": True, "mode": "kept", "detected": False}, False),
        ({"under_sheet": True}, False),  # boxed through the paper: not seen
        ({"mode": "carry"}, False),  # in a hand
    ],
)
def test_a_stone_the_camera_saw_while_the_board_moved_in_is_on_the_tray_under_paper(
    moving: dict[str, Any], taken: bool
) -> None:
    sc = _Scene(*(_stone(n, -0.6 + 0.4 * n) for n in (1, 2, 3, 4)))
    for n in (3, 4):
        sc.on[n].update(moving)
    sc.step(5, motion="moving")
    sc.cover(3, 4)
    sc.step(1, [_sheet("laid", 3, 4)], motion="moving")
    sc.step(14)
    (tray,) = _trays(sc.frames)
    assert _arrived(tray) == (4 if taken else 2)
    assert sum(s.under_sheet for s in tray.stones) == (2 if taken else 0)
    assert tray.check() == []


def test_a_board_that_moves_on_before_it_arrives_keeps_gathering_its_entry() -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, -0.2))
    sc.step(12, confirmed=0)  # a stop without a confirmed inventory: the tray begins and does not arrive
    sc.on[3] = _stone(3, 0.2)
    sc.step(3, motion="moving")  # the same board moves on and stone 3 comes into sight
    sc.cover(3)
    sc.step(1, [_sheet("laid", 3)], motion="moving")
    sc.step(14)
    (tray,) = _trays(sc.frames)
    assert _arrived(tray) == 3
    assert _stone_of(tray, 3).under_sheet


def test_a_board_that_moves_on_before_it_arrives_keeps_what_the_camera_saw_at_its_stop() -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, -0.2), _stone(3, 0.2))
    sc.step(12, confirmed=0)  # the tray begins, the camera sees stone 3, the board does not arrive
    sc.cover(3)
    sc.step(1, [_sheet("laid", 3)], confirmed=0)  # paper over stone 3 before the board moves on
    sc.step(3, motion="moving")  # covered: not seen while it moves
    sc.step(14)
    (tray,) = _trays(sc.frames)
    assert _arrived(tray) == 3
    assert _stone_of(tray, 3).under_sheet


def test_a_stone_of_this_board_with_a_world_id_of_the_last_board_is_on_its_tray() -> None:
    # the world gives a later board's stones the ids of the last board's: an id says nothing of the board
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0))
    sc.step(1, [_sheet("laid")])
    sc.step(14)  # board A's tray arrives
    sc.on = {}
    sc.step(3, motion="moving")  # A leaves
    sc.on = {11: _stone(11, -0.4, 0.5), 12: _stone(12, 0.4, 0.5)}
    sc.step(12, confirmed=0)  # board B stops without a confirmed inventory: its tray begins and does not arrive
    sc.on[2] = _stone(2, 0.0, 0.5)  # A's world id 2 on a stone of B, seen while B moves on
    sc.step(2, motion="moving")
    sc.cover(2)
    sc.step(1, [_sheet("laid", 2)], motion="moving")
    sc.step(14)
    _, second = _trays(sc.frames)
    assert _arrived(second) == 3
    assert _stone_of(second, 2).under_sheet


@pytest.mark.parametrize("paper", [True, False])
def test_a_stone_of_the_prior_board_waits_for_a_sight_with_or_without_paper(paper: bool) -> None:
    # board A's stones leave the world while A moves out; at B's stop the world shows a stone with A's id 2 that the
    # camera does not see directly there: a stone of the prior board (a departing stone's projected track), which joins
    # only once the camera sees it, paper or not
    sc = _Scene(_stone(1, -0.6, mode="seen"), _stone(2, 0.0, mode="seen"))
    sc.step(15)
    sc.on = {}
    sc.step(3, motion="moving")
    sc.on = {
        11: _stone(11, -0.4, 0.5, mode="seen"),
        12: _stone(12, 0.4, 0.5, mode="seen"),
        2: _stone(2, 0.0, 0.5, detected=False),
    }
    sc.step(16)
    first, second = _trays(sc.frames, BOUNDS, paper=paper)
    assert first.leaving is not None
    assert _arrived(second) == 2
    assert not any(s.id.endswith("-2-2") for s in second.stones)


EDGE_BOARD = {"cx": 0.0, "cy": 0.0, "theta": 0.0, "hw": 1.0, "hh": 0.5}
"""A drawn board whose long side lies along x: a place is inside it up to |y| = 0.545 (1.05 * hh + 0.02)."""


@pytest.mark.parametrize(
    ("paper", "bounds", "outline", "taken"),
    [
        (True, BOUNDS, None, True),
        (True, BOUNDS, _crossing(0.5 * BOUNDS_SLACK), False),  # its outline does not lie inside the bounds
        (True, BOUNDS, [[46.0, 74.0], [54.0, None], [54.0, 82.0], [46.0, 82.0]], False),  # an outline that lies nowhere
        (True, None, None, False),  # no bounds
        (False, BOUNDS, None, False),  # no paper
    ],
)
def test_on_a_tray_with_paper_a_stone_just_past_the_drawn_board_is_on_it(
    paper: bool, bounds: Bounds | None, outline: list[list[float]] | None, taken: bool
) -> None:
    # the drawn board eases after a board that has just stopped and cuts off its leading row: a stone whose outline lies
    # inside the bounds and whose place lies at most EDGE_D of its short side (0.2 m) past the board is on it
    assert EDGE_D == 1.0
    past: dict[str, Any] = {} if outline is None else {"outline": outline}
    sc = _Scene(
        _stone(1, 0.0, 0.0),
        _stone(2, 0.0, -0.3),
        _stone(3, 0.0, 0.7, **past),  # 0.155 m past the board
        _stone(4, 0.6, 0.8),  # 0.255 m past it: off the board
    )
    sc.step(1, [_sheet("laid")] if paper else [])
    sc.step(14)
    for w in sc.frames:
        w["draw"] = {"board": dict(EDGE_BOARD)}
    (tray,) = _trays(sc.frames, bounds)
    assert {s.world_id for s in tray.stones} == ({1, 2, 3} if taken else {1, 2})


@pytest.mark.parametrize(
    ("y", "dx", "found"),
    [
        (0.4, 0.0, True),  # inside the drawn board
        (0.7, 0.0, True),  # past it, at its edge
        (0.7, 0.10, True),  # at the edge, within NEAR (0.12) of the stone's place
        (0.7, 0.13, False),  # at the edge, farther than NEAR from it: no place the arrival took
    ],
)
def test_a_stone_the_arrival_took_at_the_board_edge_is_inside_the_board_after_it(
    y: float, dx: float, found: bool
) -> None:
    # the board's edge holds for the tray's life: the world renaming a stone there relinks it, as it does a stone
    # inside the drawn board
    sc = _Scene(_stone(1, 0.0, 0.0), _stone(2, 0.0, -0.3), _stone(3, 0.0, y))
    sc.step(1, [_sheet("laid")])
    sc.step(14)
    del sc.on[3]
    sc.on[13] = _stone(13, dx, y, mode="seen")
    sc.step(1, [synth.ev("delete", 3, why="absent"), synth.ev("new", 13)])
    sc.step(20)
    for w in sc.frames:
        w["draw"] = {"board": dict(EDGE_BOARD)}
    (tray,) = _trays(sc.frames, BOUNDS)
    s = _stone_of(tray, 3)
    assert (s.status, s.sure, s.world_id) == (("on", True, 13) if found else ("on", False, None))


def _narrow(sid: int, x: float, y: float = 0.0, **kw: Any) -> dict[str, Any]:
    """A 0.2 x 0.1 m stone (short side 0.1 m) at (x, y), outline as `_stone`'s."""
    s = _stone(sid, x, y, **kw)
    s["solid"] = {"pos": [x, y, 0.03], "q": [0.0, 0.0, 0.0, 1.0], "dims": [0.2, 0.1, 0.06]}
    return s


@pytest.mark.parametrize("retired", [False, True])
def test_a_stone_beyond_the_board_edge_next_to_an_edge_stone_is_not_on_the_tray(retired: bool) -> None:
    # stone 3 lies 0.055 m past the drawn board (its short side is 0.1 m): the arrival takes it at the edge; stone 4,
    # 0.11 m beyond it, lies 0.165 m past the board: not at the edge, so it is never added and never stands for stone 3
    sc = _Scene(_narrow(1, 0.0, 0.0), _narrow(2, 0.0, -0.3), _narrow(3, 0.0, 0.6), _narrow(4, 0.0, 0.71))
    sc.step(1, [_sheet("laid")])
    sc.step(9)
    if retired:
        del sc.on[3]
        sc.step(1, [synth.ev("delete", 3, why="absent")])
    for _ in range(2):
        sc.step(1, left=TRUSTED)
        sc.step(10)
    for w in sc.frames:
        w["draw"] = {"board": dict(EDGE_BOARD)}
    (tray,) = _trays(sc.frames, BOUNDS)
    assert _arrived(tray) == 3
    assert _facts(tray, "added") == []
    assert 4 not in {s.world_id for s in tray.stones}
    if retired:
        s = _stone_of(tray, 3)
        assert (s.status, s.sure, s.world_id) == ("on", False, None)


@pytest.mark.parametrize(
    ("paper", "seen", "why", "arrived"),
    [
        (True, False, "stranded", 4),
        (True, False, "absent", 4),
        (True, True, "stranded", 5),  # the camera saw the stone at this stop
        (True, False, "hand", 5),  # a hand emptied a slot
        (True, False, "carried-away", 5),  # a hand carried the stone away
        (False, False, "stranded", 5),  # no paper
    ],
)
def test_on_a_tray_with_paper_what_the_world_retires_unseen_does_not_hold_the_arrival_back(
    paper: bool, seen: bool, why: str, arrived: int
) -> None:
    # while a papered board settles, the world retires what it only remembered of it: a delete of a stone the camera has
    # not seen at this stop breaks no calm run, so the tray arrives at the stop's fifth frame (quiet 5) as without it
    sc = _Scene(_stone(1, -0.6, mode="seen"), _stone(2, 0.0, mode="seen"), _stone(9, 0.6, detected=seen))
    sc.step(2)
    del sc.on[9]
    sc.step(1, [synth.ev("delete", 9, why=why)])
    sc.step(12)
    (tray,) = _trays(sc.frames, paper=paper)
    assert tray.arrived is not None
    assert tray.arrived.g == arrived
    assert _arrived(tray) == 2


def test_on_a_tray_with_paper_a_delete_after_the_arrival_breaks_the_calm_run() -> None:
    # Settling holds until the tray arrives: after it the world's delete of a remembered stone resets calm as ever, so
    # the remembered stone 8, not seen at two calm moments, is doubted when the tray leaves
    sc = _Scene(
        _stone(1, -0.6, mode="seen"),
        _stone(2, 0.0, mode="seen"),
        _stone(8, 0.3, detected=False),
        _stone(9, 0.6, detected=False),
    )
    sc.step(1, [_sheet("laid")])
    sc.step(14)
    del sc.on[9]
    sc.step(1, [synth.ev("delete", 9, why="stranded")])
    sc.step(12)
    (tray,) = _trays(sc.frames, BOUNDS)
    assert tray.arrived is not None
    assert tray.arrived.g == 4
    assert (_stone_of(tray, 8).id, "unseen") in _facts(tray, "unsure")


def test_on_a_tray_with_paper_a_settling_delete_does_not_end_the_quiet_run() -> None:
    # a delete Settling reads as none before the arrival is none for the run of otherwise quiet observations too
    # (4.6.1): stone 1 missing for one frame two frames after the arrival is not the run's third frame, so nothing of
    # the remembered stone 3 is read there and it is not doubted
    sc = _Scene(
        _stone(1, -0.6, mode="seen"),
        _stone(2, 0.0, mode="seen"),
        _stone(3, 0.3, detected=False),
        _stone(9, 0.6, detected=False),
    )
    sc.step(3)
    del sc.on[9]
    sc.step(1, [synth.ev("delete", 9, why="absent")])
    sc.step(2)
    one = sc.on.pop(1)
    sc.step(1)
    sc.on[1] = one
    sc.step(22)
    (tray,) = _trays(sc.frames, BOUNDS, paper=True)
    assert tray.arrived is not None
    assert tray.arrived.g == 4
    assert _facts(tray, "unsure") == []


@pytest.mark.parametrize(
    ("paper", "bounds", "outline", "detected", "taken"),
    [
        (True, BOUNDS, OFF, False, False),
        (True, BOUNDS, _crossing(1.5 * BOUNDS_SLACK), False, False),
        (True, BOUNDS, _crossing(0.5 * BOUNDS_SLACK), False, True),  # remembered outlines are drawn a little large
        (True, BOUNDS, OFF, True, True),  # the camera sees it: the bounds do not decide
        (True, BOUNDS, OFF[:2], False, True),  # no outline to judge
        (True, BOUNDS, [*OFF[:2], [208.0, None], OFF[3]], False, True),  # nor one that is not numbers
        (True, None, OFF, False, True),  # no bounds
        (False, BOUNDS, OFF, False, True),  # no paper
    ],
)
def test_a_remembered_stone_off_the_tray_bounds_is_not_on_a_tray_with_paper(
    paper: bool, bounds: Bounds | None, outline: list[list[float | None]], detected: bool, taken: bool
) -> None:
    assert BOUNDS_SLACK == 10.0
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(9, 0.6, outline=outline, detected=detected))
    sc.step(1, [_sheet("laid")] if paper else [])
    sc.step(14)
    (tray,) = _trays(sc.frames, bounds)
    assert _arrived(tray) == (3 if taken else 2)


@pytest.mark.parametrize(
    ("outline", "boxed", "taken"),
    [
        (None, False, True),  # at its own place, inside the bounds
        (_crossing(0.5 * BOUNDS_SLACK), False, True),
        (OFF, False, False),  # the world's outline of it lies off the pallet
        (OFF, True, False),  # the model still boxes it through the paper: covered all the same
    ],
)
def test_a_covered_stone_the_camera_saw_moving_in_is_on_the_tray_inside_the_bounds(
    outline: list[list[float]] | None, boxed: bool, taken: bool
) -> None:
    # a covered stone the camera saw only while its board moved in has the world's outline: off the bounds it is not a
    # stone of this pallet
    own: dict[str, Any] = {} if outline is None else {"outline": outline}
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(9, 0.6, **own))
    sc.step(5, motion="moving")
    sc.cover(9)
    sc.on[9]["detected"] = boxed
    sc.step(1, [_sheet("laid", 9)], motion="moving")
    sc.step(14)
    (tray,) = _trays(sc.frames, BOUNDS)
    assert _arrived(tray) == (3 if taken else 2)
    assert any(s.under_sheet for s in tray.stones) is taken


def test_a_covered_stone_the_camera_only_remembered_at_this_stop_is_not_on_the_tray_off_the_bounds() -> None:
    # seen while its board moved in, then only remembered at the stop (not detected), then covered: the camera has not
    # seen it directly at this stop, so the bounds judge it
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(9, 0.6, outline=OFF))
    sc.step(5, motion="moving")
    sc.on[9].update(mode="kept", detected=False)
    sc.step(3)
    sc.cover(9)
    sc.step(1, [_sheet("laid", 9)])
    sc.step(14)
    (tray,) = _trays(sc.frames, BOUNDS)
    assert _arrived(tray) == 2


def test_a_covered_stone_the_camera_saw_at_this_stop_is_on_the_tray_off_the_bounds() -> None:
    # the bounds judge what the camera does not see: a stone it saw directly at this stop before the paper covered it
    # is taken where it was seen, as it is when the tray arrives before the paper
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(9, 0.6, outline=OFF))
    sc.step(2)
    sc.cover(9)
    sc.step(1, [_sheet("laid", 9)])
    sc.step(14)
    (tray,) = _trays(sc.frames, BOUNDS)
    assert _arrived(tray) == 3
    assert _stone_of(tray, 9).under_sheet


@pytest.mark.parametrize("under_paper", [False, True])
def test_a_remembered_stone_inside_the_bounds_is_on_the_next_tray_whatever_its_world_id(under_paper: bool) -> None:
    # board A leaves (under paper: its covered stone 3 is retired for the sheet on the first moving frame, which closes
    # its tray there); the world still remembers A's stone 2 where A stood, inside the bounds, and the camera never
    # sees it on board B: a world id of the last board is no reason to leave it out
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(3, 0.6))
    sc.step(10)
    sc.cover(3)
    sc.step(5, [_sheet("laid", 3)])
    del sc.on[1], sc.on[3]
    sc.on[2]["detected"] = False
    sc.step(1, [synth.ev("delete", 3, why="sheet")] if under_paper else [], motion="moving")
    sc.step(2, motion="moving")
    sc.on[11], sc.on[12] = _stone(11, -0.4, 0.5), _stone(12, 0.4, 0.5)
    sc.step(16)
    first, second = _trays(sc.frames, BOUNDS)
    assert first.leaving is not None
    assert (first.leaving.g == 15) is under_paper
    assert _arrived(second) == 3
    assert any(s.id.endswith("-2-2") for s in second.stones)


def test_a_board_that_left_before_the_sessions_first_paper_keeps_the_rules_without_paper() -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0))
    sc.step(15)
    _lose(sc, 2, [])  # stone 2 lost with no hand: an unclear removal on a tray without paper
    sc.step(1, [_sheet("laid")], motion="moving")  # the session's first paper comes after the board left
    sc.step(2, motion="moving")
    sc.on = {11: _stone(11, -0.4, 0.5), 12: _stone(12, 0.4, 0.5)}
    sc.step(16)
    first, second = _trays(sc.frames)
    assert not first.paper
    assert _facts(first, "removed") == [(_stone_of(first, 2).id, "not_found")]
    assert second.paper


@pytest.mark.parametrize("paper", [True, False])
def test_on_a_tray_with_paper_only_a_stone_seen_on_the_tray_is_one_more(paper: bool) -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0))
    sc.step(1, [_sheet("laid")] if paper else [])
    sc.step(14)
    sc.on[7] = _stone(7, 0.6)  # one more stone
    sc.on[8] = _stone(8, -0.55)  # a box at stone 1's place: stone 1 seen again
    sc.on[9] = _stone(9, 0.6, 0.6)  # seen, then only remembered
    sc.on[10] = _stone(10, 0.6, -0.6, outline=OFF)  # outside the tray bounds
    sc.step(4, [synth.ev("new", n) for n in (7, 8, 9, 10)])
    sc.on[9]["detected"] = False
    sc.step(20)
    (tray,) = _trays(sc.frames, BOUNDS)
    assert sorted(f.world_id or 0 for f in tray.facts if f.kind == "added") == ([7] if paper else [7, 8, 9, 10])


@pytest.mark.parametrize(
    ("paper", "case", "certain"),
    [
        (True, "outside", [7]),
        (False, "outside", [7, 10]),
        (True, "twin", []),
        (False, "twin", [8]),
    ],
)
def test_on_a_tray_with_paper_a_settle_adds_no_stone_seen_again_or_outside_the_bounds(
    paper: bool, case: str, certain: list[int]
) -> None:
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0))
    sc.step(1, [_sheet("laid")] if paper else [])
    sc.step(14)
    if case == "outside":
        sc.on[7] = _stone(7, 0.6)  # one more stone
        sc.on[10] = _stone(10, 0.6, -0.6, outline=OFF)  # outside the tray bounds
    else:
        # at stone 1's place, of another size: its box leaves stone 1 not sure, and no stone of a doubted stone's
        # size is added for certain, so only a stone of another size can be
        sc.on[8] = _stone(8, -0.55)
        sc.on[8]["solid"]["dims"] = [0.6, 0.45, 0.09]
    sc.step(1, [synth.ev("new", n) for n in sorted(set(sc.on) - {1, 2})])
    sc.step(10)  # a calm moment
    sc.step(1, left=TRUSTED)  # a hand over the board, then a second calm moment: the same place twice adds for certain
    sc.step(10)
    (tray,) = _trays(sc.frames, BOUNDS)
    assert sorted(f.world_id or 0 for f in tray.facts if f.kind == "added" and f.certain) == certain


def test_on_a_tray_with_paper_a_stone_set_where_a_removed_stone_lay_is_one_more() -> None:
    sc = _board()
    sc.on[2]["mode"] = "carry"
    sc.step(2, [synth.ev("lift", 2, "right")], right={"state": "carry", "stone": 2})
    _lose(sc, 2, [synth.ev("gone", 2, "right")], right={"state": "carry", "stone": 2})  # carried off: removed
    sc.on[7] = _stone(7, 0.05)
    sc.step(10, [synth.ev("new", 7)])
    (tray,) = _trays(sc.frames)
    assert _stone_of(tray, 2).status == "removed"
    assert [f.world_id for f in tray.facts if f.kind == "added"] == [7]


@pytest.mark.parametrize("paper", [True, False])
def test_on_a_tray_with_paper_a_lost_stone_is_the_unidentified_stone_seen_at_its_place(paper: bool) -> None:
    # a hand the world does not trust works on stone 4 beside stone 2 just before stone 2's track ends: without paper
    # nothing then says that the stone seen at stone 2's place later is stone 2 (a hand could have put another there)
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(4, 0.3), _stone(3, 0.9))
    sc.step(10)
    if paper:
        sc.cover(3)
    sc.step(9, [_sheet("laid", 3)] if paper else [])
    sc.step(1, [synth.ev("lift", 4, "left")], left=UNTRUSTED)  # g19
    _lose(sc, 2, [])  # g20 (t 4.0), quiet to g40
    sc.on[7] = _stone(7, 0.05)  # more than RENAME_T after the loss: not a rename
    sc.step(10, [synth.ev("new", 7)])
    (tray,) = _trays(sc.frames)
    stone = _stone_of(tray, 2)
    if paper:
        assert (stone.status, stone.world_id) == ("on", 7)
        assert [c for s, c in _facts(tray, "unsure") if s == stone.id] == ["matched_at_leaving"]
        assert not _facts(tray, "removed")
        assert not _facts(tray, "added")
    else:
        assert _facts(tray, "removed") == [(stone.id, "not_found")]
        assert [f.world_id for f in tray.facts if f.kind == "added"] == [7]
    assert tray.check() == []


def test_on_a_tray_with_paper_a_stone_farther_than_twin_d_is_not_the_lost_stone() -> None:
    assert TWIN_D == 0.6
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(4, 0.3), _stone(3, 0.9))
    sc.step(10)
    sc.cover(3)
    sc.step(9, [_sheet("laid", 3)])
    sc.step(1, [synth.ev("lift", 4, "left")], left=UNTRUSTED)
    _lose(sc, 2, [])
    sc.on[7] = _stone(7, 0.0, 0.5)  # 0.5 from stone 2: more than TWIN_D of its short side (0.12), within LEAVE_D
    sc.step(10, [synth.ev("new", 7)])
    (tray,) = _trays(sc.frames)
    stone = _stone_of(tray, 2)
    assert (stone.status, stone.world_id) == ("on", None)
    assert [f.world_id for f in tray.facts if f.kind == "added"] == [7]
    assert tray.check() == []


@pytest.mark.parametrize(
    ("score", "paired"), [(None, True), ((300, 150), False), ((300, 50), True), ((450, 150), True)]
)
def test_a_lost_stone_is_not_the_stone_at_its_place_when_their_looks_disagree(
    monkeypatch: pytest.MonkeyPatch, score: tuple[int, int] | None, paired: bool
) -> None:
    # the look score of the lost stone's chain against the unidentified stone's look (permille, cells): below T_DIFF
    # (400) over at least N_ID (100) cells they disagree
    ledger = TrayLedger(TrayCounts(), 1, "dry1", lambda _: None)
    at = TrayPoint(0, 0.0, None)
    tr = _Tray(n=1, paper=True)
    s = TrayLedger._new(tr, "s", StoneView.from_json(_stone(2, 0.0)), at)
    look = _Look(wid=7, cells=cast(Any, None), g=0, t=0.0, place=(0.05, 0.0), size=s.size)
    s.chain, tr.store[7] = [look], look
    monkeypatch.setattr(ledger, "_chain_score", lambda *_: score)
    assert ledger._paper_pair(tr, s, 7, _Unid(born=at, place=(0.05, 0.0), size=s.size)) is paired
    assert not ledger._paper_pair(tr, s, 7, _Unid(born=at, place=(0.5, 0.0), size=s.size))  # not at its place


def test_a_covered_stone_retired_for_the_sheet_on_a_still_board_leaves_the_tray_on() -> None:
    sc = _Scene(*(_stone(n, -0.6 + 0.4 * n) for n in (1, 2, 3, 4)))
    sc.step(10)
    sc.cover(1, 2, 3, 4)
    sc.step(5, [_sheet("laid", 1, 2, 3, 4)])
    del sc.on[1]
    sc.step(1, [synth.ev("delete", 1, why="sheet")])  # no `lifted` event names it; stones 2 to 4 stay in place
    sc.step(15)
    (tray,) = _trays(sc.frames)
    stone = _stone_of(tray, 1)
    assert tray.leaving is not None
    assert tray.leaving.g > 15
    assert [(f.g, f.code, f.tray_stones) for f in tray.facts if f.kind == "sheet"][-1] == (
        15,
        "sheet_lifted",
        (stone.id,),
    )
    assert (stone.status, stone.sure) == ("on", False)
    assert [(f.stone, f.why) for f in tray.facts if f.kind == "unsure"] == [
        (stone.id, "its track ended when the paper lifted")
    ]
    assert tray.check() == []


def test_the_self_check_reads_a_stone_left_on_without_a_world_stone_on_a_tray_with_paper() -> None:
    # stone 9 is under paper from the start and never on the tray: the tray has paper but no sheet fact
    sc = _Scene(_stone(1, -0.6), _stone(2, 0.0), _stone(9, 0.6, under_sheet=True, detected=False))
    sc.step(15)
    _lose(sc, 2, [])
    (tray,) = _trays(sc.frames)
    assert tray.paper
    assert not [f for f in tray.facts if f.kind == "sheet"]
    assert _stone_of(tray, 2).world_id is None
    assert tray.check() == []
    assert dataclasses.replace(tray, paper=False).check() == ["C6"]
