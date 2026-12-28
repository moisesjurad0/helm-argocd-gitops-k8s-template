# helm-argocd-gitops-k8s-template

A GitOps template for Python services on Kubernetes: **one Helm chart**, **Argo CD** keeping
`dev` and `prod` equal to what is in Git, and a **CI workflow** that checks every manifest and
then deploys the whole thing on a throwaway cluster.

Copy it, change a handful of values, and a Python HTTP service gets a hardened Deployment,
health probes, per-environment configuration and pull-based delivery.

> **Status.** Every check that needs no cluster passes on the author's machine (see
> [What is verified and what is not](#what-is-verified-and-what-is-not)). The job that creates a
> kind cluster and waits for Argo CD **has not run yet**: it only runs on GitHub Actions and this
> repository has not been pushed. Treat it as written and statically checked, not as proven.

This is a personal practice project. It is the continuation of a 2023 repository,
[k8s-argoCD-app-of-apps-definition](https://github.com/moisesjurad0/k8s-argoCD-app-of-apps-definition);
see [Origin and credits](#origin-and-credits).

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
| `scripts/` | `tools.py` (pinned tools, SHA-256 verified), `validate.py` (all manifest checks), `render_root.py` (used by CI). |
| `tests/` | Render tests for the chart, policy tests for the Argo CD manifests, the workflow and the documents. |
| `.github/workflows/ci.yml` | `checks` (no cluster) and `e2e-kind` (kind + Argo CD). |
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

These steps are what the CI job automates. They have not been run by hand by the author.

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
7. [`.github/workflows/ci.yml`](.github/workflows/ci.yml): the `e2e-kind` job is the proof that
   it works end to end.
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

Verified on 2026-12-28 on a Windows machine, with the pinned tools and Python 3.14:

| Check | Command | Result |
|---|---|---|
| Sample API behaviour | `pytest app/tests` | 9 passed |
| Chart renders what its tests specify | `pytest tests/chart` | 36 passed |
| Argo CD manifests follow the policy | `pytest tests/gitops` | 25 passed |
| Workflow policy and shell syntax (`bash -n`) | `pytest tests/ci` | 14 passed |
| Tool installer, validator, documents | `pytest tests/tooling tests/docs` | 32 passed |
| Charts lint clean | `helm lint --strict` (6 runs) | 0 failed |
| Rendered manifests are valid for Kubernetes 1.37 and the Argo CD and Argo Rollouts CRDs | `kubeconform -strict` (8 runs, 23 resources) | 0 invalid, 0 errors |
| Workflow file | `actionlint` | no findings |
| Python style | `ruff check`, `ruff format --check` | clean |

Each test was seen failing before its code or manifest existed. Selected checks were also
mutated to confirm they can fail (a weakened security context, an unpinned action, an invalid
Kubernetes field, a broken workflow).

**Not verified** (needs a container runtime or a cluster, which the author's machine cannot run):

- `app/Dockerfile` has never been built.
- The `e2e-kind` job has never run: Argo CD installing, both Applications reaching Synced and
  Healthy, the Pod Security admission, the request to each environment, the self-heal step, and
  the step that gives Argo CD a read credential when the repository is private.
- The canary (`Rollout`) and the HPA have only been rendered and schema-validated.
- No cloud cluster has been used.

## Pinned versions

| Component | Version |
|---|---|
| Helm | v4.3.3 |
| Argo CD | v3.6.7 |
| kind / node image | v0.33.0 / Kubernetes v1.37.0 (by digest) |
| kubeconform | v0.8.0 |
| actionlint | v1.7.12 |
| Python base image | 3.14-slim (by digest) |
| `actions/checkout`, `actions/setup-python`, `helm/kind-action` | v7.0.1, v7.1.0, v1.15.2 (by commit SHA) |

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
