# EXECUTION-LOG - build the GitOps template locally, unpublished

> Historical record of the build. The repository was published afterwards, on 2026-12-31.

- Runbook: `RUNBOOK.md`. Design: `DESIGN.md`.
- Date: 2026-12-28, one session.
- Human decisions governing this run: go to build given; go to publish **not** given (gate G1).
- Labels: **MEASURED** (with command or file) / **INFERRED**.

## Overall status

| Phase | Status | One-line result |
|---|---|---|
| F1 Sample API | ok | 9 tests, red then green |
| F2 Pinned tools | ok | helm v4.3.3, kubeconform v0.8.0, actionlint v1.7.12 installed with SHA-256 verification |
| F3 Helm chart | ok | 36 render tests, lint clean, schemas valid |
| F4 GitOps manifests | ok | 25 policy tests, CRD schemas valid |
| F5 Workflow | ok for 5.1 and 5.2; **5.3 not run** (gate G1) | 14 policy tests, actionlint clean |
| F6 Documents and close | ok | 9 decision records, README, 5 document tests |

## Phase reports

### Phase 1 - sample API

- **Done:** 1.1, 1.2.
- **Evidence (MEASURED):** `pytest app/tests` failed with `ModuleNotFoundError: sample_api.main`,
  then `9 passed`. Positive control: with the readiness condition disabled,
  `test_readiness_is_refused_until_startup_has_finished` failed.
- **Deviations:** the test client dependency is `httpx2`, not `httpx`: the current Starlette
  warns that `httpx` is deprecated for its test client.
- **Pending:** `app/Dockerfile` was written but never built (no container runtime).

### Phase 2 - pinned tools and local validator

- **Done:** 2.1, 2.2.
- **Evidence (MEASURED):** tests red (`No module named 'tools'`), then green. Installing printed
  `sha256 ok` for the three tools; `helm version --short` = `v4.3.3`, `kubeconform -v` = `v0.8.0`,
  `actionlint -version` = `1.7.12`. The Linux and macOS archives of the lock were also
  downloaded, verified and extracted, so the platform CI uses is covered.
- **Incident:** see Incidents, TLS.
- **Deviations:** `scripts/validate.py` was written in phase 5, as planned, but `kubeconform`
  was already run by hand in phase 3.

### Phase 3 - Helm chart

- **Done:** 3.1, 3.2.
- **Evidence (MEASURED):** first red run `34 failed, 2 passed`: the two passing tests only
  expected "an error" and passed because the chart did not exist. They were tightened to name
  the rejected field; second red run `36 failed`. After the chart: `36 passed`.
  `helm lint --strict`: 0 failed. `kubeconform -strict`: defaults 3, dev 3, prod 4, autoscaling 5,
  canary 3 resources, all valid.
- **Positive controls:** `allowPrivilegeEscalation: true` in the defaults made 3 tests fail; a
  misspelled Deployment field made `kubeconform` exit 1.

### Phase 4 - GitOps manifests

- **Done:** 4.1, 4.2.
- **Evidence (MEASURED):** `19 failed` plus a collection error for the renderer, then `25 passed`.
  `kubeconform -strict` validated the rendered `AppProject` and two `Application`s, the root
  `Application` and the example `ApplicationSet` against pinned CRD schemas.
- **Positive control:** rendering without `repoURL` fails (a test asserts it).

### Phase 5 - workflow

- **Done:** 5.1, 5.2. **Not done: 5.3** (gate G1 not crossed).
- **Evidence (MEASURED):** `14 failed`, then `14 passed`; `actionlint` exit 0;
  `python scripts/validate.py`: `15 checks, 0 failed`; every `run:` block parses with `bash -n`.
- **Positive controls:** an unpinned action made the policy test fail; a workflow with a
  non-existent `needs` made `actionlint` exit 1.
- **Pending or inferred:** everything inside the `e2e-kind` job is unexecuted. INFERRED from
  documentation and source at Argo CD `v3.6.7`: namespace creation passes the project check
  because `Namespace` is allowed; `$ARGOCD_APP_SOURCE_*` is substituted in Helm parameters;
  the image loaded into kind is found by the kubelet.

### Phase 6 - documents and close

- **Done:** 6.1, 6.2.
- **Evidence (MEASURED):** document tests `5 failed`, then `5 passed`; positive control: an
  added broken link was reported. Every external link in the repository answered 200, except the
  ones that cannot: this repository's own URL (not published) and in-cluster addresses.
- **Deviations:** the reading guide is a section of the README instead of a separate
  `docs/READING-GUIDE.md`: one place to keep current.

## Incidents

| What happened (MEASURED) | Action taken | Result |
|---|---|---|
| A commit chained after a failed step recorded the chart tests before they were tightened | A follow-up commit tightened them; history kept as it happened | Both red commits are in the log |
| Python's bundled OpenSSL rejected `github.com` with "certificate has expired" on the build machine, while the operating system accepted it. The served chain was valid; the cause was not isolated (INFERRED: a stale certificate in the local store) | Verification was **not** disabled. `scripts/tools.py` now verifies through the operating system's trust store when `truststore` is installed, with a test | Downloads succeeded and matched the locked SHA-256 |

## Rollbacks executed

None.

## Final verification

| Acceptance criterion | Result | Evidence |
|---|---|---|
| Python lint | met | `ruff check .`, `ruff format --check .`: clean |
| All tests | met | `python -m pytest`: 116 passed, 0 skipped |
| Manifest validation | met | `python scripts/validate.py`: 15 checks, 0 failed (6 lint runs; 8 schema runs, 23 resources; actionlint) |
| kind job reaches Synced and Healthy | **not measurable here** | needs GitHub Actions; gate G1 |
| Image builds | **not measurable here** | no container runtime |

## Leftovers after the run

| Leftover | Owner | When |
|---|---|---|
| Decide whether to publish (G1). After the first green run of `e2e-kind`, update the status note and the "not verified" list in the README | Owner | Before publishing |
| Exercise the canary and the HPA in a cluster | Owner | After publishing |
| A workflow that publishes the image to a registry | Owner | With the publish decision |

## Lessons

- A test that only expects "some error" passes for the wrong reason while its subject does not
  exist. Assert on what the error names.
- Chaining a commit after a step that can fail records the wrong state. Commit only after the
  check's result is read.

## Addendum 2026-12-29 - the cluster job ran

Gate G1 was decided by the owner: a **private** GitHub repository, with the cluster test on
GitHub Actions and the run recorded. Everything above this addendum is the record of the
unpublished build and is left as it was; where it says "not run", this is what changed.

| Item | Result |
|---|---|
| Phase 5.3, `e2e-kind` | **ran** and passed: [run 52462535134](https://github.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/52462535134), commit `5503b01` |
| Image builds | built in the job |
| Both applications Synced and Healthy | yes, each read on its own, on the commit under test |
| Self-heal | yes: a deleted Service and a scaled Deployment were put back |
| A change in Git reaches the cluster | yes, through a local Git server (see the README for the limits) |
| Recording | terminal (asciinema) and Argo CD UI (screenshots), rendered to a GIF and a video |

Defects only a real cluster could show, each fixed with the failing run as its red:

1. The story pointed Argo CD at a commit SHA on the local Git server, so it never saw the next
   commit. It follows the branch now.
2. A plain file server ("dumb" HTTP) cannot be a Git remote for Argo CD: `failed to list refs:
   unexpected EOF`. `scripts/git_http_server.py` serves smart HTTP through `git http-backend`.
3. `apt-get install ffmpeg` stalled a run for ten minutes. ffmpeg comes from the pinned
   `imageio-ffmpeg` wheel and the browser is the runner's Chrome; the install step has a timeout.
4. Argo CD's UI prints the commit author's email; the UI recording replaces any email before it
   is painted.
5. A run failed once on `ImagePullBackOff` for Redis and passed when re-run. No code change.

Leftovers: the public-repository path of the workflow, the canary and the HPA in a cluster, and
publishing the image are still open (see the README).
