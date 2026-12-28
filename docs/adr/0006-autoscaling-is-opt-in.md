# ADR-0006: Autoscaling is opt-in and off in the sample environments

**Status:** accepted.

**Context.** A HorizontalPodAutoscaler needs a metrics source. A kind cluster has none. Argo CD
reports an HPA that cannot read metrics as Degraded after a two-minute grace period
(`health_hpa.go`, reason `FailedGetResourceMetric`), which would fail the end-to-end job for a
reason unrelated to the template.

**Decision.** `autoscaling.enabled` is `false` by default and in `dev` and `prod`. `prod` uses
two fixed replicas and a PodDisruptionBudget. When autoscaling is on, the chart stops rendering
`replicas`.

**Why `replicas` disappears.** With Argo CD's self-heal, a `replicas` value in Git and an HPA
would both own the same field: the HPA scales up, Argo CD scales back down, forever.

**Consequences.** Autoscaling is rendered and schema-validated
([examples/values-autoscaling.yaml](../../examples/values-autoscaling.yaml)) but has not run in
a cluster.
