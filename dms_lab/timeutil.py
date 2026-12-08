"""Exact (rational) time arithmetic for CFR clips. Never compare thresholds on rounded floats."""
from __future__ import annotations

from fractions import Fraction


def n_frames(start: int, end: int) -> int:
    """Inclusive frame count."""
    return end - start + 1


def duration(start: int, end: int, fps_num: int, fps_den: int) -> Fraction:
    return Fraction(n_frames(start, end) * fps_den, fps_num)


def meets_threshold(rule: str, n: int, fps_num: int, fps_den: int) -> bool:
    """rule: 'gt_half_s' (strictly > 0.5 s) or 'ge_1s' (>= 1 s). Exact integer comparison."""
    if rule == "gt_half_s":
        return n * fps_den * 2 > fps_num
    if rule == "ge_1s":
        return n * fps_den >= fps_num
    raise ValueError(f"unknown duration rule {rule}")


def min_frames(rule: str, fps_num: int, fps_den: int) -> int:
    n = 1
    while not meets_threshold(rule, n, fps_num, fps_den):
        n += 1
    return n


def pts_ms(frame: int, fps_num: int, fps_den: int) -> Fraction:
    return Fraction(frame * fps_den * 1000, fps_num)


def fmt_ms(x: Fraction) -> str:
    return f"{float(x):.3f}"
