"""Offline checks that the CI workflow stays aligned with versions.yaml."""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
VERSIONS = ROOT / "versions.yaml"


def _expected_tf_version(required_version: str) -> str:
    return re.sub(r"^~>\s*", "~", required_version.strip())


def _check_ci(wf: dict, versions: dict) -> None:
    steps = wf["jobs"]["terraform"]["steps"]

    setup_tf = [
        s for s in steps if s.get("uses", "").startswith("hashicorp/setup-terraform@")
    ]
    assert len(setup_tf) == 1, "expected one hashicorp/setup-terraform step"
    actual_tf = str(setup_tf[0].get("with", {}).get("terraform_version", ""))
    expected_tf = _expected_tf_version(versions["terraform"]["required_version"])
    assert actual_tf == expected_tf, (
        f"terraform_version {actual_tf!r} != {expected_tf!r}"
    )

    runs = "\n".join(s.get("run", "") for s in steps)
    joined = re.sub(r"\\\s*\n\s*", " ", runs)
    conftest_image = versions["policy"]["conftest_image"]
    assert conftest_image in runs, f"missing pinned image {conftest_image}"
    assert ":latest" not in runs, "unpinned :latest image found in CI"
    assert re.search(
        rf"{re.escape(conftest_image)}\s+test --parser hcl2\b.*-p policy/azure\b.*terraform/modules/data-landing-zone-azure/\*\.tf",
        joined,
    ), "missing pinned Conftest test command"
    assert re.search(
        rf"{re.escape(conftest_image)}\s+verify -p policy/azure\b",
        joined,
    ), "missing pinned Conftest verify command"


def test_ci_matches_versions_and_runs_policy_checks():
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    versions = yaml.safe_load(VERSIONS.read_text(encoding="utf-8"))
    _check_ci(wf, versions)


@pytest.mark.parametrize(
    ("transform", "expected_error"),
    [
        (
            lambda text, img, tf: text.replace(img, "openpolicyagent/conftest:latest"),
            "missing pinned image",
        ),
        (
            lambda text, img, tf: text.replace(img, "openpolicyagent/conftest:latest", 1),
            "unpinned :latest",
        ),
        (
            lambda text, img, tf: re.sub(r"verify -p policy/azure", "", text),
            "missing pinned Conftest verify command",
        ),
        (
            lambda text, img, tf: re.sub(r"test --parser hcl2[^\n]*", "", text),
            "missing pinned Conftest test command",
        ),
        (
            lambda text, img, tf: text.replace(f'"{tf}"', '"~0.0.0"'),
            "terraform_version",
        ),
    ],
    ids=[
        "conftest_latest_all",
        "conftest_latest_one",
        "missing_verify",
        "missing_hcl2_test",
        "terraform_version_drift",
    ],
)
def test_ci_check_rejects_drift(transform, expected_error):
    raw = WORKFLOW.read_text(encoding="utf-8")
    versions = yaml.safe_load(VERSIONS.read_text(encoding="utf-8"))
    conftest_image = versions["policy"]["conftest_image"]
    expected_tf = _expected_tf_version(versions["terraform"]["required_version"])
    mutated = transform(raw, conftest_image, expected_tf)
    assert mutated != raw
    wf = yaml.safe_load(mutated)
    with pytest.raises(AssertionError, match=expected_error):
        _check_ci(wf, versions)
