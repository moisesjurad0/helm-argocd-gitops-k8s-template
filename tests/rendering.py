"""Shared helpers: render charts with the pinned Helm and read plain YAML files."""

import subprocess
from pathlib import Path

import yaml

import tools
import validate

REPO_ROOT = Path(__file__).resolve().parent.parent
# One source of truth: the version the validator and the CI cluster use.
KUBE_VERSION = validate.KUBE_VERSION


class HelmError(AssertionError):
    """`helm template` exited with an error; the message is Helm's own."""


def helm_template(chart: str, *args: str, release: str = "sample-api", namespace: str = "demo"):
    """Render a chart exactly as CI and Argo CD do: `helm template`, no cluster."""
    command = [
        tools.find_tool("helm"),
        "template",
        release,
        str(REPO_ROOT / chart),
        "--namespace",
        namespace,
        "--kube-version",
        KUBE_VERSION,
        *args,
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise HelmError(result.stderr.strip())
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def of_kind(docs: list[dict], kind: str) -> list[dict]:
    return [doc for doc in docs if doc["kind"] == kind]


def only(docs: list[dict], kind: str) -> dict:
    found = of_kind(docs, kind)
    assert len(found) == 1, f"expected one {kind}, found {len(found)}"
    return found[0]


def load_yaml(relative: str):
    return yaml.safe_load((REPO_ROOT / relative).read_text(encoding="utf-8"))
