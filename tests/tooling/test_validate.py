"""The local validator: the same manifest checks on a laptop and in CI, and no false green."""

import re
import sys

import validate

from rendering import KUBE_VERSION, REPO_ROOT

PYTHON = sys.executable


def plan():
    return validate.plan(REPO_ROOT, helm="helm", kubeconform="kubeconform", actionlint="actionlint")


def names() -> list[str]:
    return [check.name for check in plan()]


def test_every_environment_and_example_is_linted_and_schema_checked():
    value_files = validate.value_files(REPO_ROOT)

    assert "environments/dev/values.yaml" in value_files
    assert "environments/prod/values.yaml" in value_files
    assert "examples/values-canary.yaml" in value_files
    for value_file in value_files:
        assert f"helm lint: python-service + {value_file}" in names()
        assert f"schema: python-service + {value_file}" in names()


def test_the_gitops_manifests_and_the_workflow_are_checked_too():
    assert "helm lint: gitops/root" in names()
    assert "schema: gitops/root" in names()
    assert "schema: gitops/root-application.yaml" in names()
    assert "schema: examples/applicationset.yaml" in names()
    assert "actionlint: .github/workflows" in names()


def test_helm_lint_is_strict():
    for check in plan():
        if check.name.startswith("helm lint"):
            assert "--strict" in check.command, check.name


def test_schema_checks_are_strict_and_target_the_kubernetes_version_of_the_cluster():
    schema_checks = [check for check in plan() if check.name.startswith("schema")]

    assert schema_checks
    for check in schema_checks:
        assert "-strict" in check.command, check.name
        assert check.command[check.command.index("-kubernetes-version") + 1] == KUBE_VERSION
        if check.render:
            assert check.render[check.render.index("--kube-version") + 1] == KUBE_VERSION


def test_schemas_are_fetched_from_pinned_commits_not_from_a_moving_branch():
    for check in plan():
        locations = [
            check.command[index + 1]
            for index, argument in enumerate(check.command)
            if argument == "-schema-location"
        ]
        for location in locations:
            assert re.search(r"/[0-9a-f]{40}/", location), location


def test_a_failing_command_fails_the_check():
    check = validate.Check("demo", [PYTHON, "-c", "import sys; sys.exit(3)"])

    passed, _ = validate.run_check(check, REPO_ROOT)

    assert passed is False


def test_a_passing_command_passes_the_check():
    check = validate.Check("demo", [PYTHON, "-c", "print('fine')"])

    passed, output = validate.run_check(check, REPO_ROOT)

    assert passed is True
    assert "fine" in output


def test_a_render_that_fails_is_not_hidden_by_a_validator_that_accepts_empty_input():
    accepts_anything = [PYTHON, "-c", "import sys; sys.stdin.read()"]
    check = validate.Check(
        "demo",
        accepts_anything,
        render=[PYTHON, "-c", "import sys; sys.stderr.write('template error'); sys.exit(1)"],
    )

    passed, output = validate.run_check(check, REPO_ROOT)

    assert passed is False
    assert "template error" in output


def test_a_render_that_produces_nothing_is_a_failure():
    accepts_anything = [PYTHON, "-c", "import sys; sys.stdin.read()"]
    check = validate.Check("demo", accepts_anything, render=[PYTHON, "-c", "pass"])

    passed, output = validate.run_check(check, REPO_ROOT)

    assert passed is False
    assert "rendered nothing" in output


def test_rendered_output_reaches_the_validator():
    echoes_input = [PYTHON, "-c", "import sys; print(sys.stdin.read().upper())"]
    check = validate.Check("demo", echoes_input, render=[PYTHON, "-c", "print('kind: thing')"])

    passed, output = validate.run_check(check, REPO_ROOT)

    assert passed is True
    assert "KIND: THING" in output


def test_run_reports_failure_and_still_runs_the_remaining_checks(capsys):
    checks = [
        validate.Check("first", [PYTHON, "-c", "import sys; sys.exit(1)"]),
        validate.Check("second", [PYTHON, "-c", "print('ran')"]),
    ]

    exit_code = validate.run(checks, REPO_ROOT)

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert "FAIL first" in printed
    assert "PASS second" in printed
    assert "2 checks, 1 failed" in printed
