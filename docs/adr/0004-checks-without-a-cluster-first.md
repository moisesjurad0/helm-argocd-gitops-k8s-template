# ADR-0004: Checks that need no cluster come first, and are written before the manifests

**Status:** accepted.

**Context.** A cluster is slow feedback, and the machine this was written on cannot run one.

**Decision.** Three layers, cheapest first:

1. **Render tests** (`tests/`, pytest): run `helm template` and assert on the result. They were
   written before the templates and seen failing. They also hold policy for the Argo CD
   manifests and the workflow.
2. **Schema validation** (`scripts/validate.py`): `helm lint --strict`, then `kubeconform -strict`
   against Kubernetes and Argo CD schemas, and `actionlint`.
3. **A real cluster** (the `e2e-kind` job): kind, Argo CD, Synced and Healthy, a request to each
   environment, and a self-heal proof. It runs only in GitHub Actions.

**Consequences.** Layers 1 and 2 run anywhere in seconds, with the same script locally and in CI.
The validator treats a render that fails or prints nothing as a failure, so an empty input can
never pass. Layer 3 is the only proof that the cluster accepts the manifests. It has run: see the
[recorded run](https://github.com/moisesjurad0/helm-argocd-gitops-k8s-template/actions/runs/52462535134) and the README, which also says what it still does not cover.
