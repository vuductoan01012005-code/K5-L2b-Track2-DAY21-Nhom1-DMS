"""Event logic shared by normalizer, checker and gold builders.

Per-frame event attributes are tri-state strings: "true" | "false" | "unknown".
A frame where the track is outside / not visible is None (no observation).
Runs of "true" are never bridged across unknown / None / false.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Callable, Iterable, Sequence

from .timeutil import duration, meets_threshold, n_frames


def runs(values: Sequence, pred: Callable[[object], bool]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    start = None
    for i, v in enumerate(values):
        if pred(v):
            if start is None:
                start = i
        elif start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(values) - 1))
    return out


@dataclass
class EventRow:
    clip_id: str
    driver_id: str
    event: str
    start: int
    end: int
    fps_num: int
    fps_den: int
    partial_start: bool
    partial_end: bool
    status: str  # confirmed | pending | review

    @property
    def n(self) -> int:
        return n_frames(self.start, self.end)

    @property
    def duration_s(self) -> Fraction:
        return duration(self.start, self.end, self.fps_num, self.fps_den)

    @property
    def start_pts_ms(self) -> Fraction:
        return Fraction(self.start * self.fps_den * 1000, self.fps_num)

    @property
    def end_pts_ms(self) -> Fraction:  # exclusive
        return Fraction((self.end + 1) * self.fps_den * 1000, self.fps_num)


def classify_run(start: int, end: int, last_frame: int, rule: str, fps_num: int, fps_den: int) -> tuple[bool, bool, str]:
    partial_start = start == 0
    partial_end = end == last_frame
    if meets_threshold(rule, n_frames(start, end), fps_num, fps_den):
        status = "confirmed"
    elif partial_start or partial_end:
        status = "pending"
    else:
        status = "review"
    return partial_start, partial_end, status


def event_rows_from_attr(values: Sequence[str | None], *, clip_id: str, driver_id: str, event: str, rule: str,
                         fps_num: int, fps_den: int) -> list[EventRow]:
    last = len(values) - 1
    rows = []
    for s, e in runs(values, lambda v: v == "true"):
        ps, pe, st = classify_run(s, e, last, rule, fps_num, fps_den)
        rows.append(EventRow(clip_id, driver_id, event, s, e, fps_num, fps_den, ps, pe, st))
    return rows


def evidence_runs(states: Sequence[dict | None], field: str, value: str) -> list[tuple[int, int]]:
    return runs(states, lambda st: st is not None and st.get(field) == value)


UNOBSERVABLE = {"unknown", "occluded"}


def expected_event_attr(states: Sequence[dict | None], field: str, value: str, rule: str,
                        fps_num: int, fps_den: int) -> list[str | None]:
    """Reference policy (lab v1.1) for what a careful annotator should set per frame.

    - frames in an evidence run that meets the duration rule -> "true"
    - evidence runs touching the clip boundary but too short -> "true" (status pending, review_reason partial_event)
    - frames whose evidence field is unknown/occluded -> "unknown"
    - all other observed frames -> "false"
    - outside / missing frames -> None
    """
    last = len(states) - 1
    out: list[str | None] = []
    for st in states:
        if st is None:
            out.append(None)
        elif st.get(field) in UNOBSERVABLE:
            out.append("unknown")
        else:
            out.append("false")
    for s, e in evidence_runs(states, field, value):
        _, _, status = classify_run(s, e, last, rule, fps_num, fps_den)
        if status in ("confirmed", "pending"):
            for i in range(s, e + 1):
                out[i] = "true"
    return out


def tiou(a: tuple[int, int], b: tuple[int, int]) -> Fraction:
    """Temporal IoU on inclusive frame intervals."""
    inter = min(a[1], b[1]) - max(a[0], b[0]) + 1
    if inter <= 0:
        return Fraction(0)
    union = (a[1] - a[0] + 1) + (b[1] - b[0] + 1) - inter
    return Fraction(inter, union)


def overlapping_same_type(rows: Iterable[EventRow]) -> list[tuple[EventRow, EventRow]]:
    rows = sorted(rows, key=lambda r: (r.clip_id, r.driver_id, r.event, r.start))
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if (a.clip_id, a.driver_id, a.event) != (b.clip_id, b.driver_id, b.event):
                break
            if b.start <= a.end:
                out.append((a, b))
    return out
