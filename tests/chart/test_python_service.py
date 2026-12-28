"""What the python-service chart must render. Written before the templates."""

import pytest

from rendering import HelmError, helm_template, load_yaml, of_kind, only

CHART = "charts/python-service"


def render(*args: str):
    return helm_template(CHART, *args)


def pod_spec(workload: dict) -> dict:
    return workload["spec"]["template"]["spec"]


def container(workload: dict) -> dict:
    containers = pod_spec(workload)["containers"]
    assert len(containers) == 1
    return containers[0]


# --- defaults ------------------------------------------------------------------------------


def test_defaults_render_a_deployment_a_service_and_a_service_account_only():
    kinds = sorted(doc["kind"] for doc in render())

    assert kinds == ["Deployment", "Service", "ServiceAccount"]


def test_resources_are_named_after_the_release():
    docs = render()

    assert {doc["metadata"]["name"] for doc in docs} == {"sample-api"}


def test_full_name_can_be_overridden():
    docs = render("--set", "fullnameOverride=orders")

    assert {doc["metadata"]["name"] for doc in docs} == {"orders"}


def test_service_selects_exactly_the_pods_of_the_deployment():
    docs = render()
    deployment = only(docs, "Deployment")
    service = only(docs, "Service")

    selector = deployment["spec"]["selector"]["matchLabels"]
    pod_labels = deployment["spec"]["template"]["metadata"]["labels"]

    assert service["spec"]["selector"] == selector
    assert selector.items() <= pod_labels.items()
    # The selector is immutable: nothing that changes between releases may be in it.
    assert set(selector) == {"app.kubernetes.io/name", "app.kubernetes.io/instance"}


def test_service_forwards_port_80_to_the_named_container_port():
    docs = render()
    port = only(docs, "Service")["spec"]["ports"][0]
    container_port = container(only(docs, "Deployment"))["ports"][0]

    assert (port["port"], port["targetPort"]) == (80, "http")
    assert (container_port["name"], container_port["containerPort"]) == ("http", 8000)


# --- image ---------------------------------------------------------------------------------


def test_image_tag_defaults_to_the_chart_app_version():
    app_version = load_yaml(f"{CHART}/Chart.yaml")["appVersion"]

    assert container(only(render(), "Deployment"))["image"] == f"sample-api:{app_version}"


def test_image_tag_can_be_set_per_environment():
    docs = render(
        "--set", "image.repository=registry.example/team/orders", "--set", "image.tag=1.4.2"
    )

    assert container(only(docs, "Deployment"))["image"] == "registry.example/team/orders:1.4.2"


def test_a_digest_wins_over_the_tag():
    digest = "sha256:" + "a" * 64

    docs = render("--set", "image.tag=1.4.2", "--set", f"image.digest={digest}")

    assert container(only(docs, "Deployment"))["image"] == f"sample-api@{digest}"


def test_the_running_version_is_passed_to_the_application():
    env = container(only(render("--set", "image.tag=1.4.2"), "Deployment"))["env"]

    assert {"name": "APP_VERSION", "value": "1.4.2"} in env


# --- configuration -------------------------------------------------------------------------


def test_plain_environment_variables_come_from_values():
    env = container(only(render("--set", "env.APP_ENVIRONMENT=dev"), "Deployment"))["env"]

    assert {"name": "APP_ENVIRONMENT", "value": "dev"} in env


def test_secrets_are_referenced_by_name_never_rendered():
    docs = render("--set", "envFromSecret=orders-credentials")

    assert of_kind(docs, "Secret") == []
    assert container(only(docs, "Deployment"))["envFrom"] == [
        {"secretRef": {"name": "orders-credentials"}}
    ]


def test_no_env_from_block_without_a_secret():
    assert "envFrom" not in container(only(render(), "Deployment"))


# --- probes and resources ------------------------------------------------------------------


def test_liveness_and_readiness_use_different_endpoints():
    app = container(only(render(), "Deployment"))

    assert app["livenessProbe"]["httpGet"] == {"path": "/healthz", "port": "http"}
    assert app["readinessProbe"]["httpGet"] == {"path": "/readyz", "port": "http"}


def test_a_startup_probe_protects_slow_starts_from_the_liveness_probe():
    startup = container(only(render(), "Deployment"))["startupProbe"]

    assert startup["httpGet"] == {"path": "/healthz", "port": "http"}
    assert startup["failureThreshold"] * startup["periodSeconds"] >= 30


def test_requests_and_a_memory_limit_are_set_by_default():
    resources = container(only(render(), "Deployment"))["resources"]

    assert set(resources["requests"]) == {"cpu", "memory"}
    assert "memory" in resources["limits"]
    # No CPU limit by default: it throttles instead of protecting. See ADR-0005.
    assert "cpu" not in resources["limits"]


# --- security ------------------------------------------------------------------------------


def assert_restricted(spec: dict) -> None:
    """The fields the Kubernetes "restricted" Pod Security Standard requires."""
    pod = spec["securityContext"]
    assert pod["runAsNonRoot"] is True
    assert pod["runAsUser"] > 0
    assert pod["seccompProfile"] == {"type": "RuntimeDefault"}
    for item in spec["containers"]:
        security = item["securityContext"]
        assert security["allowPrivilegeEscalation"] is False
        assert security["capabilities"] == {"drop": ["ALL"]}
        assert security["readOnlyRootFilesystem"] is True
    assert spec.get("hostNetwork") is not True
    for volume in spec.get("volumes", []):
        assert "hostPath" not in volume


def test_default_pod_meets_the_restricted_pod_security_standard():
    assert_restricted(pod_spec(only(render(), "Deployment")))


def test_read_only_root_filesystem_still_has_a_writable_tmp():
    deployment = only(render(), "Deployment")

    assert {"name": "tmp", "emptyDir": {}} in pod_spec(deployment)["volumes"]
    assert {"name": "tmp", "mountPath": "/tmp"} in container(deployment)["volumeMounts"]


def test_the_pod_gets_no_api_token_it_does_not_need():
    docs = render()

    assert pod_spec(only(docs, "Deployment"))["automountServiceAccountToken"] is False
    assert pod_spec(only(docs, "Deployment"))["serviceAccountName"] == "sample-api"
    assert only(docs, "ServiceAccount")["automountServiceAccountToken"] is False


def test_an_existing_service_account_can_be_used_instead():
    docs = render("--set", "serviceAccount.create=false", "--set", "serviceAccount.name=shared")

    assert of_kind(docs, "ServiceAccount") == []
    assert pod_spec(only(docs, "Deployment"))["serviceAccountName"] == "shared"


# --- replicas, autoscaling, disruption -----------------------------------------------------


def test_replica_count_is_rendered_when_autoscaling_is_off():
    assert only(render("--set", "replicaCount=3"), "Deployment")["spec"]["replicas"] == 3


def test_rolling_update_never_drops_below_the_desired_replicas():
    strategy = only(render(), "Deployment")["spec"]["strategy"]

    assert strategy == {
        "type": "RollingUpdate",
        "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0},
    }


def test_autoscaling_adds_an_hpa_and_stops_setting_replicas():
    docs = render("--set", "autoscaling.enabled=true")
    hpa = only(docs, "HorizontalPodAutoscaler")

    assert hpa["apiVersion"] == "autoscaling/v2"
    assert hpa["spec"]["scaleTargetRef"] == {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "name": "sample-api",
    }
    assert (hpa["spec"]["minReplicas"], hpa["spec"]["maxReplicas"]) == (2, 5)
    assert hpa["spec"]["metrics"][0]["resource"]["target"] == {
        "type": "Utilization",
        "averageUtilization": 70,
    }
    # Two owners of `replicas` (Git and the HPA) would fight on every sync.
    assert "replicas" not in only(docs, "Deployment")["spec"]


def test_a_pod_disruption_budget_is_opt_in_and_selects_the_pods():
    docs = render("--set", "podDisruptionBudget.enabled=true")
    budget = only(docs, "PodDisruptionBudget")

    assert budget["apiVersion"] == "policy/v1"
    assert budget["spec"]["minAvailable"] == 1
    assert budget["spec"]["selector"]["matchLabels"] == only(docs, "Service")["spec"]["selector"]


# --- canary switch (Argo Rollouts) ---------------------------------------------------------


def test_rollout_switch_replaces_the_deployment_with_a_canary_rollout():
    docs = render("--set", "rollout.enabled=true")
    rollout = only(docs, "Rollout")

    assert of_kind(docs, "Deployment") == []
    assert rollout["apiVersion"] == "argoproj.io/v1alpha1"
    assert rollout["spec"]["strategy"]["canary"]["steps"] == [
        {"setWeight": 20},
        {"pause": {}},
        {"setWeight": 50},
        {"pause": {"duration": "30s"}},
    ]
    assert "strategy" in rollout["spec"] and "rollingUpdate" not in rollout["spec"]["strategy"]


def test_rollout_runs_the_same_hardened_pod_as_the_deployment():
    deployment = only(render(), "Deployment")
    rollout = only(render("--set", "rollout.enabled=true"), "Rollout")

    assert rollout["spec"]["template"] == deployment["spec"]["template"]
    assert rollout["spec"]["selector"] == deployment["spec"]["selector"]


def test_hpa_targets_the_rollout_when_both_are_enabled():
    docs = render("--set", "rollout.enabled=true", "--set", "autoscaling.enabled=true")

    assert only(docs, "HorizontalPodAutoscaler")["spec"]["scaleTargetRef"] == {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Rollout",
        "name": "sample-api",
    }
    assert "replicas" not in only(docs, "Rollout")["spec"]


# --- the values schema catches mistakes before the cluster does ----------------------------


def test_a_misspelled_value_is_rejected():
    with pytest.raises(HelmError) as error:
        render("--set", "replicas=3")

    assert "replicas" in str(error.value)


def test_zero_replicas_is_rejected():
    with pytest.raises(HelmError) as error:
        render("--set", "replicaCount=0")

    assert "replicaCount" in str(error.value)


def test_a_malformed_digest_is_rejected():
    with pytest.raises(HelmError) as error:
        render("--set", "image.digest=latest")

    assert "digest" in str(error.value)


# --- environments and examples -------------------------------------------------------------


@pytest.mark.parametrize("environment", ["dev", "prod"])
def test_each_environment_renders_and_names_itself(environment):
    docs = render("--values", f"environments/{environment}/values.yaml")
    deployment = only(docs, "Deployment")

    assert {"name": "APP_ENVIRONMENT", "value": environment} in container(deployment)["env"]
    assert_restricted(pod_spec(deployment))
    # kind has no metrics server: an HPA there would report Degraded in Argo CD. See ADR-0006.
    assert of_kind(docs, "HorizontalPodAutoscaler") == []


def test_dev_is_one_replica_without_a_disruption_budget():
    docs = render("--values", "environments/dev/values.yaml")

    assert only(docs, "Deployment")["spec"]["replicas"] == 1
    assert of_kind(docs, "PodDisruptionBudget") == []


def test_prod_is_two_replicas_with_a_disruption_budget():
    docs = render("--values", "environments/prod/values.yaml")

    assert only(docs, "Deployment")["spec"]["replicas"] == 2
    assert only(docs, "PodDisruptionBudget")["spec"]["minAvailable"] == 1


def test_both_environments_pin_an_explicit_image_tag():
    for environment in ("dev", "prod"):
        tag = load_yaml(f"environments/{environment}/values.yaml")["image"]["tag"]
        assert tag and tag != "latest", environment


@pytest.mark.parametrize("example", ["values-autoscaling.yaml", "values-canary.yaml"])
def test_examples_render(example):
    assert render("--values", f"examples/{example}")
