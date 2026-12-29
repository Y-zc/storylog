# Working on storylog

## Setup

The tools are declared in `mise.toml`: uv, just and prek. With mise, `mise install` gets them at the right versions; without it, install them yourself. Python comes from uv.

```sh
uv sync                        # the environment, with the dev dependencies
prek install --prepare-hooks   # git hooks: fast checks on commit, types and tests on push
just                           # lint, types, tests, docs snippets
```

## Commands

Every command is a just recipe. The git hooks and CI run the same recipes, so a green `just ci` locally means a green CI run.

| Recipe | What it does |
| --- | --- |
| `just` / `just check` | ruff, ty, pytest, docs snippets |
| `just ci` | everything CI runs: also the docs build, the skills validator, the shipped hooks, the workflow linters, the package smoke test and the demo's checks |
| `just fix` | let ruff fix what it can |
| `just test -k retries` | pytest, with any arguments |
| `just sync` | regenerate the skills' reference files after changing docs pages or usage tests |
| `just docs` / `just serve-docs` | build or serve the docs site |
| `just pm4py` | round-trip the exports through PM4Py (AGPL, so not a dependency) |
| `just shop` | run the shop example and report on its log |
| `just demo::run` | run docflow, the demo application, end to end and report on its logs |
| `just demo::check` | the demo's lint, types, taxonomy and tests, the end-to-end run included |

## Branches

storylog releases features one at a time, while every feature in progress can be tried early. Two long-lived branches make that work:

- **`main`** is what gets released. Every commit on main is releasable, and releases are tags on main.
- **`nightly`** is main plus every feature still on trial. It is checked and built every night as a dev version, such as `0.2.0.dev202612200323`.

Each feature lives on its own **topic branch**, and the topic branch is what moves between the two. This is the "graduation" model of git's own development ([gitworkflows](https://git-scm.com/docs/gitworkflows)), with `nightly` in the role of git's `next`.

```text
          feat/sampling ──┬────────────────────────┐
                          │ try it                 │ graduate it
                          ▼                        ▼
nightly   ────●───────────●────────●───────────────●─────
              ▲                    ▲               ▲
              │ merge upwards      │               │
main      ────●────────────────────●───────────────●─────
```

1. **Start a topic from main:** `git switch -c feat/sampling main`.
2. **Try it on nightly:** open a pull request from the topic into `nightly`. Keep working on the topic branch and merge it into nightly again as it changes.
3. **Graduate it:** when the feature is ready, open a pull request from the same topic branch into `main`.
4. **Merge upwards:** every push to main is merged into nightly by the `merge main into nightly` workflow, so nightly never falls behind.

The rules that keep this cheap:

- **Never merge nightly into main.** That would release every feature on trial at once. Graduate topics, one at a time.
- **Never commit on nightly directly.** It only receives merges of topics and of main, so it can be rebuilt at any time.
- **Fork topics from main, not from nightly.** A topic forked from nightly drags the other trial features along when it graduates. If a feature needs another one still on trial, fork it from that topic and graduate them in order.
- **Fixes for released code go to main**, through a short topic branch. They reach nightly with the next merge upwards.
- **Rebuild nightly after a release if its history gets noisy:** `git switch -C nightly main`, merge the surviving topics again, and push with `--force-with-lease`. Say so in the release notes, since nightly users' history changes.

A feature is ready to graduate when it has its usage tests and docs page, its check codes or CLI options are documented, and the agent skills mention it where they should (`just sync` regenerates their references).

To try nightly in a project:

```sh
uv add "storylog @ git+https://github.com/OWNER/storylog@nightly"
```

The nightly workflow also keeps each night's wheel as a workflow artifact for two weeks, and can publish it to TestPyPI: set the repository variable `NIGHTLY_TESTPYPI` to `true` once TestPyPI trusts the workflow.

## Releasing

1. On a topic branch, set the version and merge it into main: `uv version 0.2.0`.
2. Tag the merge commit on main and push the tag: `git tag v0.2.0 && git push origin v0.2.0`.
3. The release workflow checks that the tag is on main and matches the version, runs `just ci`, publishes to PyPI and creates the GitHub release with generated notes.
4. Start the next version on main: `uv version 0.3.0.dev0`. Nightly builds are numbered from it.

## One-time repository setup

- **PyPI trusted publishing:** on PyPI, add a trusted publisher for this repository, workflow `release.yml`, environment `pypi`. No token is stored in GitHub. For nightly builds on TestPyPI, the same with `nightly.yml` and environment `testpypi`.
- **Environments:** create `pypi` (and `testpypi`) in the repository settings; require a reviewer on `pypi` if releases should need a second look.
- **Branch rules:** protect `main` (pull requests and the `ci` checks required). Let GitHub Actions push to `nightly`, or the merge-upwards job cannot push; if a rule blocks it, add GitHub Actions as a bypass actor on that rule.
- **Two GitHub behaviours to know:** a push made with the workflow's own token does not trigger other workflows, so CI does not run on the merge-upwards commit itself; the nightly schedule checks it. And GitHub disables scheduled workflows in a public repository after 60 days without activity.
