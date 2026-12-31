# helm-argocd-gitops-k8s-template

A GitOps template for Python services on Kubernetes: **one Helm chart**, **Argo CD** keeping
`dev` and `prod` equal to what is in Git, and a **CI workflow** that checks every manifest and
then deploys the whole thing on a throwaway cluster.

Copy it, change a handful of values, and a Python HTTP service gets a hardened Deployment,
health probes, per-environment configuration and pull-based delivery.

> **Status.** Verified on GitHub Actions, not only on the author's machine. [This run](https://github.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/52462535134)
> built the image, created a kind cluster, installed Argo CD and deployed commit `5503b01` from
> this repository: `dev` and `prod` reached Synced and Healthy, each answered as its own
> environment, Argo CD undid two manual changes, and a commit pushed to a Git server reached the
> cluster with nothing applied by hand. [What is verified and what is not](#what-is-verified-and-what-is-not)
> says exactly what that covers and what it does not.

This is the continuation of a 2023 repository,
[k8s-argoCD-app-of-apps-definition](https://github.com/moisesjurad0/k8s-argoCD-app-of-apps-definition);
see [Origin and credits](#origin-and-credits).

## Demo

![Terminal recording of the CI run, one stage per screen: the root Application is applied, Argo CD syncs dev and prod until both are Healthy, each environment answers with its own name, a deleted Service and a scaled-up Deployment are put back by Argo CD, and a replica count committed to Git reaches the cluster.](docs/media/gitops-e2e.gif)

*Not staged: the CI job recorded its own terminal ([run 52462535134](https://github.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/52462535134), commit `5503b01`).
The same run photographed the Argo CD web UI, read anonymously in the throwaway cluster so that
no password exists to show:*

![Argo CD web UI listing sample-api-dev, sample-api-prod and sample-api-root, all Healthy and Synced.](docs/media/argocd-apps.png)

The whole recording, terminal and UI, is a [video](docs/media/gitops-e2e.mp4) (1920x1080, H.264,
1.61 MB). The GIF is 1276x864 px and 0.49 MB; open the file itself to read it at 100 %.
In the video, a red notice can flash in the Argo CD UI while the cluster is repointed at the local
Git server of stage 5 (Argo CD asks one address for a commit that only the other has); it clears
by itself and the run does not fail on it.

### Regenerate the recording

Every push to `main` records the run again and uploads it as the workflow artifact
`e2e-recording`: `e2e.cast` (the terminal), `ui/` (screenshots of the Argo CD UI) and `media/`
(what is rendered from them). To render it again from a downloaded artifact:

```bash
python -m pip install -r requirements-media.txt        # ffmpeg comes with it
python scripts/tools.py install --lock media.lock.json # agg, SHA-256 verified
python scripts/media.py render --cast e2e.cast --ui-frames ui --out docs/media
```

`render` refuses a GIF narrower than 1200 px or of 10 MB or more. To record on your own cluster
instead, run the story itself: `REPO_URL=<git url> REVISION=<commit> bash scripts/e2e.sh`
(it needs `kubectl`, `docker`, `git` and a cluster with Argo CD installed).

## Architecture

```mermaid
flowchart LR
    author([Change in Git]) --> repo

    subgraph repo[Git repository]
        direction TB
        chart[charts/python-service<br/>one chart for any Python service]
        envs[environments/dev and prod<br/>values that differ]
        rootchart[gitops/root<br/>app of apps]
    end

    repo -->|push or pull request| ci[GitHub Actions<br/>lint, tests, kubeconform<br/>then kind + Argo CD]

    subgraph cluster[Kubernetes cluster]
        direction TB
        subgraph argocd[namespace argocd]
            root[Application<br/>sample-api-root]
            project[AppProject<br/>sample-api]
            appdev[Application<br/>sample-api-dev]
            appprod[Application<br/>sample-api-prod]
        end
        nsdev[namespace sample-api-dev<br/>Deployment x1, Service]
        nsprod[namespace sample-api-prod<br/>Deployment x2, Service, PDB]
    end

    root -->|renders gitops/root| project
    root --> appdev
    root --> appprod
    appdev -->|chart + dev values| nsdev
    appprod -->|chart + prod values| nsprod
    argocd -.->|pulls, never pushed to| repo
```

How a change reaches the cluster:

1. You change a file (an image tag in `environments/prod/values.yaml`, a template, the list of
   environments) and merge it.
2. Argo CD, running inside the cluster, notices the new commit. Nothing outside the cluster has
   credentials to it.
3. The root Application re-renders `gitops/root`; each child Application re-renders the chart
   with its environment's values and applies the difference.
4. If someone changes the cluster by hand, Argo CD puts it back (`selfHeal`). If something is
   removed from Git, it is removed from the cluster (`prune`).

## What is in the repository

| Path | What it is |
|---|---|
| `app/` | A small FastAPI service with `/healthz` and `/readyz`, its tests and its Dockerfile. Invented sample data. |
| `charts/python-service/` | The chart: Deployment or Rollout, Service, ServiceAccount, optional HPA and PodDisruptionBudget. Values are checked by a JSON schema. |
| `environments/` | `dev/values.yaml` and `prod/values.yaml`: only what differs between environments. |
| `gitops/` | `root-application.yaml` (the one manifest applied by hand) and `root/`, a chart that renders the AppProject and one Application per environment. |
| `examples/` | Values for autoscaling and canary, and the ApplicationSet equivalent of `gitops/root`. |
| `scripts/` | `tools.py` (pinned tools, SHA-256 verified), `validate.py` (all manifest checks), `render_root.py` (used by CI). `e2e.sh` is the cluster proof as a story; `record_e2e.sh`, `ui_capture.py`, `media.py` and `git_http_server.py` record it and render the demo. |
| `tests/` | Render tests for the chart, policy tests for the Argo CD manifests, the workflow and the documents, and tests of the recording pipeline. |
| `docs/media/` | The GIF, the video and the Argo CD UI still of the demo, all produced by CI. |
| `.github/workflows/ci.yml` | `checks` (no cluster) and `e2e-kind` (kind + Argo CD, recorded). |
| `docs/adr/` | Nine short decision records. |
| `plans/` | The design, runbook and execution log of the build itself. |

## Quick start

### Run the checks (no cluster, no Docker)

Requires Python 3.11 or newer. Nothing is installed system-wide.

```bash
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python scripts/tools.py install                # helm, kubeconform, actionlint into .tools/
python -m pytest                               # API, chart rendering, GitOps and workflow policy
python scripts/validate.py                     # helm lint, kubeconform, actionlint
```

### Deploy to a cluster

These steps are what `scripts/e2e.sh` does in CI, which is where they were verified (see the
[Demo](#demo)). The author has not typed them by hand on a laptop.

```bash
# 1. A cluster with Argo CD (pin the version you install).
kubectl create namespace argocd
kubectl apply --namespace argocd --server-side --force-conflicts \
  --filename https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.7/manifests/install.yaml

# 2. An image the cluster can pull. On kind: build it and load it.
docker build --tag sample-api:0.1.0 app
kind load docker-image sample-api:0.1.0

# 3. The only manual apply. Argo CD creates the project, both Applications and both namespaces.
kubectl apply --filename gitops/root-application.yaml
kubectl --namespace argocd get applications --watch
```

Argo CD must be able to clone the repository named in `gitops/root-application.yaml`: a public
repository, or a private one with a repository credential configured in Argo CD.

## Reading guide

In this order, about fifteen minutes:

1. [`gitops/root-application.yaml`](gitops/root-application.yaml): the entry point. One
   Application that passes its own repository and revision to its children.
2. [`gitops/root/templates/applications.yaml`](gitops/root/templates/applications.yaml): one
   Application per environment: automated sync, prune, self-heal, namespace creation, Pod
   Security label. Then [`project.yaml`](gitops/root/templates/project.yaml): what those
   Applications are allowed to touch.
3. [`environments/dev/values.yaml`](environments/dev/values.yaml) next to
   [`environments/prod/values.yaml`](environments/prod/values.yaml): the whole difference
   between environments.
4. [`charts/python-service/values.yaml`](charts/python-service/values.yaml): every knob, with
   the reason for each default.
5. [`charts/python-service/templates/_helpers.tpl`](charts/python-service/templates/_helpers.tpl)
   and [`workload.yaml`](charts/python-service/templates/workload.yaml): one pod template, two
   workload shapes (Deployment or Rollout).
6. [`tests/chart/test_python_service.py`](tests/chart/test_python_service.py): the chart's
   contract in plain assertions. [`tests/gitops/test_gitops.py`](tests/gitops/test_gitops.py)
   does the same for Argo CD.
7. [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and [`scripts/e2e.sh`](scripts/e2e.sh):
   the `e2e-kind` job and the story it runs are the proof that it works end to end.
8. [`app/sample_api/main.py`](app/sample_api/main.py): why liveness and readiness are two
   endpoints.
9. [`docs/adr/`](docs/adr/): why each choice was made.

## How to adapt it to your project

1. **Repository.** In `gitops/root-application.yaml` change `repoURL` (one line). The child
   Applications and the AppProject follow it.
2. **Names.** In `gitops/root/values.yaml` set `app.name`, `project` and the namespace of each
   environment. Adding an environment is one entry there plus `environments/<name>/values.yaml`.
3. **Your service.** Replace `app/` with your code, or delete it if the image is built elsewhere.
   The chart expects one HTTP port (`containerPort`) and two endpoints: liveness and readiness
   (`probes.*.path`). The image must run as a non-root numeric user.
4. **Image.** In `environments/*/values.yaml` set `image.repository` to your registry and
   `image.tag` per environment. Update `IMAGE` in the workflow; a test fails if they diverge.
5. **Configuration.** Plain settings go in `env`. Secrets do not go in Git: create the Secret in
   the namespace and name it in `envFromSecret`.
6. **Optional pieces.** Autoscaling needs a metrics server
   ([example](examples/values-autoscaling.yaml)). Canary needs Argo Rollouts
   ([example](examples/values-canary.yaml)). Exposing the Service outside the cluster (Ingress,
   Gateway API) depends on the cluster and is not included.

To check your changes, run the two commands of the quick start again: the render tests and the
validator read your values files.

### Canary instead of rolling update

With `rollout.enabled: true` the chart renders an Argo Rollouts `Rollout` with the steps from
`rollout.steps` instead of a Deployment. A release then goes like this:

```bash
kubectl argo rollouts get rollout sample-api --watch   # stops at the first pause (weight 20)
kubectl argo rollouts promote sample-api               # continue
kubectl argo rollouts abort sample-api                 # or go back to the stable version
```

Without a traffic router the weight is approximated with replica counts. See
[ADR-0007](docs/adr/0007-canary-as-a-chart-switch.md).

## What is verified and what is not

### On GitHub Actions: run [52462535134](https://github.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/52462535134), commit `5503b01`

`scripts/e2e.sh` ran on a kind cluster (Kubernetes 1.37) with Argo CD v3.6.7. Every line is
something the script asserts; the recording above is the same run.

| What | How it is checked | Result |
|---|---|---|
| `app/Dockerfile` builds, and kind runs the image | `docker build`, `kind load`, pods Running | passed |
| Argo CD installs from the pinned release | rollout of its controller, repo server and Redis | passed |
| Argo CD can read this repository (it was private at that run) | a read-only credential made from the job's own token and given to the cluster only | passed |
| `dev` and `prod` are Synced and Healthy on the commit under test | each Application read on its own, with its revision | passed |
| The Pod Security `restricted` namespaces accept the pods | the pods reach Running | passed |
| Each environment answers as itself | `GET /readyz`, then `GET /` must say `dev` or `prod` | passed |
| Self-heal | a Service deleted by hand comes back; `prod` scaled to 5 returns to 2 | passed |
| A change in Git reaches the cluster | a replica count committed to a Git server, Argo CD asked to look, `prod` ends with 3 ready replicas | passed |
| The recording is sharp and small | the render refuses a GIF under 1200 px or of 10 MB or more | 1276x864, 0.49 MB |

Since the repository is public, [run 52999608834](https://github.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/52999608834)
(commit `6afd705`) passed with the credential step skipped, so Argo CD read the repository anonymously.

### On the author's machine (Windows, pinned tools, Python 3.14)

| Check | Command | Result |
|---|---|---|
| Sample API behaviour | `pytest app/tests` | 9 passed |
| Chart renders what its tests specify | `pytest tests/chart` | 36 passed |
| Argo CD manifests follow the policy | `pytest tests/gitops` | 25 passed |
| Workflow and story policy, shell syntax (`bash -n`) | `pytest tests/ci` | 29 passed |
| Tool installer, validator, Git server, recording pipeline, documents | `pytest tests/tooling tests/media tests/docs` | 60 passed |
| Charts lint clean | `helm lint --strict` (6 runs) | 0 failed |
| Rendered manifests are valid for Kubernetes 1.37 and the Argo CD and Argo Rollouts CRDs | `kubeconform -strict` (8 runs, 23 resources) | 0 invalid, 0 errors |
| Workflow file and shell scripts | `actionlint`, `shellcheck scripts/*.sh` | no findings |
| Python style | `ruff check`, `ruff format --check` | clean |

Each test was seen failing before its code or manifest existed. Selected checks were also
mutated to confirm they can fail (a weakened security context, an unpinned action, an invalid
Kubernetes field, a broken workflow). Running the story on a real cluster found three defects
that no local check could: the first version followed a Git commit instead of a branch, a plain
file server cannot be used as a Git remote for Argo CD, and distribution packages stalled a run.

**Not verified:**

- The change in Git is committed to a **local Git server** in the job, not to GitHub, and Argo
  CD is told to look at once (the trigger a webhook would pull) instead of waiting for its poll.
  The moment Argo CD is pointed at that server, the cluster no longer follows GitHub.
- The canary (`Rollout`) and the HPA have only been rendered and schema-validated.
- No cloud cluster has been used, and no image is published to a registry (kind loads it).
- Argo CD's first image pulls are not always quick: one run stalled on a Redis image pull and
  passed when the failed job was re-run.

## Pinned versions

| Component | Version |
|---|---|
| Helm | v4.3.3 |
| Argo CD | v3.6.7 |
| kind / node image | v0.33.0 / Kubernetes v1.37.0 (by digest) |
| kubeconform | v0.8.0 |
| actionlint | v1.7.12 |
| Python base image | 3.14-slim (by digest) |
| `actions/checkout`, `actions/setup-python`, `helm/kind-action`, `actions/upload-artifact` | v7.0.1, v7.1.0, v1.15.2, v7.0.2 (by commit SHA) |
| asciinema / agg (recording) | v3.2.1 / v1.9.0 (SHA-256 in `media.lock.json`) |
| Playwright / imageio-ffmpeg (recording) | 1.66.1 / 0.8.2 (`requirements-media.txt`) |

## Decisions

- [ADR-0001](docs/adr/0001-one-generic-chart-for-python-services.md): one generic chart for Python services
- [ADR-0002](docs/adr/0002-app-of-apps-rendered-by-helm.md): app of apps rendered by a small Helm chart
- [ADR-0003](docs/adr/0003-environments-as-directories.md): environments are directories on one branch
- [ADR-0004](docs/adr/0004-checks-without-a-cluster-first.md): checks that need no cluster come first
- [ADR-0005](docs/adr/0005-hardened-pod-and-restricted-namespaces.md): hardened pod, enforced by the namespace
- [ADR-0006](docs/adr/0006-autoscaling-is-opt-in.md): autoscaling is opt-in
- [ADR-0007](docs/adr/0007-canary-as-a-chart-switch.md): canary as a chart switch
- [ADR-0008](docs/adr/0008-no-secrets-and-no-registry-in-git.md): no secrets in Git, no published image yet
- [ADR-0009](docs/adr/0009-pin-everything.md): pin everything that is downloaded

## Origin and credits

**Origin.** In August 2023 the author practised GitOps on a local cluster in
[k8s-argoCD-app-of-apps-definition](https://github.com/moisesjurad0/k8s-argoCD-app-of-apps-definition):
four ways of writing an app of apps, composing third-party charts. That repository stays as it
is. This one keeps its idea (a root Application that creates the others, as in its `apph1`
variant) and adds what it lacked:

| 2023 | Here |
|---|---|
| Third-party charts only | An application chart written for this repository |
| `targetRevision: HEAD` and `"*"` | Every version pinned |
| Project `default` | A dedicated AppProject limited to one repository and two namespaces |
| No tests, no CI | Tests written first, schema validation, and a cluster job |
| One environment | `dev` and `prod` from the same chart |

**Third-party charts composed by the 2023 repository** (none of them is used here):
[kube-prometheus-stack](https://github.com/prometheus-community/helm-charts) and
prometheus-mongodb-exporter by the Prometheus community,
the MongoDB [community-operator and sample-app](https://github.com/mongodb/helm-charts) charts,
[mongo-express](https://github.com/cowboysysop/charts) by cowboysysop, and
[ingress-nginx](https://github.com/kubernetes/ingress-nginx). Its plain MongoDB manifests came
from Nana Janashia's tutorial repository, as that README says.

**Tools this template stands on:** [Helm](https://helm.sh), [Argo CD](https://argo-cd.readthedocs.io)
and [Argo Rollouts](https://argo-rollouts.readthedocs.io), [kind](https://kind.sigs.k8s.io) and
[helm/kind-action](https://github.com/helm/kind-action), [kubeconform](https://github.com/yannh/kubeconform)
with the [kubernetes-json-schema](https://github.com/yannh/kubernetes-json-schema) and
[CRDs-catalog](https://github.com/datreeio/CRDs-catalog) schemas, [actionlint](https://github.com/rhysd/actionlint),
[FastAPI](https://fastapi.tiangolo.com) and [pytest](https://pytest.org). The app of apps pattern
is described in the Argo CD documentation on cluster bootstrapping.

## License

[MIT](LICENSE).
