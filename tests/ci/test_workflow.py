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
SCRIPTS = REPO_ROOT / "scripts"


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def steps(job: str) -> list[dict]:
    return workflow()["jobs"][job]["steps"]


def all_steps() -> list[dict]:
    return [step for job in workflow()["jobs"] for step in steps(job)]


def script(name: str) -> str:
    return (SCRIPTS / name).read_text(encoding="utf-8")


def e2e_commands() -> str:
    """Everything the cluster job runs: its steps and the scripts those steps call."""
    runs = "\n".join(step.get("run", "") for step in steps("e2e-kind"))
    return "\n".join([runs, script("e2e.sh"), script("record_e2e.sh")])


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
    assert 'python scripts/render_root.py --repo-url "$REPO_URL" --revision "$REVISION"' in script(
        "e2e.sh"
    )


def test_every_environment_is_waited_for_and_smoke_tested():
    root_values = load_yaml("gitops/root/values.yaml")
    commands = e2e_commands()

    for environment in root_values["environments"]:
        assert environment["name"] in commands
    assert "Synced" in commands and "Healthy" in commands
    assert "/readyz" in commands


def test_a_failed_run_explains_itself():
    diagnostics = [step for step in steps("e2e-kind") if step.get("if") == "failure()"]

    assert diagnostics, "no diagnostics step"


# --- what the cluster job proves -----------------------------------------------------------


def test_the_story_checks_the_deployed_commit_and_calls_the_api_of_each_environment():
    story = script("e2e.sh")

    assert "sync.revision" in story
    assert 'environment"] == sys.argv[1]' in story
    assert "/readyz" in story


def test_the_story_proves_self_heal_with_a_deleted_service_and_a_scaled_deployment():
    story = script("e2e.sh")

    assert "delete service sample-api" in story
    assert "scale deployment/sample-api" in story


def test_the_story_proves_a_change_in_git_reaches_the_cluster_without_touching_the_cluster():
    story = script("e2e.sh")

    # A Git repository the cluster can reach, a commit on it, and nothing applied by hand after.
    # Smart HTTP: Argo CD cannot list refs on a plain file server.
    assert "scripts/git_http_server.py" in story
    assert "http.server" not in story
    assert "replicaCount" in story
    assert "git commit" in story or "commit --quiet" in story


def test_the_local_repository_is_followed_by_branch_not_pinned_to_a_commit():
    # Pinned to a SHA, Argo CD would never see the commit that comes next.
    assert '--repo-url "$local_url" --revision main' in script("e2e.sh")


def test_the_ui_recording_hides_the_commit_authors_email():
    capture = script("ui_capture.py")

    assert "add_init_script" in capture
    assert "email hidden" in capture
    assert "<email hidden>" not in capture  # the UI already wraps emails in <>


def test_the_story_turns_the_page_between_stages_only_when_it_is_being_recorded():
    story = script("e2e.sh")

    assert "\\033[H\\033[2J" in story
    assert '"$PACE" != "0"' in story


def test_no_displayed_command_is_wider_than_the_recorded_terminal():
    recorder = script("record_e2e.sh")
    columns = int(re.search(r"--window-size (\d+)x\d+", recorder).group(1))

    for line in script("e2e.sh").splitlines():
        if line.startswith("shown "):
            assert len(line.removeprefix("shown ").strip('"')) + 2 <= columns, line


def test_the_story_never_mentions_a_token():
    for name in ("e2e.sh", "record_e2e.sh"):
        assert "TOKEN" not in script(name).upper(), name


# --- the recording -------------------------------------------------------------------------


def test_the_terminal_is_recorded_with_the_pinned_asciinema_in_a_headless_session():
    commands = e2e_commands()
    recorder = script("record_e2e.sh")

    assert "python scripts/tools.py install --lock media.lock.json" in commands
    assert "asciinema rec" in recorder
    assert "--headless" in recorder
    assert "bash scripts/e2e.sh" in recorder
    # The recorded command's exit code must fail the job, or a broken run would look green.
    assert "--return" in recorder


def test_the_argo_cd_ui_is_captured_while_the_story_runs_and_stopped_afterwards():
    recorder = script("record_e2e.sh")

    assert "scripts/ui_capture.py" in recorder
    assert recorder.index("ui_capture.py") < recorder.index("asciinema rec")
    assert "stop" in recorder


def test_the_ui_is_read_anonymously_only_in_the_throwaway_cluster_so_no_password_is_shown():
    cluster_commands = "\n".join(step.get("run", "") for step in steps("e2e-kind"))

    assert "users.anonymous.enabled" in cluster_commands
    assert "role:readonly" in cluster_commands
    for path in ("charts", "gitops", "environments"):
        for file in (REPO_ROOT / path).rglob("*"):
            if file.is_file():
                assert "anonymous" not in file.read_text(encoding="utf-8"), file


def test_the_recording_tools_install_with_a_timeout_and_without_downloading_a_browser():
    install = [
        step for step in steps("e2e-kind") if "requirements-media.txt" in step.get("run", "")
    ]

    assert len(install) == 1
    # A mirror that stalls must fail the step in minutes, not hold the runner for the whole job.
    assert install[0]["timeout-minutes"] <= 10
    # The runner already has Chrome; downloading another browser and its system packages is
    # the slowest and flakiest part of the job.
    assert "playwright install" not in install[0]["run"]
    assert 'channel="chrome"' in script("ui_capture.py")
    # ffmpeg comes from a pinned wheel: the distribution mirror stalled a run for ten minutes.
    assert "apt-get" not in install[0]["run"]
    assert "imageio-ffmpeg==" in (REPO_ROOT / "requirements-media.txt").read_text(encoding="utf-8")


def test_the_evidence_is_uploaded_even_when_the_run_fails():
    uploads = [
        step
        for step in steps("e2e-kind")
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]

    assert len(uploads) == 1
    assert uploads[0]["if"] == "always()"
    assert uploads[0]["with"]["if-no-files-found"] == "warn"


def test_the_media_is_rendered_from_the_recording_of_this_same_run():
    commands = e2e_commands()

    assert "python scripts/media.py render" in commands
    assert "--cast" in commands and "--ui-frames" in commands


def test_the_shell_scripts_are_linted_by_the_checks_job():
    commands = "\n".join(step.get("run", "") for step in steps("checks"))

    assert "shellcheck scripts/*.sh" in commands


# --- shell syntax --------------------------------------------------------------------------


def test_every_shell_step_parses():
    shell = posix_shell()
    if shell is None:
        pytest.skip("no bash available (on Windows, WSL's bash is deliberately not used)")

    scripts = [(step.get("name", "?"), step["run"]) for step in all_steps() if "run" in step]
    scripts += [(path.name, path.read_text(encoding="utf-8")) for path in SCRIPTS.glob("*.sh")]
    assert scripts
    for name, script in scripts:
        result = subprocess.run([shell, "-n"], input=script, capture_output=True, text=True)
        assert result.returncode == 0, f"{name}: {result.stderr}"
