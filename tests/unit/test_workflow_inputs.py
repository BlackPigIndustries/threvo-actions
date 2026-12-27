"""Check CI dependencies and the boundaries of the documentation and release jobs."""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


@pytest.mark.parametrize("filename", ["ci.yml", "docs.yml"])
def test_workflows_require_immutable_action_revisions(filename: str) -> None:
    workflow = (WORKFLOWS / filename).read_text()
    uses = re.findall(r"^\s*(?:-\s+)?uses:\s+(\S+)", workflow, re.MULTILINE)
    assert uses
    for action in uses:
        if action.startswith("docker://"):
            assert re.fullmatch(r"docker://ghcr\.io/gitleaks/gitleaks@sha256:[0-9a-f]{64}", action)
        else:
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action)


def test_history_scan_uses_the_pinned_image_and_full_checkout() -> None:
    scan = (WORKFLOWS / "ci.yml").read_text().split("\n  secrets:\n", 1)[1]
    assert re.search(r"uses: docker://ghcr\.io/gitleaks/gitleaks@sha256:[0-9a-f]{64}\b", scan)
    assert "          fetch-depth: 0" in scan.splitlines()
    assert "          args: git /github/workspace --no-banner --redact" in scan.splitlines()


def test_skill_validation_uses_the_locked_tool_only() -> None:
    quality = (WORKFLOWS / "ci.yml").read_text().split("\n  test:\n", 1)[0]
    assert "uvx" not in quality
    assert (
        "      - run: uv run --locked --isolated --only-group skill-check "
        "agentskills validate .agents/skills/threvo-actions"
    ) in quality.splitlines()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    (tool,) = (package for package in lock["package"] if package["name"] == "skills-ref")
    assert project["dependency-groups"]["skill-check"] == [f"skills-ref=={tool['version']}"]
    assert tool["wheels"]
    for artifact in [tool["sdist"], *tool["wheels"]]:
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", artifact["hash"])


def test_only_the_pages_deployment_can_write() -> None:
    docs = (WORKFLOWS / "docs.yml").read_text()
    header, jobs = docs.split("\n  build:\n", 1)
    build, deploy = jobs.split("\n  deploy:\n", 1)
    assert "permissions: {}" in header.splitlines()
    assert docs.count("permissions:") == 3
    assert "    permissions:\n      contents: read\n      pages: read\n" in build
    assert ": write" not in build
    assert "    permissions:\n      pages: write\n      id-token: write\n" in deploy
    assert "    needs: build" in deploy.splitlines()


def test_release_candidate_does_not_share_dependency_caches() -> None:
    release = (WORKFLOWS / "release.yml").read_text()
    candidate = release.split("\n  build-candidate:\n", 1)[1].split("\n  qualify-artifacts:", 1)[0]
    assert "actions/cache" not in candidate
    assert "enable-cache: true" not in candidate
    assert re.search(
        r"uses: astral-sh/setup-uv@[a-f0-9]{40}.*\n"
        r"        with:\n"
        r"          enable-cache: false\n"
        r"          cache-local-path: \$\{\{ runner\.temp \}\}/release-build-uv\n",
        candidate,
    )
    assert not re.search(r"^\s+cache:", candidate, re.MULTILINE)
