import json

import pytest

from helpers import CFG
from dms_lab.base_checks import run_checks
from dms_lab.config import REPO_ROOT
from dms_lab.normalize import run_normalize

FX = REPO_ROOT / "fixtures" / "public"


@pytest.mark.parametrize("sub", ["clean", "corrupt"])
def test_public_fixture_expected(tmp_path, sub):
    run_normalize(FX / sub, tmp_path, CFG, manifest_dir=FX / "manifest")
    issues, _ = run_checks(tmp_path, CFG)
    exp = json.loads((FX / "expected.json").read_text())[sub]
    assert sorted(i.issue_id for i in issues) == sorted(e["issue_id"] for e in exp)
