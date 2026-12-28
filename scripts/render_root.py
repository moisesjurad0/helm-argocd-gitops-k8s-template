"""Print the root Application pointed at another repository and revision.

The CI job uses it to make Argo CD deploy the commit under test:

    python scripts/render_root.py --repo-url URL --revision SHA | kubectl apply -f -

Only ``spec.source.repoURL`` and ``spec.source.targetRevision`` change. The child
Applications follow, because the root passes its own source down to them.
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

import yaml

ROOT_APPLICATION = Path(__file__).resolve().parent.parent / "gitops" / "root-application.yaml"


def render(application: dict, repo_url: str, revision: str) -> dict:
    if not repo_url.strip() or not revision.strip():
        raise ValueError("repo_url and revision must not be empty")
    rendered = copy.deepcopy(application)
    rendered["spec"]["source"]["repoURL"] = repo_url.strip()
    rendered["spec"]["source"]["targetRevision"] = revision.strip()
    return rendered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-url", required=True, help="Git URL Argo CD can clone")
    parser.add_argument("--revision", required=True, help="branch, tag or commit SHA")
    args = parser.parse_args(argv)

    application = yaml.safe_load(ROOT_APPLICATION.read_text(encoding="utf-8"))
    yaml.safe_dump(render(application, args.repo_url, args.revision), sys.stdout, sort_keys=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
