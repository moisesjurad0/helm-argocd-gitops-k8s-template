"""Pointing the root Application at the commit under test (used by the CI job)."""

import pytest
import render_root
import yaml

from rendering import load_yaml

REPO_URL = "https://git.example/fork/project.git"
REVISION = "0123456789abcdef0123456789abcdef01234567"


def test_only_repository_and_revision_change():
    original = load_yaml("gitops/root-application.yaml")

    rendered = render_root.render(original, REPO_URL, REVISION)

    assert rendered["spec"]["source"]["repoURL"] == REPO_URL
    assert rendered["spec"]["source"]["targetRevision"] == REVISION
    rendered["spec"]["source"]["repoURL"] = original["spec"]["source"]["repoURL"]
    rendered["spec"]["source"]["targetRevision"] = original["spec"]["source"]["targetRevision"]
    assert rendered == original


def test_the_input_document_is_not_modified():
    original = load_yaml("gitops/root-application.yaml")
    before = yaml.safe_dump(original)

    render_root.render(original, REPO_URL, REVISION)

    assert yaml.safe_dump(original) == before


@pytest.mark.parametrize(
    ("repo_url", "revision"), [("", REVISION), (REPO_URL, ""), (REPO_URL, " ")]
)
def test_empty_repository_or_revision_is_refused(repo_url, revision):
    with pytest.raises(ValueError):
        render_root.render(load_yaml("gitops/root-application.yaml"), repo_url, revision)


def test_command_line_prints_a_manifest_kubectl_can_apply(capsys):
    exit_code = render_root.main(["--repo-url", REPO_URL, "--revision", REVISION])

    printed = yaml.safe_load(capsys.readouterr().out)
    assert exit_code == 0
    assert printed["kind"] == "Application"
    assert printed["spec"]["source"]["repoURL"] == REPO_URL
    assert printed["spec"]["source"]["targetRevision"] == REVISION
