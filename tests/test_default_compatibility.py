"""Pin ordinary default behavior to the 1.0.0 results, even in a standalone checkout.

即使没有旧版目录，也用 1.0.0 的分组摘要检查默认回放、报告和逐步计分。
"""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT.parent / "1.0.0"
PROBE = ROOT / "tests" / "_default_probe.py"
FOLLOWUP_BASELINE = "6bff9b8735494c44d1cd840e968f084406e4aeec304252349d40d24211e6283c"

# After changing the corpus, run python -B tests/test_default_compatibility.py
# against a trusted sibling 1.0.0 checkout and review the printed replacement.
# 样本更新后只从可信的同级 1.0.0 目录重新生成摘要，核对变化后手动替换。
BASELINE = {
    "replay ABCD": "4f23da0e1d0dec712e4e592b4f262b79c3fcfc7272587c12764c269b81602539",
    "report ABCD": "c00d2811135b9c1cbe819efd12f0ca4c3ac26ddf866c63869ee6ecabd9728274",
    "replay AABD": "ed5da72ec225c6865c579eec8fa3600049c4d1dc9baf04bc5bed93a77e04def2",
    "report AABD": "6fc4eb35282f8a07e4ba09b47fb608d202baf4eeff3d871e8ffa5c115c004e3f",
    "replay ACD/BD": "ae809541e88d6a0dbee6a6799a5802483b0cfeca190aaca6bdb4923651ce2cbb",
    "report ACD/BD": "9c734534c5c6041272ccb9ef12095e5ff5410f49ce219f9888bebe4b9c5e14d2",
    "replay AAB/DC": "6e356f1bc0e5073498bc363314a6d137f72003ef72952a6a0890d1f956601d69",
    "report AAB/DC": "f36efae8cea9a16189f26597c098a7b1f65594481608ea3547c19680684415c4",
    "replay AB/CA/BDD": "0606104bd5c63e05778b49b774d884195cec4ad0809b061e151904770e917d44",
    "report AB/CA/BDD": "90a8f28ee3378d7064a9b1f41a4087bba2c12a7cd63e646e31d14a13f6fe94e9",
    "steps ABC": "67bfdfa4022232ca2fe1ea9f88f691dae4b957b7ba4b7c43bd3ecd1b23051dfd",
    "steps AAB": "7c35b2416c227fc37c6b5c3b3615f8c3f0b1db1684b8c6f816b6d0c67ebd8153",
    "steps ABC/BD": "07384e4e31cca82749d677aa961be03d1256e6420747ac7f0a825f4a95e70bd8",
    "steps AB/CA": "1f99ed477a48aaa4ae351642a22789ddd03d661dd89fa7dbc8b5f5e3cdab8d6d",
}


def _sample(root, version):
    command = [sys.executable, "-B", str(PROBE), version]
    return json.loads(subprocess.check_output(command, cwd=root))


def _checksum(cases):
    return sha256("".join(cases).encode()).hexdigest()


def _followup_checksum(rows):
    return sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


@pytest.fixture(scope="module")
def releases():
    import pivotbench

    assert Path(pivotbench.__file__).resolve() == ROOT / "pivotbench" / "__init__.py"
    assert pivotbench.__version__ != "1.0.0"
    current = _sample(ROOT, pivotbench.__version__)
    assert current["common"].keys() == BASELINE.keys()
    reference = _sample(REFERENCE, "1.0.0") if (REFERENCE / "pivotbench" / "__init__.py").is_file() else None
    return current, reference


@pytest.mark.parametrize("group", BASELINE)
def test_ordinary_defaults(releases, group):
    current, reference = releases
    cases = current["common"][group]
    assert len(cases) == {"replay": 841, "report": 12, "steps": 192}[group.split()[0]]
    if reference is not None:
        # Report the first differing case index within this group.
        assert cases == reference["common"][group]
    assert _checksum(cases) == BASELINE[group]


def test_pathless_defaults_and_intentional_payment_corrections(releases):
    current, reference = releases
    result = current["pathless"]
    assert len(result["ordinary"]) == 64
    assert result["raw"] == result["imported"] == result["unrelated"] == [2, 0]
    assert result["targets"] == [2, 2, 2, 0]
    assert result["separator"] == [2, 7]
    if reference is not None:
        old = reference["pathless"]
        assert result["ordinary"] == old["ordinary"]
        assert old["raw"] == [2, 0] and old["imported"] == [2, 2]
        assert old["unrelated"] == [0, 0]
        assert old["targets"] == [2, 0, 2, 2]
        assert old["separator"] == [2, 0]


def test_same_step_followups_are_scored_separately_from_legacy_defaults(releases):
    current, reference = releases
    # The probe checks every followup against the same records with the primary last.
    # 逐例确认新版本的结算与记录顺序一致，再统计和旧版本的差异。
    assert len(current["followups"]) == 512
    # 1.0.0 settled only the prefix ending with the primary. Pin those outcomes
    # so the same 206 differences are checked even on a standalone checkout.
    # 旧版只结算到主记录。固定这一前缀的摘要，单目录也可核对全部差异。
    old = current["prefixes"]
    assert _followup_checksum(old) == FOLLOWUP_BASELINE
    if reference is not None:
        assert old == reference["followups"]
    pairs = zip(current["followups"], old, strict=True)
    assert sum(new != prior for new, prior in pairs) == 206


if __name__ == "__main__":
    legacy = _sample(REFERENCE, "1.0.0")
    print(json.dumps({name: _checksum(rows) for name, rows in legacy["common"].items()}, indent=4))
    print("FOLLOWUP_BASELINE =", _followup_checksum(legacy["followups"]))
