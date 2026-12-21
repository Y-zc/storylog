"""The pre-commit hooks and the GitHub Action that storylog ships, run for real.

docs/ci.md includes the example files in ``ci_example/`` and the shipped
``.pre-commit-hooks.yaml`` and ``action.yml``; these tests keep them honest. The
example hook configurations are not named ``.pre-commit-config.yaml``: prek treats
every file of that name in the tree as a workspace project and would run them.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from storylog.agent_skills import install_skills
from storylog.checks import check_project
from storylog.config import load_config

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = Path(__file__).parent / "ci_example"
EXAMPLES = ROOT / "examples"


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


HOOKS: dict[str, dict[str, Any]] = {
    hook["id"]: hook for hook in load_yaml(ROOT / ".pre-commit-hooks.yaml")
}
ACTION: dict[str, Any] = load_yaml(ROOT / "action.yml")


def project(tmp_path: Path, package: str, taxonomy: str, *, strict: bool = False) -> Path:
    """A project folder whose pyproject.toml points storylog at an example package."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.storylog]\npackage = "{package}"\ntaxonomy = "{taxonomy}"\n'
        f"pythonpath = [{str(EXAMPLES)!r}, {str(ROOT / 'tests' / 'fixtures')!r}]\n"
        "[tool.storylog.unlogged]\n"
        '"payment.authorization.attempt_failed" = "logged by the stamina retry hook"\n'
        '"payment.refunded" = "logged by the refund worker"\n'
        f"[tool.storylog.check]\nstrict = {str(strict).lower()}\n",
        encoding="utf-8",
    )
    return tmp_path


def bash() -> str:
    """The bash that runs hooks and workflow steps.

    On Windows, a bare ``bash`` finds WSL's launcher in System32 before Git Bash, so
    the tests use the bash that comes with Git, as GitHub's Windows runners do.
    """
    if sys.platform != "win32":
        return "bash"
    git = shutil.which("git")
    if git is not None:
        # git.exe sits in Git\cmd, Git\bin or Git\mingw64\bin; bash.exe in Git\bin.
        for folder in Path(git).resolve().parents:
            for candidate in (folder / "bin" / "bash.exe", folder / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)
    msg = f"these tests need Git Bash on Windows; git found at {git}"
    raise RuntimeError(msg)


def run(
    command: str, cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a command line the way a hook or a workflow step does, in this environment."""
    environment = {**os.environ, **(env or {})}
    environment["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), environment["PATH"]])
    return subprocess.run(
        [bash(), "-c", command],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_example_configuration_passes_the_checks() -> None:
    config = load_config(EXAMPLE)
    assert (config.package, config.taxonomy) == ("shop", "shop.telemetry")
    assert config.check.strict
    assert config.skills.dest == EXAMPLE.resolve() / ".claude" / "skills"
    report = check_project(config)
    assert report.ok, report.format()
    assert not report.warnings, report.format()


def test_no_nested_hook_configuration() -> None:
    nested = [p for p in ROOT.rglob(".pre-commit-config.yaml") if ".venv" not in p.parts]
    assert nested == [ROOT / ".pre-commit-config.yaml"]


def test_the_example_hooks_exist() -> None:
    config = load_yaml(EXAMPLE / "pre-commit-config.yaml")
    [repo] = config["repos"]
    assert repo["repo"].endswith("/storylog")
    for hook in repo["hooks"]:
        assert hook["id"] in HOOKS
        # An overridden entry is the shipped one, run through uv.
        assert hook["entry"] == f"uv run {HOOKS[hook['id']]['entry']}"


def test_the_local_hooks_match_the_shipped_ones() -> None:
    [repo] = load_yaml(EXAMPLE / "pre-commit-local.yaml")["repos"]
    assert repo["repo"] == "local"
    for hook in repo["hooks"]:
        shipped = HOOKS[hook["id"]]
        assert hook["entry"].startswith(f"uv run {shipped['entry']}")
        assert hook["language"] == shipped["language"]
        assert hook["pass_filenames"] is False


def test_the_example_workflow_uses_real_inputs() -> None:
    workflow = load_yaml(EXAMPLE / "logging.yml")
    steps = cast("list[dict[str, Any]]", workflow["jobs"]["storylog"]["steps"])
    [step] = [s for s in steps if "/storylog@" in s.get("uses", "")]
    assert set(step["with"]) <= set(ACTION["inputs"])
    assert workflow["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("hook", sorted(HOOKS))
def test_shipped_hooks_run_in_the_projects_environment(hook: str) -> None:
    assert HOOKS[hook]["language"] == "system"
    assert HOOKS[hook]["pass_filenames"] is False
    assert HOOKS[hook]["entry"].startswith("storylog ")


def test_the_check_hook(tmp_path: Path) -> None:
    good = run(
        HOOKS["storylog-check"]["entry"], project(tmp_path / "good", "shop", "shop.telemetry")
    )
    assert good.returncode == 0, good.stdout + good.stderr
    assert good.stdout.splitlines()[-1] == "0 errors, 0 warnings"

    broken = project(tmp_path / "broken", "brokenshop", "brokenshop.events")
    failed = run(HOOKS["storylog-check"]["entry"], broken)
    assert failed.returncode == 1
    assert "EL201 error" in failed.stdout


def test_the_skills_hook_replaces_stale_skills(tmp_path: Path) -> None:
    entry = HOOKS["storylog-skills"]["entry"]
    (tmp_path / "pyproject.toml").write_text('[tool.storylog.skills]\ndest = ".claude/skills"\n')
    install_skills(tmp_path / ".claude" / "skills")
    assert run(entry, tmp_path).returncode == 0

    (tmp_path / ".claude" / "skills" / "storylog-adopt" / "SKILL.md").write_text("old")
    first = run(entry, tmp_path)
    assert first.returncode == 1  # like a formatter: fixed, and the commit stops
    assert "updated .claude/skills/storylog-adopt" in first.stdout
    assert run(entry, tmp_path).returncode == 0


def test_the_catalog_hook_rewrites_a_stale_catalog(tmp_path: Path) -> None:
    entry = HOOKS["storylog-catalog"]["entry"]
    project(tmp_path, "shop", "shop.telemetry")
    with (tmp_path / "pyproject.toml").open("a", encoding="utf-8") as file:
        file.write('[tool.storylog.catalog]\noutput = "docs/events.md"\n')

    first = run(entry, tmp_path)
    assert first.returncode == 1  # like a formatter: written, and the commit stops
    assert "updated docs/events.md" in first.stdout
    assert run(entry, tmp_path).returncode == 0


def test_the_action_annotates_findings(tmp_path: Path) -> None:
    [step] = ACTION["runs"]["steps"]
    script = step["run"]
    env = {
        "STORYLOG_COMMAND": f"{shlex.quote(Path(sys.executable).as_posix())} -m storylog",
        "STORYLOG_ARGS": "",
    }

    good = run(script, project(tmp_path / "good", "shop", "shop.telemetry"), env)
    assert good.returncode == 0, good.stdout + good.stderr
    assert good.stdout == "0 errors, 0 warnings\n"

    strict = run(script, tmp_path / "good", {**env, "STORYLOG_ARGS": "--strict"})
    assert strict.returncode == 0

    # A warning: an event with no call site. Strict in the settings makes it fail.
    lenient = project(tmp_path / "lenient", "shop", "shop.telemetry")
    (lenient / "pyproject.toml").write_text(
        (lenient / "pyproject.toml").read_text().replace('"payment.refunded"', "# ")
    )
    assert run(script, lenient, env).returncode == 0
    configured = project(tmp_path / "configured", "shop", "shop.telemetry", strict=True)
    (configured / "pyproject.toml").write_text(
        (configured / "pyproject.toml").read_text().replace('"payment.refunded"', "# ")
    )
    failed = run(script, configured, env)
    assert failed.returncode == 1
    assert "::warning file=" in failed.stdout
    assert run(script, configured, {**env, "STORYLOG_ARGS": "--no-strict"}).returncode == 0

    broken = run(script, project(tmp_path / "broken", "brokenshop", "brokenshop.events"), env)
    assert broken.returncode == 1
    assert any(line.startswith("::error file=") for line in broken.stdout.splitlines())
