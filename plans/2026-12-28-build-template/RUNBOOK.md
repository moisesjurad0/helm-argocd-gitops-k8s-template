# RUNBOOK - build the GitOps template locally, unpublished

> Historical record of the build. The repository was published afterwards, on 2026-12-31.

- Source design: `DESIGN.md` (go to build given on 2026-12-28).
- Who executes: one agent. Who approves the gates: the repository owner.
- Log: `EXECUTION-LOG.md` (one report per phase).

## Rules of this execution

- Writes happen only inside this repository folder and one temporary directory outside it
  (tools, virtual environment, caches). Nothing is installed system-wide.
- No container runtime, kind or WSL is started.
- No remote is added, nothing is pushed.
- Code follows red, green, refactor: the failing test is run and committed before the code.
- A check that could not run is reported as "not run", never as passed.

## Declared human gates

| Id | Before | What is approved | Who |
|---|---|---|---|
| G1 | Adding a remote, pushing, making the repository public, publishing an image | Publishing this repository under the owner's account | Owner |

G1 is **not** crossed by this run.

## Steps

Format: **action · gate · criterion · positive control · rollback**.

### Phase 1 - sample API

| # | Action | Gate | Success criterion | Positive control | Rollback |
|---|---|---|---|---|---|
| 1.1 | Write `app/tests/test_api.py` | none | `pytest app/tests` fails because the module is missing | The failure names `sample_api` | `git revert` |
| 1.2 | Write `app/sample_api/main.py`, `Dockerfile` | none | `pytest app/tests` passes | Break one assertion's subject (readiness) and see it fail | `git revert` |

### Phase 2 - pinned tools and local validator

| # | Action | Gate | Success criterion | Positive control | Rollback |
|---|---|---|---|---|---|
| 2.1 | Tests for `scripts/tools.py` (asset selection, checksum refusal, extraction) | none | red: module missing | n/a | `git revert` |
| 2.2 | `tools.lock.json` + `scripts/tools.py`; install into the temporary directory | none | tests green; `helm version`, `kubeconform -v`, `actionlint -version` print the pinned versions | A tampered archive is refused by a test | `git revert`; remove the tools folder |

### Phase 3 - Helm chart

| # | Action | Gate | Success criterion | Positive control | Rollback |
|---|---|---|---|---|---|
| 3.1 | `tests/chart/` render tests | none | red: chart missing | n/a | `git revert` |
| 3.2 | `charts/python-service/`, `environments/`, `examples/` | none | tests green; `helm lint --strict` clean; kubeconform strict: 0 invalid, 0 errors | The schema test proves a misspelled value is rejected; mutate one security field and see a test fail | `git revert` |

### Phase 4 - GitOps manifests

| # | Action | Gate | Success criterion | Positive control | Rollback |
|---|---|---|---|---|---|
| 4.1 | `tests/gitops/` policy tests, `scripts/render_root.py` tests | none | red | n/a | `git revert` |
| 4.2 | `gitops/root-application.yaml`, `gitops/root/`, `examples/applicationset.yaml`, `scripts/render_root.py` | none | tests green; kubeconform validates `Application`, `AppProject`, `ApplicationSet` against pinned CRD schemas | Rendering without `repoURL` fails | `git revert` |

### Phase 5 - workflow

| # | Action | Gate | Success criterion | Positive control | Rollback |
|---|---|---|---|---|---|
| 5.1 | `tests/ci/` policy tests (actions pinned by SHA, image matches the values, shell blocks parse) | none | red | n/a | `git revert` |
| 5.2 | `.github/workflows/ci.yml`, `scripts/validate.py` | none | tests green; `actionlint` exits 0; `scripts/validate.py` exits 0 | Introduce an unpinned action and see the policy test fail | `git revert` |
| 5.3 | Run the kind job | **G1** | both applications Synced and Healthy | the job's self-heal step | n/a |

Step 5.3 stays **not run** in this execution.

### Phase 6 - documents and close

| # | Action | Gate | Success criterion | Positive control | Rollback |
|---|---|---|---|---|---|
| 6.1 | `docs/adr/`, `README.md`, `docs/READING-GUIDE.md` | none | every relative link resolves to a file; the README does not state that the kind job passes | A link check script lists zero broken links | `git revert` |
| 6.2 | Full local run: lint, tests, validator; fill `EXECUTION-LOG.md` | none | all green, results copied into the log | n/a | n/a |

## Rollback criterion

Every step is a commit in a repository with no remote: any step is undone with `git revert`, and
the whole run by deleting the folder. Nothing else is touched.

## After close (explicit leftovers)

- Gate G1 and step 5.3.
- A cloud cluster run and the canary exercised in a cluster.
