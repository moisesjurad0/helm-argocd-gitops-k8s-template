# ADR-0001: One generic chart for Python services

**Status:** accepted.

**Context.** The 2023 repository only composed third-party charts; it had no application chart
of its own. Small Python HTTP services look alike on Kubernetes: one container, one port, two
health endpoints, a few environment variables.

**Decision.** Ship one chart, `charts/python-service`, and make each service a values file. The
chart's surface is small and closed: `values.schema.json` rejects unknown keys, so a misspelled
value fails `helm lint` and `helm template` instead of being silently ignored.

**Consequences.** A new service is a values file, not a copy of templates. A service that needs
something the chart does not model (a sidecar, a second port, a StatefulSet) needs a chart
change or its own chart; that is deliberate, and the schema makes the limit visible.
