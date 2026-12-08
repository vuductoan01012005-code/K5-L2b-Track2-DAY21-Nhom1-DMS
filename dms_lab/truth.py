"""Per-frame reference record used to build CVAT payloads (gold, demo snapshots, test fixtures).

This module only holds the data structure. How synthetic media and its truth are generated lives in the
course team's coach repo, not here: students get rendered media and annotate it.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FrameTruth:
    frame: int
    visible: bool                      # track active (not outside)
    states: dict | None                # None when not visible
    landmarks: dict[int, tuple] = field(default_factory=dict)  # pid -> (x, y, visibility, reason)
    box: tuple | None = None           # x1,y1,x2,y2 (CVAT coords)
    params: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"frame": self.frame, "visible": self.visible, "states": self.states,
                "landmarks": {str(k): list(v) for k, v in self.landmarks.items()}, "box": list(self.box) if self.box else None}

    @classmethod
    def from_json(cls, d: dict) -> "FrameTruth":
        return cls(frame=int(d["frame"]), visible=bool(d["visible"]), states=d["states"],
                   landmarks={int(k): tuple(v) for k, v in d["landmarks"].items()}, box=tuple(d["box"]) if d["box"] else None)
