"""The documents keep their promises: links resolve and every decision is listed."""

import re

import media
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


# --- the recording of the real run ---------------------------------------------------------

DEMO_GIF = REPO_ROOT / "docs" / "media" / "gitops-e2e.gif"


def test_readme_shows_the_demo_gif_with_alt_text_that_describes_it():
    readme = README.read_text(encoding="utf-8")

    alt = re.search(r"!\[([^\]]+)\]\(docs/media/gitops-e2e\.gif\)", readme)
    assert alt, "the README does not embed docs/media/gitops-e2e.gif"
    assert len(alt.group(1)) > 40


def test_the_committed_gif_is_sharp_and_small_enough_for_github():
    media.check_gif(DEMO_GIF)


def test_readme_links_the_run_that_produced_the_recording_and_says_how_to_regenerate_it():
    readme = README.read_text(encoding="utf-8")

    assert re.search(
        r"github\.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/\d+", readme
    )
    assert "python scripts/media.py render" in readme


def test_the_readme_no_longer_says_the_cluster_job_has_not_run():
    readme = README.read_text(encoding="utf-8")

    assert "has not run yet" not in readme
    assert "has never run" not in readme
    assert "has never been built" not in readme
