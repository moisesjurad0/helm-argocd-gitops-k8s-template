# ADR-0002: App of apps rendered by a small Helm chart

**Status:** accepted.

**Context.** Something has to create one Argo CD `Application` per environment. The two usual
answers are the app of apps pattern and an `ApplicationSet`. The 2023 repository explored four
shapes of app of apps. Argo CD's own documentation now presents `ApplicationSet` first and
app of apps as the alternative.

**Decision.** Keep app of apps, as a chart (`gitops/root`) that renders an `AppProject` and one
`Application` per entry of `environments`. One hand-applied manifest,
`gitops/root-application.yaml`, points Argo CD at that chart and passes its own repository and
revision down through `$ARGOCD_APP_SOURCE_REPO_URL` and `$ARGOCD_APP_SOURCE_TARGET_REVISION`.

**Why.** The root is itself an Application: it is visible in Argo CD, and a change to the list of
environments is delivered through Git like everything else. A fork edits one line. CI points the
whole tree at the commit under test by changing only the root.

**Consequences.**

- App of apps is an admin tool: whoever can push to `gitops/` can create Applications. The
  children are confined by a dedicated `AppProject` instead of `default`.
- A Healthy root says nothing about its children: Argo CD has had no health check for the
  `Application` kind since 1.8. Checks must read each child.
- With many clusters or many environments, a generator beats a list. The same two Applications
  are written as an `ApplicationSet` in [examples/applicationset.yaml](../../examples/applicationset.yaml)
  for comparison; it is schema-validated but not deployed by CI.
