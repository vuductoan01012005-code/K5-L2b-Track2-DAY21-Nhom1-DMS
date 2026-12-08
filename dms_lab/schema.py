"""Label contract helpers: enums, eye aggregation, review-reason requirements."""
from __future__ import annotations

from .config import LabConfig

EYE_ENUM = ["open", "half", "closed", "occluded", "unknown"]


def aggregate_eye(left: str, right: str) -> tuple[str, str | None]:
    """Return (aggregate, required_review_reason or None) per guideline §4.1.

    occluded wins; then unknown; open+open=open; closed+closed=closed;
    half with open/half = half; closed with open/half = unknown (+asymmetric).
    """
    if left == "occluded" or right == "occluded":
        return "occluded", None
    if left == "unknown" or right == "unknown":
        return "unknown", None
    pair = {left, right}
    if pair == {"open"}:
        return "open", None
    if pair == {"closed"}:
        return "closed", None
    if "closed" in pair:
        return "unknown", "asymmetric"
    return "half", None  # half+half, half+open


def state_fields(cfg: LabConfig) -> dict[str, list[str]]:
    return dict(cfg.taxonomy["state_fields"])


def event_fields(cfg: LabConfig) -> dict[str, list[str]]:
    return dict(cfg.taxonomy["event_fields"])


def event_defs(cfg: LabConfig) -> dict[str, dict]:
    return dict(cfg.taxonomy["events"])


def all_track_fields(cfg: LabConfig) -> list[str]:
    return list(state_fields(cfg)) + list(event_fields(cfg)) + list(cfg.taxonomy["bool_fields"])


STATE_GROUPS = ["eye_left", "eye_right", "eye", "mouth", "head", "gaze"]
