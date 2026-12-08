"""Interface tests for bonus extensions (algorithms are NOT provided; hidden fixtures stay with the instructor)."""
from dms_lab.report import Issue
from dms_lab.student_extensions import Extension, ExtensionContext


class Dummy:
    name = "dummy"
    rule_ids = ("X_DUMMY",)

    def run(self, ctx):
        return [Issue("X_DUMMY", "review", clip_id="c1")]


def test_protocol_shape():
    assert isinstance(Dummy(), Extension)


def test_ear_mapping_in_schema():
    from helpers import CFG
    ear = CFG.skeleton_raw["ear"]
    assert ear["left"] == {"corners": [14, 18], "pairs": [[15, 21], [17, 19]]}
    assert ear["right"] == {"corners": [22, 26], "pairs": [[23, 29], [25, 27]]}


def test_mirror_map_is_bijection():
    from helpers import CFG
    pairs = CFG.skeleton_raw["mirror_pairs"]
    fixed = CFG.skeleton_raw["mirror_fixed"]
    ids = [i for p in pairs for i in p] + fixed
    assert sorted(ids) == list(range(50))
