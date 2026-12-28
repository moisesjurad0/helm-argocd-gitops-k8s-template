# ADR-0008: No secrets in Git, and no published image yet

**Status:** accepted.

**Context.** GitOps makes the repository the source of truth, which tempts people to commit
secrets. Separately, a cluster needs to pull the image from somewhere.

**Decision.**

- The chart never renders a `Secret`. `envFromSecret` names one that already exists in the
  namespace, created by whatever the adopter uses (a secrets operator, a cloud secret store, or
  `kubectl` for a lab).
- This repository publishes no image. The CI job builds the sample image and loads it into the
  kind node, so the tag in `environments/*/values.yaml` is enough there. A test keeps the CI
  image name and those values equal.

**Consequences.** To deploy to a real cluster an adopter pushes the image to a registry and sets
`image.repository` (and ideally `image.digest`). A workflow that publishes to a registry is the
natural next step and was left out on purpose: publishing is the owner's decision.
