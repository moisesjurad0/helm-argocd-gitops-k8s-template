# DESIGN - build the GitOps template locally, unpublished

> Historical record of the build. The repository was published afterwards, on 2026-12-31.

- Status: **DESIGN**, written before any file of the template existed. Nothing outside this
  repository folder is changed by this plan.
- Measured on: 2026-12-28 (read-only queries against public release pages, registries and the
  2023 repository). No secret value was read or printed.
- Scope: a sample Python API with tests, one generic Helm chart, Argo CD app of apps with `dev`
  and `prod`, one GitHub Actions workflow, decision records and a README. Out of scope: publishing
  (remote, push, releases, container registry), a real cloud cluster, ingress, monitoring.
- Human input (2026-12-28): the go to **build** is given; the go to **publish** is not. No Docker,
  kind or WSL on the workstation; validate with `helm`, `kubeconform` and `actionlint` only.
- Labels: **MEASURED** = observed, with its command or source. **INFERRED** = reasoned, not observed.

## 1. AS-IS (measured)

| Piece | Measured state | Source | Kind |
|---|---|---|---|
| Origin repository (2023) | Four app-of-apps variants (`app-root`, `apph1`, `apph2`, `apph3`); every `Application` in project `default`; chart revisions floating (`HEAD`, `"*"`); no tests, no CI | `git ls-files`, `app-root/root_app.yaml` | MEASURED |
| Application chart written by the author in 2023 | None: `apph1` wraps an `Application`, `apph2` only declares a dependency | `apph1/HelmChart/templates`, `apph2/HelmChart/Chart.yaml` | MEASURED |
| Helm | Latest release `v4.3.3` (2026-12-06) | GitHub releases API | MEASURED |
| Argo CD | Latest release `v3.6.7` (2026-12-15); bundles Helm `4.3.3`; tested with Kubernetes 1.34 to 1.37 | releases API; `hack/tool-versions.sh`; `docs/operator-manual/tested-kubernetes-versions.md` at `v3.6.7` | MEASURED |
| Argo CD install | `kubectl apply --server-side --force-conflicts` is required (CRDs exceed the client-side annotation limit); `install.yaml` ships 6 Deployments and the `argocd-application-controller` StatefulSet | `docs/getting_started.md`, `manifests/install.yaml` at `v3.6.7` | MEASURED |
| kind | Latest `v0.33.0`; default node image `kindest/node:v1.37.0@sha256:a1ed56cf...` | release notes | MEASURED |
| `helm/kind-action` | `v1.15.2`, defaults to kind `v0.33.0` and kubectl `v1.37.1` | `action.yml` at the tag | MEASURED |
| kubeconform / actionlint | `v0.8.0` / `v1.7.12`, both publish SHA-256 checksum files | release assets | MEASURED |
| Base image | `python:3.14-slim` resolves to `sha256:6d1ef73b...` | registry manifest `HEAD` request | MEASURED |
| Workstation | Python 3.14 available; no container runtime may be started | `python --version`; owner constraint | MEASURED |

### 1.1 Known traps (all measured in Argo CD `v3.6.7` sources or docs)

1. **A root app that is Healthy says nothing about its children.** The health check for
   `argoproj.io/Application` was removed in Argo CD 1.8 (`docs/operator-manual/health.md`). The
   end-to-end job must read each child application, not the root.
2. **`CreateNamespace=true` is subject to the project's permissions.** The namespace task is added
   before the permission loop (`gitops-engine/pkg/sync/sync_context.go`, `autoCreateNamespace`
   then `permissionValidator`). A restrictive `AppProject` must allow `Namespace`.
3. **An HPA without a metrics source turns the application Degraded** after a two-minute grace
   period (`gitops-engine/pkg/health/health_hpa.go`, `FailedGetResourceMetric`). kind has no
   metrics server.
4. **The official docs now present ApplicationSet first** and app of apps as "alternative"
   (`docs/operator-manual/cluster-bootstrapping.md`).
5. Value files that start with `/` are resolved from the repository root (`docs/user-guide/helm.md`).
6. Helm parameters can read the build environment, for example `$ARGOCD_APP_SOURCE_REPO_URL`
   (`docs/user-guide/helm.md`, "Build Environment").

## 2. TO-BE

- `app/`: a small FastAPI service with liveness and readiness endpoints, tested.
- `charts/python-service/`: one chart for any Python HTTP service; secure defaults, probes,
  resources, optional HPA, PodDisruptionBudget and Argo Rollouts canary; values validated by a
  JSON schema.
- `environments/{dev,prod}/values.yaml`: the only thing that differs between environments.
- `gitops/`: one hand-applied root `Application` and a small chart that renders an `AppProject`
  and one `Application` per environment.
- `.github/workflows/ci.yml`: lint, tests, manifest validation, then a kind cluster with Argo CD
  that must reach Synced and Healthy for both environments.
- `scripts/`: the same checks runnable on a laptop with no cluster.
- `docs/adr/`, `README.md`, `docs/READING-GUIDE.md`.

### 2.1 Decisions incorporated

| # | Decision | Why | Alternative and its cost |
|---|---|---|---|
| T1 | App of apps rendered by a Helm chart | Continues the 2023 `apph1` pattern; the root is itself visible and managed in Argo CD; two environments do not need a generator | ApplicationSet: fewer lines for many environments, but the set itself is applied by hand. Kept as `examples/applicationset.yaml` |
| T2 | Child apps inherit repository and revision from the root through `$ARGOCD_APP_SOURCE_*` | A fork edits one line; CI points everything at the commit under test by changing only the root | Hard-coding the URL in every child: several places to forget |
| T3 | Dedicated `AppProject` instead of `default` | Limits the sample apps to this repository and two namespaces (trap 2 handled by allowing `Namespace`) | `default`: simpler, allows anything anywhere |
| T4 | Environments are directories on one branch | Promotion is a reviewed change to `environments/prod/values.yaml` | Branch per environment: drifts and needs merges |
| T5 | HPA is opt-in and off in both sample environments | Trap 3; when on, the chart omits `replicas` so Argo CD and the HPA do not fight | Installing a metrics server in kind: one more moving part that cannot be tested locally |
| T6 | Namespaces enforce Pod Security `restricted` | Makes the chart's `securityContext` verifiable by the cluster, not only by tests | No enforcement: a regression would go unnoticed |
| T7 | Canary is a chart switch that renders a `Rollout` instead of a `Deployment` | Stays small; same pod template | A separate chart or `workloadRef`: more files, and replica ownership conflicts |
| T8 | CLI tools pinned by version and SHA-256 in `tools.lock.json`; actions by commit SHA; node image and base image by digest | Reproducible checks, locally and in CI | Floating tags: what 2023 did |
| T9 | The image is built in CI and loaded into kind; no registry | Nothing is published without the owner's go | A publish workflow: needs the publish decision first |
| T10 | Chart and manifest checks are pytest tests that run `helm template` | Written before the manifests and red first; one test runner for app and chart | `helm-unittest` plugin: another tool to pin and install |

## 3. Contradictions between items

| Item A says | Item B says | Evidence that decides | Resolution |
|---|---|---|---|
| The proposal lists "app of apps before ApplicationSet" | Argo CD docs list ApplicationSet first | Trap 4 | Keep app of apps (T1), say so in ADR-0002, ship the ApplicationSet equivalent as an example |
| "HPA" is in the requested scope | Trap 3 makes an HPA unhealthy on kind | `health_hpa.go` | The chart supports it and tests render it; the sample environments leave it off (T5) |
| "Deploys on kind and checks Synced/Healthy" | No container runtime on the workstation | Owner constraint | The job is written and statically checked; it is reported as **not run** until published |

## 4. Execution plan (summary)

| Phase | What happens | Risk | Rollback |
|---|---|---|---|
| F1 | Sample API, tests first | low | `git revert` |
| F2 | Pinned tool installer and local validator, tests first | low | `git revert`; delete the temporary tools folder |
| F3 | Helm chart, render tests first | low | `git revert` |
| F4 | GitOps manifests, policy tests first | low | `git revert` |
| F5 | Workflow, policy tests first | medium (cannot be executed here) | `git revert` |
| F6 | Decision records, README, reading guide, close | low | `git revert` |

## 5. Deletion proposal

None. Nothing is deleted, in this repository or elsewhere.

## 6. Open decisions

| # | Question | Recommendation | Effect |
|---|---|---|---|
| D1 | Publish the repository? | Not decided here. Gate G1 in the Runbook | Until then the kind job is unverified |

## 7. "Design finished" rule

- [x] The Runbook can run without asking anything outside its gates.
- [x] Every step has action, gate, criterion, positive control and rollback.
- [x] Every contradiction between items is resolved with evidence.

## 8. Risks and what was not measured

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| The kind job fails on its first real run | medium / low | Static checks (actionlint, `bash -n`, policy tests); each wait prints state; a diagnostics step on failure |
| `kind load docker-image` rejects an image that carries a provenance attestation | low / medium (INFERRED from past reports) | Build with `--provenance=false` |
| The Dockerfile does not build | low / medium | Kept minimal; first verified by the kind job |
| A private repository cannot be cloned by Argo CD | certain if private | The job adds a short-lived read credential only when the repository is private |

Not measurable here: anything that needs a cluster or a container runtime (image build, Argo CD
sync, health, self-heal, Pod Security admission, canary steps).
