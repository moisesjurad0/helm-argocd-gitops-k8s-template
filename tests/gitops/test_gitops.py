"""Policy for the Argo CD manifests. Written before the manifests."""

import pytest

from rendering import REPO_ROOT, HelmError, helm_template, load_yaml, of_kind, only

ROOT_APPLICATION = "gitops/root-application.yaml"
ROOT_CHART = "gitops/root"
REPO_URL = "https://git.example/team/project.git"
REVISION = "0123456789abcdef0123456789abcdef01234567"
ENVIRONMENTS = {"dev": "sample-api-dev", "prod": "sample-api-prod"}


def render_root(*args: str):
    return helm_template(
        ROOT_CHART,
        "--set",
        f"repoURL={REPO_URL}",
        "--set",
        f"targetRevision={REVISION}",
        *args,
        release="sample-api-root",
        namespace="argocd",
    )


def applications() -> dict[str, dict]:
    return {app["metadata"]["name"]: app for app in of_kind(render_root(), "Application")}


# --- the one manifest applied by hand ------------------------------------------------------


def test_root_application_lives_in_the_argocd_namespace_and_renders_the_root_chart():
    root = load_yaml(ROOT_APPLICATION)

    assert (root["apiVersion"], root["kind"]) == ("argoproj.io/v1alpha1", "Application")
    assert root["metadata"]["namespace"] == "argocd"
    assert root["spec"]["source"]["path"] == ROOT_CHART
    assert root["spec"]["destination"]["namespace"] == "argocd"


def test_root_application_tracks_a_git_repository_and_a_named_branch():
    source = load_yaml(ROOT_APPLICATION)["spec"]["source"]

    assert source["repoURL"].startswith("https://") and source["repoURL"].endswith(".git")
    # A named branch, not HEAD: what is deployed never depends on the repository's default.
    assert source["targetRevision"] == "main"


def test_children_inherit_repository_and_revision_from_the_root():
    parameters = load_yaml(ROOT_APPLICATION)["spec"]["source"]["helm"]["parameters"]

    assert {"name": "repoURL", "value": "$ARGOCD_APP_SOURCE_REPO_URL"} in parameters
    assert {"name": "targetRevision", "value": "$ARGOCD_APP_SOURCE_TARGET_REVISION"} in parameters


def test_root_application_syncs_prunes_and_self_heals_on_its_own():
    root = load_yaml(ROOT_APPLICATION)

    assert root["spec"]["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True}
    # Deleting the root deletes what it created instead of orphaning it.
    assert "resources-finalizer.argocd.argoproj.io" in root["metadata"]["finalizers"]


# --- what the root chart renders -----------------------------------------------------------


def test_root_chart_renders_one_project_and_one_application_per_environment():
    docs = render_root()

    assert sorted(doc["kind"] for doc in docs) == ["AppProject", "Application", "Application"]
    assert set(applications()) == {"sample-api-dev", "sample-api-prod"}
    assert {doc["metadata"]["namespace"] for doc in docs} == {"argocd"}


def test_root_chart_refuses_to_render_without_a_repository():
    with pytest.raises(HelmError) as error:
        helm_template(ROOT_CHART, release="sample-api-root", namespace="argocd")

    assert "repoURL" in str(error.value)


@pytest.mark.parametrize(("environment", "namespace"), ENVIRONMENTS.items())
def test_each_application_deploys_the_chart_with_its_environment_values(environment, namespace):
    app = applications()[f"sample-api-{environment}"]
    source = app["spec"]["source"]

    assert source["repoURL"] == REPO_URL
    assert source["targetRevision"] == REVISION
    assert source["path"] == "charts/python-service"
    assert (REPO_ROOT / source["path"] / "Chart.yaml").is_file()
    assert source["helm"]["releaseName"] == "sample-api"
    # A leading "/" means "from the repository root" in Argo CD.
    assert source["helm"]["valueFiles"] == [f"/environments/{environment}/values.yaml"]
    assert (REPO_ROOT / "environments" / environment / "values.yaml").is_file()
    assert app["spec"]["destination"] == {
        "server": "https://kubernetes.default.svc",
        "namespace": namespace,
    }


@pytest.mark.parametrize("name", ["sample-api-dev", "sample-api-prod"])
def test_each_application_syncs_prunes_and_self_heals(name):
    app = applications()[name]

    assert app["spec"]["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True}
    assert "CreateNamespace=true" in app["spec"]["syncPolicy"]["syncOptions"]
    assert "resources-finalizer.argocd.argoproj.io" in app["metadata"]["finalizers"]


@pytest.mark.parametrize("name", ["sample-api-dev", "sample-api-prod"])
def test_each_namespace_enforces_the_restricted_pod_security_standard(name):
    labels = applications()[name]["spec"]["syncPolicy"]["managedNamespaceMetadata"]["labels"]

    assert labels["pod-security.kubernetes.io/enforce"] == "restricted"


def test_environments_never_share_a_namespace():
    namespaces = [app["spec"]["destination"]["namespace"] for app in applications().values()]

    assert len(set(namespaces)) == len(namespaces)


# --- the project is the security boundary --------------------------------------------------


def test_applications_do_not_use_the_default_project():
    project = only(render_root(), "AppProject")

    for app in applications().values():
        assert app["spec"]["project"] == project["metadata"]["name"] != "default"


def test_project_allows_only_this_repository_and_the_environment_namespaces():
    spec = only(render_root(), "AppProject")["spec"]

    assert spec["sourceRepos"] == [REPO_URL]
    assert spec["destinations"] == [
        {"server": "https://kubernetes.default.svc", "namespace": namespace}
        for namespace in ENVIRONMENTS.values()
    ]


def test_project_allows_no_cluster_scoped_resource_except_the_namespace_it_creates():
    spec = only(render_root(), "AppProject")["spec"]

    # CreateNamespace=true goes through the project's permission check, so Namespace
    # must be allowed; nothing else cluster-scoped is.
    assert spec["clusterResourceWhitelist"] == [{"group": "", "kind": "Namespace"}]


def test_project_is_created_before_the_applications_that_use_it():
    def wave(doc: dict) -> int:
        annotations = doc["metadata"].get("annotations", {})
        return int(annotations.get("argocd.argoproj.io/sync-wave", "0"))

    docs = render_root()

    assert wave(only(docs, "AppProject")) < min(wave(app) for app in of_kind(docs, "Application"))


def test_a_new_environment_is_one_entry_in_the_root_values(tmp_path):
    extra = tmp_path / "values.yaml"
    extra.write_text(
        "environments:\n"
        "  - {name: dev, namespace: sample-api-dev}\n"
        "  - {name: staging, namespace: sample-api-staging}\n",
        encoding="utf-8",
    )

    docs = render_root("--values", str(extra))

    assert {app["metadata"]["name"] for app in of_kind(docs, "Application")} == {
        "sample-api-dev",
        "sample-api-staging",
    }
    assert [d["namespace"] for d in only(docs, "AppProject")["spec"]["destinations"]] == [
        "sample-api-dev",
        "sample-api-staging",
    ]


# --- the ApplicationSet alternative stays equivalent ---------------------------------------


def test_applicationset_example_generates_the_same_environments():
    appset = load_yaml("examples/applicationset.yaml")

    assert (appset["apiVersion"], appset["kind"]) == ("argoproj.io/v1alpha1", "ApplicationSet")
    elements = appset["spec"]["generators"][0]["list"]["elements"]
    assert {item["environment"]: item["namespace"] for item in elements} == ENVIRONMENTS
    template = appset["spec"]["template"]["spec"]
    assert template["source"]["path"] == "charts/python-service"
    assert template["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True}
