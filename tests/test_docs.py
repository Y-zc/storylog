"""The docs and the agent skills stay in step with the usage test suite."""

from __future__ import annotations

from pathlib import Path

import pytest
import snippets


def test_docs_include_only_working_examples() -> None:
    """Every include resolves, every example is used, every generated file is current."""
    problems = snippets.problems()
    assert not problems, "\n".join([*problems, "", "fix, then: python scripts/snippets.py sync"])


def test_sections_are_dedented_and_markers_removed(tmp_path: Path) -> None:
    source = tmp_path / "example.py"
    source.write_text(
        "def test() -> None:\n"
        "    # --8<-- [start:outer]\n"
        "    x = 1\n"
        "    # --8<-- [start:inner]\n"
        "    y = 2\n"
        "    # --8<-- [end:inner]\n"
        "    # --8<-- [end:outer]\n",
        encoding="utf-8",
    )
    assert snippets.sections(source) == {"outer": "x = 1\ny = 2", "inner": "y = 2"}


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("# --8<-- [start:a]\n", "never end"),
        ("# --8<-- [end:a]\n", "ends without a start"),
        ("# --8<-- [start:a]\n# --8<-- [end:a]\n# --8<-- [start:a]\n", "starts twice"),
    ],
)
def test_malformed_sections_are_reported(tmp_path: Path, text: str, error: str) -> None:
    source = tmp_path / "example.py"
    source.write_text(text, encoding="utf-8")
    with pytest.raises(snippets.SnippetError, match=error):
        snippets.sections(source)


def test_expanded_pages_keep_the_code_of_the_tests() -> None:
    page = snippets.expand(snippets.DOCS / "cookbook" / "duplicates.md")
    assert "--8<--" not in page
    assert "class WebhookHandler:" in page
    assert "from storylog.patterns.duplicate import DuplicateIgnored, duplicate_rules" in page


def test_skill_references_have_no_links_to_docs_pages() -> None:
    for path in snippets.generated_files():
        text = path.read_text(encoding="utf-8")
        assert snippets.DOC_LINK.search(text) is None, path
