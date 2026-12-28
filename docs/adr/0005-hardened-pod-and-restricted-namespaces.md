# ADR-0005: Hardened pod by default, enforced by the namespace

**Status:** accepted.

**Context.** Security settings that are optional are usually missing.

**Decision.** The chart's defaults meet the Kubernetes "restricted" Pod Security Standard:
non-root user, `RuntimeDefault` seccomp, no privilege escalation, all capabilities dropped,
read-only root filesystem with an `emptyDir` at `/tmp`, and no service account token. Each
Application labels the namespace it creates with `pod-security.kubernetes.io/enforce: restricted`.

Resources: CPU and memory requests and a memory limit are set; there is no CPU limit by default,
because a CPU limit throttles a service that could have used idle CPU, while a memory limit
protects the node from a leak.

**Consequences.** A regression in the security context is caught twice: by a test, and by the
API server rejecting the pod. A service that truly needs more must say so in its values, in
review. Images must run as a non-root numeric user.
