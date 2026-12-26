# Contributing

`threvo-actions` has a supported exact `0.6.0` Python API and experimental
interoperability surfaces. Start discussion before changing either boundary or
adding a production dependency. Changes to the supported surface follow
`docs/versioning.md` and update its contract test deliberately.

## Setup

```bash
uv sync --extra dev
```

## Required checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src/threvo_actions
uv run pytest -q
uv run bandit -q -r src
uv run pip-audit
uv build
```

## Release order

Production releases come from `main`, never directly from `develop`:

1. Merge the release commit from `develop` into `main` and push `main`.
2. Verify the protected `main` checks at that exact commit.
3. Dispatch `release.yml` from `main` with `operation=candidate` and the exact
   release tag. Record the successful candidate workflow run ID, source commit,
   and workflow-built wheel and source-distribution digests.
4. Complete the adoption evidence against those exact candidate artifacts.
5. Create and push the signed version tag on the candidate source commit only
   after the candidate qualification succeeds.
6. Dispatch `release.yml` from protected `main` with `operation=promote`, the
   candidate workflow run ID and source commit, and the current
   adoption-record digest. Supply the signed version tag as an input. A dispatch
   on the tag fails before release review. Approve the protected release
   environments only after their evidence checks pass. The
   workflow promotes the candidate bytes through TestPyPI and PyPI without a
   rebuild.

The repository owner's explicit 2026-09-03 direction created a one-time
publication waiver for `v0.1.4` candidate source
`89dd16f48b0f5ac6a4bea0fed2821286fa70810e`. The adoption record preserves the
waiver without representing it as passing evidence. The workflow binds this
exception to that release and source commit; it is not a reusable release
option and does not waive artifact, tag, index-verification, or environment
controls.

The repository owner's explicit 2026-09-04 direction also permits promotion of
`v0.1.5` with `skip_adoption_gate=true` and no new ledger waiver. This
default-off exception is accepted only for that immutable release tag. It does
not count as adoption evidence and does not bypass candidate qualification,
signed-tag verification, artifact identity, index verification, or protected
release environments.

The repository owner's explicit 2026-09-07 direction also permits promotion of
`v0.1.6` with `skip_adoption_gate=true` and no new ledger waiver. `0.1.6`
changes no supported API surface — only the `pydantic-ai` extra's dependency
range — so the gradual-reveal adoption gate, which qualifies API usability, has
nothing new to qualify. This default-off exception is accepted only for that
immutable release tag. It does not count as adoption evidence and does not
bypass candidate qualification, signed-tag verification, artifact identity,
index verification, or protected release environments.

The repository owner's 2026-09-08 release direction permits the exact `v0.2.0`
tag with `skip_adoption_gate=true`. Independent adoption remains pending; the
Stripe sandbox and internal tests are not substitutes for that evidence. This
exception preserves candidate qualification, signed tags, artifact and index
verification, and the protected publication environments. See the
[`0.2.0` release record](docs/releases/0.2.0.md).

The repository owner's 2026-09-12 release direction permits the exact `v0.4.0`
tag with `skip_adoption_gate=true`. Independent outside-host adoption and live
Stripe sandbox evidence remain pending and are not implied by publication.
Candidate qualification, signed tags, artifact identity, TestPyPI/PyPI
verification, and protected release environments remain mandatory. See the
[`0.4.0` release record](docs/releases/0.4.0.md).

The repository owner's 2026-09-12 direction also permits the exact corrective
`v0.4.1` tag with `skip_adoption_gate=true`. This exception exists to correct
the host-conformance claim, complete the 0.4 gradual-reveal surface, and package
the already documented approval recipe before the feature-release hold. It does
not count as outside adoption or permit another release. Candidate
qualification, signed tags, artifact identity, TestPyPI/PyPI verification, and
protected environments remain mandatory. See the
[`0.4.1` release record](docs/releases/0.4.1.md) and
[stabilization policy](docs/stabilization.md).

The repository owner's 2026-09-12 direction permits the exact corrective
`v0.4.2` tag with `skip_adoption_gate=true`. It aligns the packaged PostgreSQL
ledger with the library-run host exercise, narrows the approval store to its
acquire-only connection contract, and adds a wire-compatible denial name. It
does not count as outside adoption or resume feature releases. Candidate
qualification, signed tags, artifact identity, TestPyPI/PyPI verification, and
protected environments remain mandatory. See the
[`0.4.2` release record](docs/releases/0.4.2.md).

The repository owner's 2026-09-13 direction permits the exact documentation
and executable-example patch `v0.4.3` with `skip_adoption_gate=true`. It adds no
connector, Stripe action, lifecycle, authoring abstraction, or supported API
surface. Selecting the maintainer-owned Threvo application as a test bed does
not count as independent adoption or resume feature releases. Candidate
qualification, signed tags, artifact identity, TestPyPI/PyPI verification, and
protected environments remain mandatory. See the
[`0.4.3` release record](docs/releases/0.4.3.md).

The repository owner's 2026-09-13 direction permits the exact Threvo-pilot
minor release `v0.5.0` with `skip_adoption_gate=true`. It adds the reusable
operator-verification recovery boundary and the durable contract migrations
required by that boundary. Threvo remains a maintainer-owned test bed, so this
exception does not count as outside adoption or resume feature releases.
Candidate qualification, signed tags, artifact identity, TestPyPI/PyPI
verification, and protected environments remain mandatory. See the
[`0.5.0` release record](docs/releases/0.5.0.md).

The repository owner's 2026-09-15 direction permits the exact corrective
`v0.6.2` tag with `skip_adoption_gate=true`. The Threvo pilot demonstrated that
the supported cancellation action refused trialing subscriptions created by
the pilot's ordinary billing flow. The patch expands provider eligibility
without changing action identities, persistence, authority, reservation, or
verification semantics. It does not count as outside adoption or resume
feature releases. Candidate qualification, signed tags, artifact identity,
TestPyPI/PyPI verification, and protected environments remain mandatory. See
the [`0.6.2` release record](docs/releases/0.6.2.md).

The repository owner's 2026-10-28 direction permits the exact corrective
`v0.6.3` tag with `skip_adoption_gate=true`. A fresh install of the 0.6.2
`mysql` extra resolves PyMySQL 1.2.3, under which every MySQL effect claim
fails. The patch corrects that and makes the MySQL stores' text handling
independent of the pool's connection charset, without changing action
identities, database schemas, authority, reservation, or verification
semantics. It does not count as outside adoption or resume feature releases.
Candidate qualification, signed tags, artifact identity, TestPyPI/PyPI
verification, and protected environments remain mandatory. See the [`0.6.3`
release record](docs/releases/0.6.3.md).

The release workflow fails before building or publishing when the candidate
source commit is not already contained in `origin/main`, or when the signed tag
does not resolve to that exact commit. Do not approve a release environment as
a substitute for branch promotion, candidate qualification, or adoption
evidence.

The repository must keep an active `Protect release tags` tag ruleset targeting
`refs/tags/v*` and restricting both updates and deletions. Promotion checks the
live ruleset and revalidates the signed tag immediately before each public
publication boundary, including GitHub Release creation.

Behavior changes require the smallest focused failing test before production
code. Do not add `# type: ignore`, `cast(Any, ...)`, or `-> Any` to silence a
type error. A genuinely dynamic boundary needs an inline `why:` explanation.

## Architecture

Dependencies point inward. Core modules may import only the standard library,
Pydantic, and other core modules. Database drivers, web frameworks, agent
frameworks, hosted-service SDKs, environment access, and host business models
belong in optional adapters or the consuming application.

Boundary models are strict and closed. Use `Decimal` with explicit currency,
timezone-aware datetimes, explicit discriminators, and separate participant
identity types. Never add a catch-all discriminator or arbitrary payload field.

Every new database migration declares `MigrationCompatibility` metadata. Use
`expand` only when the prior runtime can safely continue writing throughout the
change. A `contract` migration documents old-runtime incompatibility and must
require writer quiescence unless a focused concurrency proof demonstrates that
old and new writers can safely overlap. Applied SQL and recorded checksums stay
immutable.

## Security and privacy

Read [SECURITY.md](SECURITY.md) and [docs/threat-model.md](docs/threat-model.md).
Tests and examples must use synthetic values. Never commit real credentials,
payment data, internal identifiers, or personal data.

This repository, its documentation site, and every source distribution are
public. Keep consuming-application implementation notes, non-public repository
or deployment identifiers, rollout evidence, commercialization checkpoints,
and personal contact information in the consuming project's private records.
The release verifier rejects fingerprints of known private context; changing
that guard requires a security review.

Contributions are accepted under the Apache License 2.0.
