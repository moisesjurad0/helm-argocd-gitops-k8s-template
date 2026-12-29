"""The documents keep their promises: links resolve and every decision is listed."""

import re

from rendering import REPO_ROOT

README = REPO_ROOT / "README.md"
ADR_DIR = REPO_ROOT / "docs" / "adr"
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def markdown_files():
    return [
        README,
        *sorted((REPO_ROOT / "docs").rglob("*.md")),
        *sorted((REPO_ROOT / "plans").rglob("*.md")),
    ]


def test_every_relative_link_points_to_a_file_in_the_repository():
    broken = []
    for document in markdown_files():
        for target in LINK.findall(document.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            path = (document.parent / target.split("#")[0]).resolve()
            if not path.exists():
                broken.append(f"{document.relative_to(REPO_ROOT).as_posix()} -> {target}")

    assert broken == []


def test_readme_has_the_sections_a_reader_needs():
    headings = re.findall(r"^## (.+)$", README.read_text(encoding="utf-8"), flags=re.M)

    for expected in (
        "Architecture",
        "Quick start",
        "Reading guide",
        "How to adapt it to your project",
        "What is verified and what is not",
        "Origin and credits",
    ):
        assert expected in headings, expected


def test_readme_shows_the_architecture_as_a_mermaid_diagram():
    assert "```mermaid" in README.read_text(encoding="utf-8")


def test_decision_records_are_numbered_without_gaps_and_listed_in_the_readme():
    records = sorted(path.name for path in ADR_DIR.glob("[0-9]*.md"))
    readme = README.read_text(encoding="utf-8")

    assert records, "no decision records"
    assert [name[:4] for name in records] == [
        f"{number:04d}" for number in range(1, len(records) + 1)
    ]
    for name in records:
        assert f"docs/adr/{name}" in readme, name


def test_no_document_contains_an_email_address():
    for document in markdown_files():
        assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", document.read_text(encoding="utf-8")), (
            document
        )
