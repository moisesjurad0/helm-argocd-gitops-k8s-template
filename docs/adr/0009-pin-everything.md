# ADR-0009: Pin everything that is downloaded

**Status:** accepted.

**Context.** The 2023 repository used `targetRevision: HEAD` and `"*"`: a sync on a different day
deployed something different.

**Decision.**

| What | Pinned by | Where |
|---|---|---|
| helm, kubeconform, actionlint | version and SHA-256 of the archive | `tools.lock.json` |
| GitHub Actions | full commit SHA, version as a comment | `.github/workflows/ci.yml` |
| kind node image, Python base image | digest | workflow, `app/Dockerfile` |
| Argo CD | release tag in the manifest URL | workflow |
| Kubernetes and CRD schemas | commit SHA of the schema repositories | `scripts/validate.py` |
| asciinema, agg | version and SHA-256 of the binary | `media.lock.json` |
| Python packages | exact versions | `requirements-dev.txt`, `requirements-media.txt`, `app/requirements.txt` |
| The application | an explicit `image.tag` per environment | `environments/*/values.yaml` |

`scripts/tools.py` refuses any archive whose SHA-256 differs from the lock and writes only the
tool's binary. Tests enforce the workflow pins.

**Consequences.** Upgrades are explicit diffs. Nothing updates itself, so the pins go stale: a
dependency bot is the usual companion and is not configured here. Python packages are pinned by
version, not by hash. Chrome, used to photograph the Argo CD UI, is the one on the runner image
and is not pinned.
