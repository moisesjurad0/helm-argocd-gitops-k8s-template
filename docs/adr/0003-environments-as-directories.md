# ADR-0003: Environments are directories on one branch

**Status:** accepted.

**Context.** `dev` and `prod` must differ in a few values and nothing else.

**Decision.** One branch. `environments/<name>/values.yaml` holds only what differs from the
chart defaults, and each Application reads its own file. Promotion to `prod` is a reviewed
change to `image.tag` in `environments/prod/values.yaml`.

**Consequences.** The difference between environments is one small diff, readable in a pull
request. Both environments get chart changes at the same commit; to stage a chart change, pin an
Application's `targetRevision` to a tag. A branch per environment was rejected: branches drift
and promotion becomes a merge with conflicts.
