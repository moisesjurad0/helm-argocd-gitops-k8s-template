"""Run every manifest check that needs no cluster: helm lint, kubeconform, actionlint.

    python scripts/tools.py install   # once: pinned tools into .tools/
    python scripts/validate.py

CI runs exactly this script, so a green run here means the same thing there.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import tools

REPO_ROOT = Path(__file__).resolve().parent.parent

# Kubernetes version of the kind node image used by the CI job.
KUBE_VERSION = "1.37.0"

# Schemas are read from pinned commits, never from a moving branch.
KUBERNETES_SCHEMAS = (
    "https://raw.githubusercontent.com/yannh/kubernetes-json-schema/"
    "d1c4696e4196b30341bd6831f1eaead0585ce936/"
    "{{.NormalizedKubernetesVersion}}-standalone{{.StrictSuffix}}/"
    "{{.ResourceKind}}{{.KindSuffix}}.json"
)
CRD_SCHEMAS = (
    "https://raw.githubusercontent.com/datreeio/CRDs-catalog/"
    "b2fda0af6c83ddb67f0f3190d0170c5daac622e6/"
    "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
)

CHART = "charts/python-service"
ROOT_CHART = "gitops/root"
# The root chart refuses to render without these; any value proves the templates.
ROOT_SETTINGS = [
    "--set",
    "repoURL=https://git.example/team/project.git",
    "--set",
    "targetRevision=main",
]
STATIC_MANIFESTS = ["gitops/root-application.yaml", "examples/applicationset.yaml"]


@dataclass(frozen=True)
class Check:
    name: str
    command: list[str]
    # When set, this command's standard output is piped into ``command``.
    render: list[str] | None = None


def value_files(root: Path) -> list[str]:
    """Every values file an environment or an example ships, as repository-relative paths."""
    found = sorted(root.glob("environments/*/values.yaml")) + sorted(
        root.glob("examples/values-*.yaml")
    )
    return [path.relative_to(root).as_posix() for path in found]


def plan(root: Path, helm: str, kubeconform: str, actionlint: str) -> list[Check]:
    conform = [
        kubeconform,
        "-strict",
        "-summary",
        "-kubernetes-version",
        KUBE_VERSION,
        "-schema-location",
        KUBERNETES_SCHEMAS,
        "-schema-location",
        CRD_SCHEMAS,
    ]

    def template(chart: str, release: str, namespace: str, *extra: str) -> list[str]:
        return [
            helm,
            "template",
            release,
            chart,
            "--namespace",
            namespace,
            "--kube-version",
            KUBE_VERSION,
            *extra,
        ]

    checks = [
        Check("helm lint: python-service", [helm, "lint", "--strict", CHART]),
        Check("schema: python-service", [*conform, "-"], template(CHART, "sample-api", "demo")),
    ]
    for value_file in value_files(root):
        values = ["--values", value_file]
        checks += [
            Check(
                f"helm lint: python-service + {value_file}",
                [helm, "lint", "--strict", CHART, *values],
            ),
            Check(
                f"schema: python-service + {value_file}",
                [*conform, "-"],
                template(CHART, "sample-api", "demo", *values),
            ),
        ]
    checks += [
        Check("helm lint: gitops/root", [helm, "lint", "--strict", ROOT_CHART, *ROOT_SETTINGS]),
        Check(
            "schema: gitops/root",
            [*conform, "-"],
            template(ROOT_CHART, "sample-api-root", "argocd", *ROOT_SETTINGS),
        ),
    ]
    checks += [Check(f"schema: {manifest}", [*conform, manifest]) for manifest in STATIC_MANIFESTS]
    workflows = sorted(
        path.relative_to(root).as_posix() for path in root.glob(".github/workflows/*.yml")
    )
    checks.append(Check("actionlint: .github/workflows", [actionlint, *workflows]))
    return checks


def run_check(check: Check, cwd: Path) -> tuple[bool, str]:
    """Run one check. A render that fails or prints nothing is a failure, never an empty pass."""
    stdin = None
    if check.render:
        rendered = subprocess.run(
            check.render, cwd=cwd, capture_output=True, text=True, encoding="utf-8"
        )
        if rendered.returncode != 0:
            return False, f"render failed: {rendered.stderr.strip()}"
        if not rendered.stdout.strip():
            return False, "rendered nothing"
        stdin = rendered.stdout
    result = subprocess.run(
        check.command, cwd=cwd, input=stdin, capture_output=True, text=True, encoding="utf-8"
    )
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def run(checks: list[Check], cwd: Path) -> int:
    failed = 0
    for check in checks:
        passed, output = run_check(check, cwd)
        print(f"{'PASS' if passed else 'FAIL'} {check.name}")
        summary = [line for line in output.splitlines() if line.startswith("Summary:")]
        for line in summary if passed else output.splitlines():
            print(f"     {line}")
        failed += not passed
    print(f"{len(checks)} checks, {failed} failed")
    return 1 if failed else 0


def main() -> int:
    checks = plan(
        REPO_ROOT,
        helm=tools.find_tool("helm"),
        kubeconform=tools.find_tool("kubeconform"),
        actionlint=tools.find_tool("actionlint"),
    )
    return run(checks, REPO_ROOT)


if __name__ == "__main__":
    sys.exit(main())
