from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tomllib
from importlib import import_module
from pathlib import Path

import pytest
from scripts.verify_release import (
    _assert_no_private_context,
    _publication_source_paths,
    record_candidate,
    verify_candidate,
    verify_metadata,
)

import threvo_actions
import threvo_actions.experimental as experimental

ROOT = Path(__file__).parents[2]


def _workflow_run_bodies(workflow: str) -> tuple[str, ...]:
    lines = workflow.splitlines()
    bodies: list[str] = []
    for index, line in enumerate(lines):
        match = re.match(r"^(?P<indent>\s*)(?:-\s+)?run:\s*(?P<inline>.*)$", line)
        if match is None:
            continue
        indent = len(match.group("indent"))
        body = [match.group("inline")]
        for following in lines[index + 1 :]:
            following_indent = len(following) - len(following.lstrip())
            if following.strip() and following_indent <= indent:
                break
            body.append(following)
        bodies.append("\n".join(body))
    return tuple(bodies)


def test_release_metadata_is_consistent() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    skill = (ROOT / ".agents/skills/threvo-actions/SKILL.md").read_text()
    changelog = (ROOT / "CHANGELOG.md").read_text()

    assert project["version"] == threvo_actions.__version__
    assert f'version: "{threvo_actions.__version__}"' in skill
    assert f"## [{threvo_actions.__version__}] - " in changelog
    assert (ROOT / f"docs/releases/{threvo_actions.__version__}.md").is_file()


def test_experimental_authoring_surface_stays_namespaced() -> None:
    expected = {
        "ActionApplication",
        "ActionApplicationError",
        "ActionComponents",
        "ActionEvidenceBundle",
        "ActionInspection",
        "ActionIssueCode",
        "ActionOwnershipInspection",
        "ActionRecipe",
        "ActionSettingsInspection",
        "ActionSpec",
        "BoundaryModelInspection",
        "BoundAction",
        "DependencyScopeFactory",
        "EvidenceValidationReport",
        "RegisteredAction",
        "RecoveryAuthorizationPort",
        "RecoveryActionGroup",
        "RecoveryContext",
        "RecoveryLeaseSchedule",
        "RecoveryWorker",
        "RecoveryWorkerDisposition",
        "RecoveryWorkerResult",
        "LifecycleDisposition",
        "LifecycleCategory",
        "classify_lifecycle",
        "render_evidence_html",
        "validate_evidence_bundle",
    }

    assert set(experimental.__all__) == expected
    assert expected.isdisjoint(threvo_actions.__all__)


def test_experimental_compatibility_window_is_explicit() -> None:
    versioning = (ROOT / "docs/versioning.md").read_text()

    for requirement in (
        "threvo_actions.experimental",
        "120 days",
        "support",
        "revision",
        "retirement",
        "stable promotion",
    ):
        assert requirement in versioning


def test_release_builds_one_reviewed_candidate_and_promotes_same_bytes() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "workflow_dispatch:" in workflow
    assert 'tags: ["v[0-9]+.[0-9]+.[0-9]+"]' not in workflow
    assert workflow.count("uv build") == 1
    assert "CANDIDATE.json" in workflow
    assert "candidate-source-commit" in workflow
    assert "getWorkflowRun" in workflow
    assert "Candidate qualification did not pass" in workflow
    assert "name: release-review" in workflow
    assert "must point to the candidate source commit" in workflow
    assert "sha256sum --check --strict" in workflow
    assert 'expected_promotion_gate="Promotion gate: **passed**;' in workflow
    assert 'release=$RELEASE_TAG; candidate_source=$SOURCE_COMMIT"' in workflow
    assert 'grep -Fxc -- "$expected_promotion_gate" adoption-evidence.md' in workflow
    assert "release-distributions" in workflow
    assert "Require immutable release tag ruleset" in workflow
    assert "Revalidate the signed tag immediately before GitHub release" in workflow
    assert workflow.count("github.rest.git.getRef") == 4
    assert workflow.index(
        "Revalidate the signed tag immediately before GitHub release"
    ) < workflow.index("gh release create")


@pytest.mark.parametrize(
    ("name", "prerequisite"),
    [
        ("review-promotion", "validate-promotion-ref"),
        ("publish-testpypi", "review-promotion"),
        ("verify-testpypi", "publish-testpypi"),
        ("publish-pypi", "verify-testpypi"),
        ("verify-pypi", "publish-pypi"),
    ],
)
def test_promotion_jobs_require_main_and_the_successful_previous_job(
    name: str, prerequisite: str
) -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    body = workflow.split(f"\n  {name}:\n", 1)[1]
    job = re.split(r"^  [\w-]+:", body, maxsplit=1, flags=re.MULTILINE)[0].splitlines()
    assert "    if: inputs.operation == 'promote' && github.ref == 'refs/heads/main'" in job
    assert f"    needs: {prerequisite}" in job


@pytest.mark.parametrize(
    ("ref", "protected", "allowed"),
    [
        ("refs/heads/main", "true", True),
        ("refs/heads/main", "false", False),
        ("refs/heads/MAIN", "true", False),
        ("refs/heads/develop", "true", False),
        ("refs/tags/main", "true", False),
        ("refs/tags/v1.0.0", "true", False),
    ],
)
def test_promotion_ref_check_runs_before_release_access(
    ref: str, protected: str, allowed: bool
) -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    jobs = workflow.split("\n  validate-promotion-ref:\n", 1)[1]
    body = jobs.split("\n  review-promotion:", 1)[0]
    assert "    permissions: {}" in body.splitlines()
    assert "    environment:" not in body
    (block,) = _workflow_run_bodies(body)
    marker, guard = block.split("\n", 1)
    assert marker == "|"
    assert [line.strip() for line in guard.splitlines() if line.strip()] == [
        'test "$GITHUB_REF" = "refs/heads/main"',
        'test "$GITHUB_REF_PROTECTED" = "true"',
    ]
    bash = shutil.which("bash")
    assert bash is not None
    result = subprocess.run(  # noqa: S603 -- only the two literal checks above, in an isolated env.
        [bash, "-e", "-c", guard],
        env={"GITHUB_REF": ref, "GITHUB_REF_PROTECTED": protected},
        check=False,
    )
    assert (result.returncode == 0) is allowed


def test_release_behaviorally_qualifies_the_installed_aws_kms_extra() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "scripts/smoke_aws_kms_artifact.py" in workflow
    assert 'if test "$PROFILE" = "aws-kms" || test "$PROFILE" = "all"' in workflow


def test_release_behaviorally_qualifies_the_installed_local_kek_extra() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "scripts/smoke_local_kek_artifact.py" in workflow
    assert 'if test "$PROFILE" = "local-kek" || test "$PROFILE" = "all"' in workflow
    assert 'local-kek) profile_extras="[local-kek]"' in workflow


def test_github_release_uses_the_requested_versions_release_record() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert 'RELEASE_VERSION="${RELEASE_TAG#v}"' in workflow
    assert 'git show "origin/main:docs/releases/$RELEASE_VERSION.md"' in workflow
    assert "git show origin/main:docs/releases/0.1.4.md" not in workflow


def test_release_014_owner_waiver_is_explicit_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    waiver_marker = (
        "Promotion gate: **waived**; release=v0.1.4; "
        "candidate_source=89dd16f48b0f5ac6a4bea0fed2821286fa70810e; "
        "authority=repository-owner"
    )
    assert waiver_marker in adoption_record
    assert 'test "$RELEASE_TAG" = "v0.1.4"' in workflow
    assert 'test "$SOURCE_COMMIT" = "89dd16f48b0f5ac6a4bea0fed2821286fa70810e"' in workflow
    assert 'expected_waiver_gate="Promotion gate: **waived**;' in workflow
    assert 'grep -Fxc -- "$expected_waiver_gate" adoption-evidence.md' in workflow
    assert "adoption_waiver:" not in workflow


def test_release_015_adoption_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.1.5"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.1.5 adoption-gate bypass." in workflow
    assert "release=v0.1.5" not in adoption_record


def test_release_016_adoption_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.1.6"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.1.6 adoption-gate bypass." in workflow
    assert "release=v0.1.6" not in adoption_record
    # The v0.1.5 bypass stays bound to its own tag rather than widening.
    assert 'test "$RELEASE_TAG" = "v0.1.5"' in workflow


def test_adoption_bypasses_are_bound_to_exact_tags_not_a_version_range() -> None:
    """Each bypass names one immutable tag. A prefix or wildcard match would
    silently carry the exception into every later release."""
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    bypass_tags = re.findall(r'test "\$RELEASE_TAG" = "(v[0-9]+\.[0-9]+\.[0-9]+)"', workflow)
    assert sorted(bypass_tags) == [
        "v0.1.4",
        "v0.1.5",
        "v0.1.6",
        "v0.2.0",
        "v0.3.0",
        "v0.3.1",
        "v0.3.2",
        "v0.4.0",
        "v0.4.1",
        "v0.4.2",
        "v0.4.3",
        "v0.5.0",
        "v0.6.0",
        "v0.6.1",
        "v0.6.2",
        "v0.6.3",
    ]


def test_release_050_pilot_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert 'test "$RELEASE_TAG" = "v0.5.0"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "one-time v0.5.0 Threvo-pilot release bypass" in workflow
    assert "release=v0.5.0" not in adoption_record


def test_release_060_pilot_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert 'test "$RELEASE_TAG" = "v0.6.0"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "one-time v0.6.0 pilot-consolidation release bypass" in workflow
    assert "release=v0.6.0" not in adoption_record


def test_release_061_corrective_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert 'test "$RELEASE_TAG" = "v0.6.1"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "one-time v0.6.1 corrective-release bypass" in workflow
    assert "release=v0.6.1" not in adoption_record


def test_release_062_corrective_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert 'test "$RELEASE_TAG" = "v0.6.2"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "one-time v0.6.2 corrective-release bypass" in workflow
    assert "release=v0.6.2" not in adoption_record


def test_release_063_corrective_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert 'test "$RELEASE_TAG" = "v0.6.3"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "one-time v0.6.3 corrective-release bypass" in workflow
    assert "release=v0.6.3" not in adoption_record


def test_release_030_adoption_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.3.0"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.3.0 adoption-gate bypass." in workflow
    assert "release=v0.3.0" not in adoption_record


def test_release_031_adoption_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.3.1"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.3.1 adoption-gate bypass." in workflow
    assert "release=v0.3.1" not in adoption_record


def test_release_032_adoption_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.3.2"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.3.2 adoption-gate bypass." in workflow
    assert "release=v0.3.2" not in adoption_record


def test_release_040_adoption_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.4.0"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.4.0 adoption-gate bypass." in workflow
    assert "release=v0.4.0" not in adoption_record


def test_release_041_corrective_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.4.1"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.4.1 corrective-release bypass." in workflow
    assert "release=v0.4.1" not in adoption_record


def test_release_042_corrective_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.4.2"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.4.2 corrective-release bypass." in workflow
    assert "release=v0.4.2" not in adoption_record


def test_release_043_documentation_bypass_is_explicit_default_off_and_not_reusable() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    adoption_record = (ROOT / "docs/testing/gradual-reveal-adoption.md").read_text()

    assert "skip_adoption_gate:" in workflow
    assert "default: false" in workflow
    assert 'test "$RELEASE_TAG" = "v0.4.3"' in workflow
    assert 'test "$SKIP_ADOPTION_GATE" = "true"' in workflow
    assert "Using the repository owner's one-time v0.4.3 documentation-release bypass." in workflow
    assert "release=v0.4.3" not in adoption_record


def test_contributor_release_order_matches_manual_candidate_promotion() -> None:
    contributing = (ROOT / "CONTRIBUTING.md").read_text()

    assert "`operation=candidate`" in contributing
    assert re.search(
        r"only\s+after the candidate qualification succeeds",
        contributing,
    )
    assert "`operation=promote`" in contributing
    assert "candidate workflow run ID" in contributing
    assert "adoption-record digest" in contributing


def test_release_record_does_not_overclaim_ledger_chain_verification() -> None:
    release_record = (ROOT / "docs/releases/0.1.4.md").read_text()

    assert "current hash-linked adoption record" not in release_record
    assert re.search(
        r"does not parse or recompute the internal\s+entry-digest chain",
        release_record,
    )


def test_release_dispatch_values_never_enter_shell_source() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "${{ inputs.release_tag }}" not in "\n".join(_workflow_run_bodies(workflow))
    assert workflow.count("^v[0-9]+\\.[0-9]+\\.[0-9]+$") == 2


@pytest.mark.parametrize(
    "release_tag",
    (
        "v0.1.4$(touch injected)",
        "v0.1.4`touch injected`",
        'v0.1.4"; touch injected; echo "',
        "v0.1.4\ninvalid",
    ),
)
def test_release_verifier_rejects_tag_shell_metacharacters(release_tag: str) -> None:
    with pytest.raises(ValueError, match="tag does not match package version"):
        verify_metadata(expected_tag=release_tag)


def test_candidate_record_rejects_changed_package_bytes(tmp_path: Path) -> None:
    release = tmp_path / "release"
    packages = release / "packages"
    packages.mkdir(parents=True)
    wheel = packages / f"threvo_actions-{threvo_actions.__version__}-py3-none-any.whl"
    source = packages / f"threvo_actions-{threvo_actions.__version__}.tar.gz"
    wheel.write_bytes(b"wheel")
    source.write_bytes(b"source")
    (release / "SHA256SUMS").write_text(
        f"{hashlib.sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}\n"
        f"{hashlib.sha256(source.read_bytes()).hexdigest()}  {source.name}\n"
    )
    commit = "a" * 40
    tag = f"v{threvo_actions.__version__}"

    record_candidate(release, source_commit=commit, release_tag=tag)
    verify_candidate(release, source_commit=commit, release_tag=tag)

    wheel.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest differs"):
        verify_candidate(release, source_commit=commit, release_tag=tag)


def test_candidate_record_requires_one_wheel_and_one_source_distribution(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    packages = release / "packages"
    packages.mkdir(parents=True)
    first = packages / f"threvo_actions-{threvo_actions.__version__}-py3-none-any.whl"
    second = packages / f"threvo_actions-{threvo_actions.__version__}-second-py3-none-any.whl"
    first.write_bytes(b"first wheel")
    second.write_bytes(b"second wheel")
    (release / "SHA256SUMS").write_text(
        f"{hashlib.sha256(first.read_bytes()).hexdigest()}  {first.name}\n"
        f"{hashlib.sha256(second.read_bytes()).hexdigest()}  {second.name}\n"
    )

    tag = f"v{threvo_actions.__version__}"
    with pytest.raises(ValueError, match="one wheel and one source distribution"):
        record_candidate(release, source_commit="a" * 40, release_tag=tag)


def test_release_requires_tag_commit_to_already_be_on_main() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()

    assert "git fetch --no-tags origin main:refs/remotes/origin/main" in workflow
    assert 'git merge-base --is-ancestor "$GITHUB_SHA" origin/main' in workflow
    assert "Release tags must point to a commit already contained in main." in workflow


def test_release_actions_are_pinned_to_immutable_commits() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    action_references = re.findall(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)", workflow, re.MULTILINE)

    assert action_references
    for reference in action_references:
        action, separator, revision = reference.partition("@")
        assert separator == "@", reference
        assert "/" in action, reference
        assert re.fullmatch(r"[0-9a-f]{40}", revision), reference


def test_release_verifier_rejects_private_context_fingerprints() -> None:
    normalized_marker = b"syntheticprivatehostmarker"
    fingerprints = {
        len(normalized_marker): frozenset({hashlib.sha256(normalized_marker).hexdigest()})
    }

    variants = (
        b"synthetic private host marker",
        b"SYNTHETIC_private-host-marker",
        b"synthetic<!-- hidden -->private\nhost marker",
        b"synthetic&#x70;rivate host marker",
    )
    for variant in variants:
        with pytest.raises(ValueError, match="private host-application context"):
            _assert_no_private_context([variant], fingerprints=fingerprints)


def test_release_verifier_accepts_public_developer_content() -> None:
    normalized_marker = b"syntheticprivatehostmarker"
    fingerprints = {
        len(normalized_marker): frozenset({hashlib.sha256(normalized_marker).hexdigest()})
    }

    _assert_no_private_context(
        [b"Framework-neutral financial action documentation."],
        fingerprints=fingerprints,
    )


def test_publication_source_scan_covers_every_tracked_file() -> None:
    git = shutil.which("git")
    assert git is not None
    tracked = (
        subprocess.run(  # noqa: S603 -- fixed git command against the repository root.
            [git, "ls-files", "-z"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .split("\0")
    )

    scanned = {path.relative_to(ROOT).as_posix() for path in _publication_source_paths()}
    tracked_files = {relative for relative in tracked if relative and (ROOT / relative).is_file()}

    assert tracked_files <= scanned


def test_0_1_public_root_contract_is_frozen() -> None:
    expected = {
        "Action",
        "ActionConfigurationError",
        "ActionDefinition",
        "ActionNotRegisteredError",
        "ActionOperationResult",
        "ActionRegistry",
        "ActionRecoveryView",
        "ActionRuntime",
        "ActionStore",
        "ActionType",
        "AnyApproval",
        "ApprovalReasonCode",
        "AuthoritativeTarget",
        "AuthorityBinding",
        "AuthorityDecision",
        "AuthorityEvaluation",
        "AuthorityEvaluatorPort",
        "AuthorityEvidence",
        "AuthorityReceipt",
        "AuthorityReceiptStatus",
        "AuthorityValidationFailure",
        "AuthorityValidationResult",
        "AuthorizationDeniedError",
        "AuthorizationPort",
        "AuthorizationResult",
        "CanonicalizationError",
        "Clock",
        "CommitmentProvider",
        "CommitmentProviderPort",
        "ConfirmingAuthority",
        "DecisionContext",
        "DefinitionConformanceError",
        "DefinitionTypeMismatchError",
        "DuplicateActionError",
        "EffectClaimResult",
        "EffectKind",
        "EventSink",
        "EvidenceConsumer",
        "ExecutionContext",
        "ExecutionReceipt",
        "ExecutionReceiptStatus",
        "ExecutionResult",
        "ExecutionStatus",
        "ExternalReference",
        "GovernedExecutor",
        "GovernedExecutorPort",
        "IdentifierProvider",
        "InvalidActionResultError",
        "InvalidAuthorityEvidenceError",
        "ItemOutcome",
        "ItemOutcomeStatus",
        "KeyedCommitment",
        "LifecycleStatus",
        "MOfNApprovals",
        "MemoryActionStore",
        "Money",
        "NoopEventSink",
        "OperationOutcome",
        "Participant",
        "PreparationContext",
        "PreparationPort",
        "PreparedAction",
        "ProposalAlreadyExistsError",
        "ProposalNotFoundError",
        "ProposalPersistenceOutcomeUnknownError",
        "ProposalBoundCommitmentProvider",
        "ProposalBoundProtectionCodec",
        "ProposalIdentity",
        "ProposalReceipt",
        "ProposalReceiptStatus",
        "ProposalView",
        "ProposingAgent",
        "ProtectedPayload",
        "ProtectionCodec",
        "ProtectionCodecPort",
        "ReadContext",
        "Receipt",
        "RecoveryOperator",
        "RecoveryReceipt",
        "RecoveryReceiptStatus",
        "RequestingPrincipal",
        "ResolvedState",
        "RetentionPort",
        "RetentionStore",
        "RetentionStoreUnavailableError",
        "RuntimeAttributionError",
        "RuntimeEvent",
        "RuntimeEventType",
        "RuntimeReasonCode",
        "SingleApproval",
        "StateResolverPort",
        "StoreInvariantError",
        "StoredProposal",
        "SystemClock",
        "UuidIdentifiers",
        "VerificationReceipt",
        "VerificationReceiptStatus",
        "VerificationResult",
        "VerificationStatus",
        "VerifierPort",
        "assert_definition_conforms",
        "authority_evidence_matches_binding",
        "canonicalize_v1",
        "commitment_payload_v1",
        "resolve_runtime_revision",
        "validate_authority_evidence",
        "validate_proposal_create",
        "validate_proposal_update",
    }

    assert set(threvo_actions.__all__) == expected
    assert all(hasattr(threvo_actions, name) for name in expected)


def test_0_1_documented_adapter_contracts_remain_importable() -> None:
    documented = {
        "threvo_actions.testing": {
            "EphemeralProtection",
            "FixedClock",
            "RecordingEventSink",
            "SequentialIdentifiers",
        },
        "threvo_actions.migrations": {
            "check_postgres_readiness",
            "ConnectionSource",
            "InvalidSchemaNameError",
            "MigrationStateError",
            "MigrationStatus",
            "PostgresMigrationSQL",
            "inspect_postgres",
            "migrate_postgres",
            "plan_postgres_migrations",
            "postgres_migration_compatibility",
            "quote_schema_name",
            "render_postgres_grants",
            "render_postgres_migration_script",
        },
        "threvo_actions.migration_compatibility": {
            "MigrationCompatibility",
            "MigrationPhase",
            "migrations_requiring_writer_quiescence",
        },
        "threvo_actions.mysql_migrations": {
            "check_mysql_readiness",
            "MySQLConnectionSource",
            "MySQLMigrationStateError",
            "MySQLMigrationStatus",
            "inspect_mysql",
            "migrate_mysql",
            "mysql_migration_compatibility",
            "render_mysql_grants",
        },
        "threvo_actions.sqlite_migrations": {
            "SQLiteMigrationStateError",
            "SQLiteMigrationStatus",
            "inspect_sqlite",
            "migrate_sqlite",
            "sqlite_migration_compatibility",
        },
        "threvo_actions.readiness": {
            "DatabaseAccessLane",
            "DatabaseAdapter",
            "DatabaseReadiness",
        },
        "threvo_actions.store_security": {
            "MYSQL_STORE_SECURITY_PROFILE",
            "POSTGRESQL_STORE_SECURITY_PROFILE",
            "SQLITE_STORE_SECURITY_PROFILE",
            "StorePrivilegeBoundary",
            "StoreGuarantee",
            "StoreGuaranteeEnforcement",
            "StoreGuaranteeLevel",
            "StoreSecurityProfile",
            "StoreSupportTier",
            "StoreWriterTopology",
            "official_store_security_profiles",
        },
        "threvo_actions.stores.postgres": {
            "ConnectionSource",
            "PostgresActionStore",
            "PostgresRetentionStore",
            "StoredDataCorruptionError",
        },
        "threvo_actions.stores.mysql": {
            "MySQLActionStore",
            "MySQLAdapterLimitError",
            "MySQLConnectionSource",
            "MySQLRetentionStore",
            "MySQLStoredDataCorruptionError",
        },
        "threvo_actions.stores.sqlite": {
            "SQLiteActionStore",
            "SQLiteRetentionStore",
            "SQLiteStoredDataCorruptionError",
        },
    }

    for module_name, names in documented.items():
        module = import_module(module_name)
        assert all(hasattr(module, name) for name in names)


def test_release_manifest_covers_the_stripe_package() -> None:
    from scripts.verify_release import REQUIRED_PACKAGE_FILES, REQUIRED_SDIST_FILES

    stripe_sources = {
        str(path.relative_to(ROOT / "src"))
        for path in (ROOT / "src/threvo_actions/integrations/stripe").glob("*.py")
    }
    assert stripe_sources <= REQUIRED_PACKAGE_FILES
    assert "threvo_actions/integrations/stripe.py" not in REQUIRED_PACKAGE_FILES
    for example in ("stripe_actions", "stripe_billing"):
        assert f"examples/{example}/demo.py" in REQUIRED_SDIST_FILES
        assert f"examples/{example}/agent.py" in REQUIRED_SDIST_FILES


def test_installed_stripe_qualification_includes_all_reference_examples() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    stripe_job = workflow.split("  qualify-stripe:\n", 1)[1].split("  qualify-pydantic:\n", 1)[0]
    for example in ("stripe_host", "stripe_refunds", "stripe_actions", "stripe_billing"):
        assert f'cp -R examples/{example} "$consumer_root/examples/{example}"' in stripe_job
