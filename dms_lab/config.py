"""Configuration loading. All paths are resolved relative to the repo root unless absolute."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO_ROOT / "config" / "lab.yaml"


class ConfigError(Exception):
    pass


def _resolve(p: str | os.PathLike, base: Path) -> Path:
    path = Path(p)
    return path if path.is_absolute() else (base / path)


def load_yaml(path: str | os.PathLike) -> dict:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"missing config file: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"config is not a mapping: {path}")
    return data


def deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Skeleton:
    name: str
    ids: list[int]
    closed: bool
    min_visible: int

    @property
    def edges(self) -> list[tuple[int, int]]:
        e = [(self.ids[i], self.ids[i + 1]) for i in range(len(self.ids) - 1)]
        if self.closed:
            e.append((self.ids[-1], self.ids[0]))
        return e


@dataclass
class LabConfig:
    path: Path
    raw: dict
    taxonomy: dict
    skeleton_raw: dict
    skeletons: dict[str, Skeleton] = field(default_factory=dict)

    # convenience accessors -------------------------------------------------
    @property
    def fps_num(self) -> int:
        return int(self.raw["media"]["fps_num"])

    @property
    def fps_den(self) -> int:
        return int(self.raw["media"]["fps_den"])

    @property
    def guideline_version(self) -> str:
        return str(self.raw.get("guideline_version") or self.taxonomy.get("guideline_version"))

    @property
    def point_to_skeleton(self) -> dict[int, str]:
        return {pid: s.name for s in self.skeletons.values() for pid in s.ids}

    @property
    def all_point_ids(self) -> list[int]:
        return sorted(self.point_to_skeleton)

    def point_label(self, pid: int) -> str:
        return self.skeleton_raw.get("point_label_format", "p{id}").format(id=pid)

    def resolve(self, p: str | os.PathLike) -> Path:
        return _resolve(p, REPO_ROOT)

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.raw
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


def load_config(path: str | os.PathLike | None = None, overrides: dict | None = None) -> LabConfig:
    path = Path(path) if path else DEFAULT_CONFIG
    raw = load_yaml(path)
    # demo configs may inherit from lab.yaml
    if "extends" in raw:
        parent = _resolve(raw.pop("extends"), path.parent)
        raw = deep_merge(load_yaml(parent), raw)
    # A demo root (marker file DEMO_ROOT next to config/) keeps its manifests and media inside itself. Paths not
    # set in the demo config file itself default to <root>/manifests and <root>/media, never to the inherited
    # student data/ folder (which may exist on the instructor's machine).
    demo_root = path.resolve().parent.parent
    if (demo_root / "DEMO_ROOT").exists():
        own = load_yaml(path).get("paths") or {}
        raw["paths"] = {**(raw.get("paths") or {}), "manifests": own.get("manifests", str(demo_root / "manifests")),
                        "prepared": own.get("prepared", str(demo_root / "media"))}
    if overrides:
        raw = deep_merge(raw, overrides)
    for key in ("media", "taxonomy", "skeleton"):
        if key not in raw:
            raise ConfigError(f"config {path} missing key '{key}'")
    tax = load_yaml(_resolve(raw["taxonomy"], REPO_ROOT))
    sk = load_yaml(_resolve(raw["skeleton"], REPO_ROOT))
    skeletons = {
        name: Skeleton(name=name, ids=[int(i) for i in d["ids"]], closed=bool(d["closed"]), min_visible=int(d["min_visible"]))
        for name, d in sk["skeletons"].items()
    }
    ids = [i for s in skeletons.values() for i in s.ids]
    if sorted(ids) != list(range(50)):
        raise ConfigError("skeleton50.yaml must define point IDs 0..49 exactly once")
    return LabConfig(path=path, raw=raw, taxonomy=tax, skeleton_raw=sk, skeletons=skeletons)
