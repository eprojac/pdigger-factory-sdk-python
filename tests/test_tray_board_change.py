"""A board change (SDK-DESIGN.md 4.6.1): the gap between two boards under the camera ends the tray, even when the world
hands the next board's stones the last board's world ids."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Sequence
from typing import Any

import pytest

from pdigger_factory_sdk import Tray
from pdigger_factory_sdk.models import WorldLayer
from pdigger_factory_sdk.trays import BOARD_DIP, BOARD_DIPS, BOARD_LEVEL, BOARD_MIN, TrayCounts, TrayLedger, TrayPoint

from . import synth

BOUNDS = (0.0, 0.0, 100.0, 66.0)
"""Tray bounds around the outlines of stones 1-12 (rows 1-3): with BOUNDS_SLACK, row 4's outlines (70-78 px) pass
them."""
BOARD = {"cx": 0.0, "cy": -0.2, "theta": 0.0, "hw": 0.8, "hh": 0.5}
"""A drawn board around stones 1-12: a place is inside it up to 0.545 from y = -0.2, so row 4 (y = 0.6) lies past it."""


def _stone(sid: int, mode: str) -> dict[str, Any]:
    """Stone `sid` of a board of up to 16, on a 4 x 4 grid 0.4 m apart; its 8 px outline sits at its own place."""
    x, y = -0.6 + 0.4 * ((sid - 1) % 4), -0.6 + 0.4 * ((sid - 1) // 4)
    s = synth.stone(sid, x, y)
    px, py = 50.0 + 40.0 * x, 50.0 + 40.0 * y
    s["outline"] = [[px - 4.0, py - 4.0], [px + 4.0, py - 4.0], [px + 4.0, py + 4.0], [px - 4.0, py + 4.0]]
    s["mode"] = mode
    return s


class _Scene:
    """Frames 0.2 s apart showing the board's stones 1..`n`, `seen` while the board stands and `transit` while it moves.
    `hidden` of them (the first) and those in `hide` are not detected: `kept` while the board stands and, as the world
    sends them, undetected `transit` while it moves (`kept` with `remembered`); those in `matched` are `kept` and
    detected (a remembered stone the detector matched); those in `covered` lie under a sheet. `left` and `right` are
    the hands' states, `untrusted` names the hands the world flags `untrusted`, `held` the stone each hand holds (its
    mode `carry`), and the stones in `without` are no longer in the world."""

    def __init__(self, n: int, *, board: dict[str, float] | None = None) -> None:
        self.n = n
        self.board = board
        self.g = 0
        self.frames: list[dict[str, Any]] = []

    def step(
        self,
        frames: int,
        *,
        hidden: int = 0,
        hide: Iterable[int] = (),
        covered: Iterable[int] = (),
        matched: Iterable[int] = (),
        remembered: bool = False,
        motion: str = "static",
        confirmed: int | None = None,
        left: str = "free",
        right: str = "free",
        untrusted: Iterable[str] = (),
        held: dict[str, int] | None = None,
        without: Iterable[int] = (),
        events: Sequence[dict[str, Any]] = (),
    ) -> None:
        held = held or {}
        carried = set(held.values())
        away = set(without)
        gone = set(range(1, hidden + 1)) | set(hide)
        under = set(covered)
        kept = set(matched)
        moving = motion == "moving"
        for _ in range(frames):
            stones = [_stone(sid, "transit" if moving else "seen") for sid in range(1, self.n + 1) if sid not in away]
            for s in stones:
                if s["id"] in carried:
                    s["mode"] = "carry"
                if s["id"] in gone:
                    s.update(mode="transit" if moving and not remembered else "kept", detected=False)
                if s["id"] in kept:
                    s.update(mode="kept", detected=True)
                if s["id"] in under:
                    s["under_sheet"] = True
            w = synth.world(
                self.g,
                round(self.g * 0.2, 6),
                stones=stones,
                confirmed=confirmed,
                left=left,
                right=right,
                left_stone=held.get("left"),
                right_stone=held.get("right"),
                events=copy.deepcopy(list(events)),
            )
            for side in untrusted:
                w["hands"][side]["untrusted"] = True
            w["motion"] = motion
            if self.board is not None:
                w["draw"] = {"board": dict(self.board)}
            self.frames.append(w)
            self.g += 1

    def trays(self, *, bounds: tuple[float, float, float, float] | None = None, paper: bool = False) -> list[Tray]:
        closed: list[Tray] = []
        ledger = TrayLedger(TrayCounts(), 1, "dry1", closed.append, bounds, paper=paper)
        for w in self.frames:
            ledger.feed(WorldLayer.from_json(w), TrayPoint(w["g"], w["t"], None))
        ledger.close()
        return closed


def _arrived(tray: Tray) -> int | None:
    (f,) = (f for f in tray.facts if f.kind == "arrived")
    return f.stones


def _changes(tray: Tray) -> list[str]:
    return [f.kind for f in tray.facts if f.kind in ("removed", "added")]


def test_the_constants_are_the_specs() -> None:
    assert (BOARD_DIP, BOARD_MIN, BOARD_DIPS, BOARD_LEVEL) == (0.7, 10, 2, 5)


def test_a_dip_in_direct_sight_while_the_board_moves_ends_the_tray() -> None:
    sc = _Scene(12)
    sc.step(15)  # board A stands and arrives: 12 stones seen directly
    sc.step(4, hidden=7, motion="moving")  # the gap between two boards: 5 seen directly, less than 0.7 x 12
    sc.step(15)  # board B stands; the world gave its stones board A's ids
    a, b = sc.trays()
    assert (_arrived(a), _arrived(b)) == (12, 12)
    assert a.leaving is not None
    assert b.arrived is not None
    assert a.leaving.g < b.arrived.g
    assert _changes(a) == _changes(b) == []
    assert {s.world_id for s in a.stones} == {s.world_id for s in b.stones} == set(range(1, 13))
    assert not {s.id for s in a.stones} & {s.id for s in b.stones}
    assert a.check() == b.check() == []


def test_a_jolt_of_the_same_board_keeps_the_tray() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=3, motion="moving")  # 9 seen directly: not below 0.7 x 12
    sc.step(15)
    (tray,) = sc.trays()
    assert _arrived(tray) == 12
    assert _changes(tray) == []


@pytest.mark.parametrize(("n", "hidden", "trays"), [(10, 3, 1), (10, 4, 2), (9, 8, 1)])
def test_the_dip_must_fall_below_the_share_of_a_board_of_ten_or_more(n: int, hidden: int, trays: int) -> None:
    """10 seen, 7 while moving is not below 0.7 x 10; 6 is. A board of 9 seen directly is left to the other rules."""
    sc = _Scene(n)
    sc.step(15)
    sc.step(4, hidden=hidden, motion="moving")
    sc.step(15)
    assert len(sc.trays()) == trays


def test_the_arrival_frame_begins_the_level() -> None:
    """The tray arrives on the board's last still frame, and the board moves on: the level is that frame's 12."""
    sc = _Scene(12)
    sc.step(12, confirmed=0)  # the visit begins; the inventory is not confirmed, so the tray does not arrive
    sc.step(1)  # confirmed: the tray arrives
    sc.step(4, hidden=7, motion="moving")
    sc.step(15)
    assert [_arrived(t) for t in sc.trays()] == [12, 12]


def test_one_dip_keeps_the_tray() -> None:
    """A single moving frame below the share is detector flicker, not the gap between two boards."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(2, motion="moving")
    sc.step(1, hidden=7, motion="moving")
    sc.step(2, motion="moving")
    sc.step(15)
    assert len(sc.trays()) == 1


def test_the_dips_count_from_the_last_visit() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(1, hidden=7, motion="moving")
    sc.step(2, motion="moving")
    sc.step(15)  # a visit: one dip, the tray goes on
    sc.step(1, hidden=7, motion="moving")
    sc.step(2, motion="moving")
    sc.step(15)  # one dip since that visit
    assert len(sc.trays()) == 1


def test_a_tray_that_has_not_arrived_takes_no_dips() -> None:
    """After a board change the next tray has not arrived (its inventory not confirmed), so a dip while its board moves
    counts for nothing: it is not measured against the last tray's level."""
    sc = _Scene(12)
    sc.step(15)  # tray 1 arrives
    sc.step(4, hidden=7, motion="moving")  # a board change
    sc.step(12, confirmed=0)  # tray 2 begins and does not arrive
    sc.step(4, hidden=7, motion="moving")
    sc.step(15)  # the camera's word continues tray 2, which arrives
    assert len(sc.trays()) == 2


def test_a_dip_on_an_earlier_move_since_the_last_visit_counts() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(2, hidden=7, motion="moving")  # the dips
    sc.step(5)  # a stop of 0.8 s: no visit
    sc.step(2, motion="moving")  # moving again, every stone seen
    sc.step(15)
    assert len(sc.trays()) == 2


def test_settling_frames_make_no_dips() -> None:
    """The board is at rest on the world's settling frames: what the camera misses then is not the gap."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(1, motion="moving")
    sc.step(4, hidden=7, motion="settling")
    sc.step(15)
    assert len(sc.trays()) == 1


@pytest.mark.parametrize(
    ("left", "right", "events"),
    [
        ("touch", "free", []),
        ("grasp", "free", []),
        ("free", "touch", []),
        ("free", "grasp", []),
        ("free", "free", [synth.ev("lift", 3)]),
        ("free", "free", [synth.ev("hinge", 3)]),
        ("free", "free", [synth.ev("carry", 3)]),
        ("free", "free", [synth.ev("place", 3)]),
        ("free", "free", [synth.ev("drop", 3)]),
        ("free", "free", [synth.ev("gone", 3)]),
        ("free", "free", [synth.ev("push", 3, side="left")]),
    ],
)
def test_a_hand_in_play_makes_no_dip(left: str, right: str, events: list[dict[str, Any]]) -> None:
    """Arms over the board hide its stones on the frames a worker reaches in while the board moves."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving", left=left, right=right, events=events)
    sc.step(15)
    assert len(sc.trays()) == 1


@pytest.mark.parametrize(("left", "right", "untrusted"), [("touch", "free", ["left"]), ("free", "grasp", ["right"])])
def test_a_hand_the_world_does_not_trust_is_no_hand(left: str, right: str, untrusted: list[str]) -> None:
    """A hand whose joints look false (`untrusted`) is read as free: the gap between two boards still dips."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving", left=left, right=right, untrusted=untrusted)
    sc.step(15)
    assert len(sc.trays()) == 2


def test_an_untrusted_hand_carrying_a_stone_is_in_play() -> None:
    """A worker lifts a stone from the standing board and carries it off while the board moves on a little: the world
    flags the carrying hand `untrusted` and the arm hides half the board. A hand that holds a stone is at work, so the
    frames make no dip, the board keeps its tray, and the stone's removal stands."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(1, right="grasp", events=[synth.ev("lift", 12, side="right")])
    sc.step(4, hidden=6, motion="moving", right="carry", untrusted=["right"], held={"right": 12})
    sc.step(1, motion="moving", without=[12], events=[synth.ev("gone", 12)])
    sc.step(15, without=[12])
    (tray,) = sc.trays()
    assert _arrived(tray) == 12
    assert _changes(tray) == ["removed"]


def test_an_untrusted_hand_with_a_hand_event_is_in_play() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving", left="grasp", untrusted=["left"], events=[synth.ev("lift", 3)])
    sc.step(15)
    assert len(sc.trays()) == 1


def test_a_trusted_hand_beside_an_untrusted_one_is_in_play() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving", left="touch", right="grasp", untrusted=["right"])
    sc.step(15)
    assert len(sc.trays()) == 1


def test_a_push_without_a_side_is_no_hand() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving", events=[synth.ev("push", 3)])
    sc.step(15)
    assert len(sc.trays()) == 2


def test_the_level_is_the_lower_median_of_the_latest_frames() -> None:
    """A worker's arms over the standing board leave 7 of 12 seen on its latest three frames: a level of 7, no rule."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(3, hidden=5)
    sc.step(4, hidden=8, motion="moving")
    sc.step(15)
    assert len(sc.trays()) == 1


def test_a_flicker_on_the_latest_frame_does_not_raise_the_level() -> None:
    """12 of 16 seen while the board stands and 16 on its latest frame: the level is 12, and 11 is no dip."""
    sc = _Scene(16)
    sc.step(15, hidden=4)
    sc.step(1)
    sc.step(4, hidden=5, motion="moving")
    sc.step(15)
    assert len(sc.trays()) == 1


def test_a_remembered_stone_out_of_sight_is_not_seen() -> None:
    """The world may keep a board's unseen stones `kept` while it moves: they are not seen directly either."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving", remembered=True)
    sc.step(15)
    assert len(sc.trays()) == 2


def test_a_remembered_stone_the_detector_matched_is_not_seen() -> None:
    """A `kept` stone that is detected is not observed on the board: 5 of 12 seen, the rest only remembered."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, matched=range(1, 8), motion="moving")
    sc.step(15)
    assert len(sc.trays()) == 2


def _levelled(levels: list[int]) -> _Scene:
    """A board of 16 whose tray arrives on the first of `levels`' frames (the inventory confirmed only then) and reads
    one frame for each level, the stones beyond it only remembered; then four moving frames see 11."""
    sc = _Scene(16)
    sc.step(12, confirmed=0)
    for level in levels:
        sc.step(1, hidden=16 - level)
    sc.step(4, hidden=5, motion="moving")
    sc.step(15)
    return sc


@pytest.mark.parametrize(
    ("levels", "trays"),
    [
        ([16, 16, 12, 12], 1),  # lower median 12: 11 is no dip (the upper median, 16, would split)
        ([16, 16, 16, 16, 10], 2),  # lower median 16: 11 dips (the lowest, 10, would not)
        ([10, 10, 10, 16, 16, 16], 2),  # the latest 5 give 16 (6 frames would give 10)
        ([16, 16, 16, 10, 10], 2),  # the latest 5 give 16 (4 frames or fewer would give 10)
    ],
)
def test_the_level_is_the_lower_median_of_the_latest_five_frames(levels: list[int], trays: int) -> None:
    assert len(_levelled(levels).trays()) == trays


def test_dips_before_the_first_paper_still_count() -> None:
    """The rule stops counting dips once the session's world reports paper; the dips counted before still end the tray
    at the next visit, even when that visit's frames show the first sheet."""
    sc = _Scene(12)
    sc.step(15)
    sc.step(2, hidden=7, motion="moving")
    sc.step(15, covered=(12,))
    assert len(sc.trays()) == 2


@pytest.mark.parametrize(("where", "trays"), [("bounds", 1), ("board", 1), ("nowhere", 2)])
def test_only_the_trays_stones_count(where: str, trays: int) -> None:
    """Stones 13-16 lie past the tray bounds or the drawn board and drop out while the board moves: 11 of 12 on the
    tray are seen. Counted, they would make 11 of 16, a dip."""
    sc = _Scene(16, board=BOARD if where == "board" else None)
    sc.step(15)
    sc.step(4, hide=(1, 13, 14, 15, 16), motion="moving")
    sc.step(15)
    assert len(sc.trays(bounds=BOUNDS if where == "bounds" else None)) == trays


def test_paper_leaves_the_board_to_the_other_rules() -> None:
    sc = _Scene(12)
    sc.step(15)
    sc.step(4, hidden=7, motion="moving")
    sc.step(15)
    assert len(sc.trays(paper=True)) == 1


def test_a_sheet_in_the_session_leaves_the_board_to_the_other_rules() -> None:
    sc = _Scene(13)
    sc.step(15, covered=(13,))  # a sheet over stone 13: the session has paper
    sc.step(4, hidden=7, covered=(13,), motion="moving")
    sc.step(15, covered=(13,))
    assert len(sc.trays()) == 1


def test_a_board_that_has_not_arrived_keeps_its_entry() -> None:
    sc = _Scene(12)
    sc.step(12, confirmed=0)  # a stop without a confirmed inventory: the tray begins and does not arrive
    sc.step(4, hidden=7, motion="moving")
    sc.step(15)
    sc.step(3, motion="moving")  # a jolt with every stone seen
    sc.step(15)
    (tray,) = sc.trays()
    assert _arrived(tray) == 12
