"""Policy for the GitHub Actions workflow. Written before the workflow.

The kind job cannot be executed on a machine without a container runtime, so these
tests pin down everything that can be checked statically.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from rendering import KUBE_VERSION, REPO_ROOT, load_yaml

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def steps(job: str) -> list[dict]:
    return workflow()["jobs"][job]["steps"]


def all_steps() -> list[dict]:
    return [step for job in workflow()["jobs"] for step in steps(job)]


def step_using(job: str, action: str) -> dict:
    found = [step for step in steps(job) if step.get("uses", "").startswith(f"{action}@")]
    assert len(found) == 1, f"expected one {action} step in {job}"
    return found[0]


def posix_shell() -> str | None:
    """A bash that only parses scripts. On Windows, System32's bash.exe starts WSL: never that."""
    candidates = [shutil.which("bash")]
    if os.name == "nt":
        candidates = [path for path in candidates if path and "system32" not in path.lower()]
        candidates.append(r"C:\Program Files\Git\bin\bash.exe")
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


# --- supply chain --------------------------------------------------------------------------


def test_every_action_is_pinned_to_a_commit_sha_with_its_version_as_a_comment():
    uses_lines = [line.strip() for line in text().splitlines() if "uses:" in line]

    assert len(uses_lines) >= 4
    for line in uses_lines:
        assert re.search(r"uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$", line), line


def test_the_workflow_token_can_only_read_the_repository():
    assert workflow()["permissions"] == {"contents": "read"}


def test_checkout_leaves_no_credentials_behind():
    for job in workflow()["jobs"]:
        assert step_using(job, "actions/checkout")["with"]["persist-credentials"] is False


def test_shell_steps_never_interpolate_expressions():
    # Values reach scripts through `env:`; an expression inside `run:` is an injection path.
    for step in all_steps():
        assert "${{" not in step.get("run", ""), step.get("name")


def test_every_job_has_a_runner_version_and_a_timeout():
    for name, job in workflow()["jobs"].items():
        assert re.fullmatch(r"ubuntu-\d\d\.\d\d", job["runs-on"]), name
        assert job["timeout-minutes"] <= 30, name


# --- the checks job ------------------------------------------------------------------------


def test_checks_job_lints_tests_and_validates_with_the_pinned_tools():
    commands = "\n".join(step.get("run", "") for step in steps("checks"))

    assert "pip install -r requirements-dev.txt" in commands
    assert "python scripts/tools.py install" in commands
    assert "ruff check ." in commands
    assert "ruff format --check ." in commands
    assert "python -m pytest" in commands
    assert "python scripts/validate.py" in commands


def test_the_cluster_job_runs_only_after_the_checks():
    assert workflow()["jobs"]["e2e-kind"]["needs"] == "checks"


# --- the kind + Argo CD job ----------------------------------------------------------------


def test_the_image_built_for_kind_is_the_one_both_environments_deploy():
    image = workflow()["jobs"]["e2e-kind"]["env"]["IMAGE"]

    for environment in ("dev", "prod"):
        values = load_yaml(f"environments/{environment}/values.yaml")["image"]
        assert image == f"{values['repository']}:{values['tag']}", environment


def test_kind_and_its_node_image_are_pinned_and_match_the_validated_kubernetes_version():
    kind = step_using("e2e-kind", "helm/kind-action")["with"]

    assert re.fullmatch(r"v\d+\.\d+\.\d+", kind["version"])
    assert re.fullmatch(
        rf"kindest/node:v{re.escape(KUBE_VERSION)}@sha256:[0-9a-f]{{64}}", kind["node_image"]
    )
    assert kind["cluster_name"] == workflow()["jobs"]["e2e-kind"]["env"]["KIND_CLUSTER"]


def test_argo_cd_is_installed_from_a_pinned_release_never_from_stable():
    job = workflow()["jobs"]["e2e-kind"]
    commands = "\n".join(step.get("run", "") for step in job["steps"])

    assert re.fullmatch(r"v\d+\.\d+\.\d+", job["env"]["ARGOCD_VERSION"])
    assert "argo-cd/${ARGOCD_VERSION}/manifests/install.yaml" in commands
    assert "/stable/" not in commands
    # The CRDs are too large for client-side apply.
    assert "--server-side" in commands


def test_argo_cd_deploys_the_commit_under_test():
    commands = "\n".join(step.get("run", "") for step in steps("e2e-kind"))

    assert 'python scripts/render_root.py --repo-url "$REPO_URL" --revision "$REVISION"' in commands


def test_every_environment_is_waited_for_and_smoke_tested():
    root_values = load_yaml("gitops/root/values.yaml")
    commands = "\n".join(step.get("run", "") for step in steps("e2e-kind"))

    for environment in root_values["environments"]:
        assert environment["name"] in commands
    assert "Synced" in commands and "Healthy" in commands
    assert "/readyz" in commands


def test_a_failed_run_explains_itself():
    diagnostics = [step for step in steps("e2e-kind") if step.get("if") == "failure()"]

    assert diagnostics, "no diagnostics step"


# --- shell syntax --------------------------------------------------------------------------


def test_every_shell_step_parses():
    shell = posix_shell()
    if shell is None:
        pytest.skip("no bash available (on Windows, WSL's bash is deliberately not used)")

    scripts = [(step.get("name", "?"), step["run"]) for step in all_steps() if "run" in step]
    assert scripts
    for name, script in scripts:
        result = subprocess.run([shell, "-n"], input=script, capture_output=True, text=True)
        assert result.returncode == 0, f"{name}: {result.stderr}"
