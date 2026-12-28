# ADR-0007: Canary is a switch that renders a Rollout instead of a Deployment

**Status:** accepted. Not exercised in a cluster yet.

**Context.** A Deployment's rolling update replaces pods until all run the new version; nobody
chooses what share of requests sees it. A canary sends a chosen share to the new version, waits,
and then continues or aborts.

**Decision.** `rollout.enabled: true` renders an Argo Rollouts `Rollout` with `canary` steps in
place of the Deployment. Both use the same pod template (one named template), so the canary runs
exactly the hardened pod. The HPA, when enabled, targets whichever workload is rendered.

**Consequences.**

- The cluster needs the Argo Rollouts controller and CRDs; the default path needs neither.
- Without a traffic router the weight is approximated by replica counts: with 5 replicas,
  `setWeight: 20` means one new pod and four old ones. Exact percentages need an ingress
  controller, a service mesh or Gateway API, which this template does not include.
- Switching an existing release from Deployment to Rollout replaces the workload; do it in a
  maintenance window or with a new release name.
