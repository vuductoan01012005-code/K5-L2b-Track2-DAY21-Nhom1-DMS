"""Thin CVAT REST client (verified against CVAT Community 2.75.x).

Rules: credentials only from env/.env (CVAT_HOST + CVAT_TOKEN, or CVAT_USER/CVAT_PASSWORD for a
local sandbox); never log tokens; no DB access; write calls are only made by callers that
already passed an explicit ``--apply``.
"""
from __future__ import annotations

import io
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterable

import requests

from .config import REPO_ROOT


class CvatError(Exception):
    pass


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_credentials() -> dict[str, str | None]:
    env = {}
    # lowest priority first: sibling ../cvat/.env (course machine), repo .env, process env
    sib = _read_env_file(REPO_ROOT.parent / "cvat" / ".env")
    if sib:
        env.update({"CVAT_HOST": sib.get("CVAT_URL"), "CVAT_USER": sib.get("CVAT_ADMIN_USER"),
                    "CVAT_PASSWORD": sib.get("CVAT_ADMIN_PASSWORD")})
    env.update({k: v for k, v in _read_env_file(REPO_ROOT / ".env").items() if v})
    for k in ("CVAT_HOST", "CVAT_TOKEN", "CVAT_USER", "CVAT_PASSWORD"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    env.setdefault("CVAT_HOST", "http://localhost:8080")
    return env


class CvatClient:
    def __init__(self, host: str | None = None, token: str | None = None, user: str | None = None,
                 password: str | None = None, timeout: float = 60.0):
        creds = load_credentials()
        self.host = (host or creds.get("CVAT_HOST") or "").rstrip("/")
        self.timeout = timeout
        self.s = requests.Session()
        token = token or creds.get("CVAT_TOKEN")
        user = user or creds.get("CVAT_USER")
        password = password or creds.get("CVAT_PASSWORD")
        if token:
            # CVAT's older login tokens are 40 hex digits. Personal Access Tokens use Bearer.
            scheme = "Token" if re.fullmatch(r"[0-9a-fA-F]{40}", token) else "Bearer"
            self.s.headers["Authorization"] = f"{scheme} {token}"
        elif user and password:
            self.s.auth = (user, password)
        else:
            raise CvatError("no CVAT credentials: set CVAT_TOKEN (or CVAT_USER/CVAT_PASSWORD) in env or .env")

    # ------------------------------------------------------------------ low level
    def _req(self, method: str, path: str, *, retries: int = 2, **kw) -> requests.Response:
        url = path if path.startswith("http") else f"{self.host}{path}"
        kw.setdefault("timeout", self.timeout)
        last: Exception | None = None
        for attempt in range(retries + 1):
            try:
                r = self.s.request(method, url, **kw)
            except requests.RequestException as e:  # network: retry
                last = e
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code in (401, 403):
                raise CvatError(f"{method} {path}: permission denied ({r.status_code}) — check token/role")
            if r.status_code >= 500 and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise CvatError(f"{method} {path}: HTTP {r.status_code}: {r.text[:300]}")
            return r
        raise CvatError(f"{method} {path}: network error: {last}")

    def get(self, path: str, **kw) -> Any:
        return self._req("GET", path, **kw).json()

    def paged(self, path: str, **params) -> list[dict]:
        params.setdefault("page_size", 100)
        out, page = [], 1
        while True:
            d = self.get(path, params={**params, "page": page})
            out.extend(d["results"])
            if not d.get("next"):
                return out
            page += 1

    # ------------------------------------------------------------------ server
    def about(self) -> dict:
        return self.get("/api/server/about")

    def me(self) -> dict:
        return self.get("/api/users/self")

    def formats(self) -> dict:
        return self.get("/api/server/annotation/formats")

    # ------------------------------------------------------------------ projects / tasks
    def find_projects(self, name: str) -> list[dict]:
        return [p for p in self.paged("/api/projects", search=name) if p["name"] == name]

    def create_project(self, name: str, labels: list[dict]) -> dict:
        return self._req("POST", "/api/projects", json={"name": name, "labels": labels}).json()

    def project_labels(self, project_id: int) -> list[dict]:
        return self.paged("/api/labels", project_id=project_id)

    def task_labels(self, task_id: int) -> list[dict]:
        return self.paged("/api/labels", task_id=task_id)

    def find_tasks(self, name: str, project_id: int | None = None) -> list[dict]:
        params = {"search": name}
        if project_id:
            params["project_id"] = project_id
        return [t for t in self.paged("/api/tasks", **params) if t["name"] == name]

    def task(self, task_id: int) -> dict:
        return self.get(f"/api/tasks/{task_id}")

    def jobs(self, task_id: int) -> list[dict]:
        return self.paged("/api/jobs", task_id=task_id)

    def create_task(self, name: str, project_id: int, *, subset: str = "", segment_size: int | None = None) -> dict:
        body: dict[str, Any] = {"name": name, "project_id": project_id}
        if subset:
            body["subset"] = subset
        if segment_size:
            body["segment_size"] = segment_size
        return self._req("POST", "/api/tasks", json=body).json()

    def upload_data(self, task_id: int, files: Iterable[Path], *, image_quality: int = 95, sorting: str = "predefined",
                    wait: bool = True) -> dict:
        files = list(files)
        data = {"image_quality": str(image_quality), "use_cache": "true", "sorting_method": sorting}
        mp = []
        handles = []
        try:
            for i, f in enumerate(files):
                h = open(f, "rb")
                handles.append(h)
                mp.append((f"client_files[{i}]", (Path(f).name, h)))
            if sorting == "predefined":
                for i, f in enumerate(files):
                    data[f"upload_file_order[{i}]"] = Path(f).name
            r = self._req("POST", f"/api/tasks/{task_id}/data", data=data, files=mp, timeout=600)
        finally:
            for h in handles:
                h.close()
        rq = r.json().get("rq_id")
        if wait and rq:
            self.wait_request(rq)
        return self.task(task_id)

    def frame_bytes(self, task_id: int, number: int) -> bytes:
        return self._req("GET", f"/api/tasks/{task_id}/data", params={"type": "frame", "number": number, "quality": "original"}).content

    def task_meta(self, task_id: int) -> dict:
        return self.get(f"/api/tasks/{task_id}/data/meta")

    # ------------------------------------------------------------------ annotations
    def get_annotations(self, kind: str, obj_id: int) -> dict:
        return self.get(f"/api/{kind}/{obj_id}/annotations")

    def put_annotations(self, kind: str, obj_id: int, data: dict) -> dict:
        body = {"version": data.get("version", 0), "tags": data.get("tags", []), "shapes": data.get("shapes", []),
                "tracks": data.get("tracks", [])}
        return self._req("PUT", f"/api/{kind}/{obj_id}/annotations", json=body, timeout=300).json()

    def delete_annotations(self, kind: str, obj_id: int) -> None:
        self._req("DELETE", f"/api/{kind}/{obj_id}/annotations")

    # ------------------------------------------------------------------ async requests
    def wait_request(self, rq_id: str, timeout: float = 600) -> dict:
        t0 = time.time()
        while True:
            d = self.get(f"/api/requests/{rq_id}")
            st = d.get("status")
            if st == "finished":
                return d
            if st == "failed":
                raise CvatError(f"request {rq_id} failed: {d.get('message', '')[:500]}")
            if time.time() - t0 > timeout:
                raise CvatError(f"request {rq_id} timed out")
            time.sleep(1.0)

    def export_annotations(self, kind: str, obj_id: int, fmt: str, out_zip: Path) -> Path:
        """Annotations-only export (save_images=false) to a local zip."""
        r = self._req("POST", f"/api/{kind}/{obj_id}/dataset/export", params={"format": fmt, "save_images": "false"})
        rq = r.json()["rq_id"]
        d = self.wait_request(rq)
        url = d.get("result_url")
        if not url:
            raise CvatError(f"export {kind}/{obj_id} finished without result_url")
        blob = self._req("GET", url, timeout=300).content
        out_zip.parent.mkdir(parents=True, exist_ok=True)
        out_zip.write_bytes(blob)
        return out_zip

    def import_annotations(self, kind: str, obj_id: int, fmt: str, file: Path) -> None:
        with open(file, "rb") as h:
            r = self._req("POST", f"/api/{kind}/{obj_id}/annotations", params={"format": fmt},
                          files={"annotation_file": (Path(file).name, h)}, timeout=300)
        rq = r.json().get("rq_id")
        if rq:
            self.wait_request(rq)

    # ------------------------------------------------------------------ issues (bonus, read by default)
    def issues(self, job_id: int) -> list[dict]:
        return self.paged("/api/issues", job_id=job_id)


def job_url(host: str, task_id: int, job_id: int, frame: int | None = None) -> str:
    """UI URL format verified on CVAT 2.75 (``/tasks/<tid>/jobs/<jid>?frame=<n>``)."""
    base = f"{host.rstrip('/')}/tasks/{task_id}/jobs/{job_id}"
    return f"{base}?frame={frame}" if frame is not None else base
