"""Behaviour of the sample API, through its public HTTP interface."""

import pytest
from fastapi.testclient import TestClient

from sample_api.main import create_app


@pytest.fixture
def client():
    # Entering the context manager runs the application startup, as a real server does.
    with TestClient(create_app()) as started:
        yield started


def test_root_reports_version_and_environment_from_the_container_environment(client, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    monkeypatch.setenv("APP_ENVIRONMENT", "prod")

    body = client.get("/").json()

    assert body["service"] == "sample-api"
    assert body["version"] == "1.2.3"
    assert body["environment"] == "prod"
    assert body["instance"]


def test_root_has_defaults_when_nothing_is_configured(client, monkeypatch):
    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("APP_ENVIRONMENT", raising=False)

    body = client.get("/").json()

    assert body["version"] == "dev"
    assert body["environment"] == "local"


def test_liveness_answers_as_soon_as_the_process_serves_requests():
    not_started = TestClient(create_app())  # no startup: the app is alive but not ready

    response = not_started.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_is_refused_until_startup_has_finished():
    not_started = TestClient(create_app())

    response = not_started.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"status": "starting"}


def test_readiness_is_ok_after_startup(client):
    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_items_lists_the_invented_catalogue(client):
    items = client.get("/items").json()

    assert len(items) == 3
    assert {"id", "name", "category", "in_stock"} == set(items[0])
    assert [item["id"] for item in items] == [1, 2, 3]


def test_one_item_is_returned_by_id(client):
    response = client.get("/items/2")

    assert response.status_code == 200
    assert response.json()["id"] == 2


def test_unknown_item_is_a_404_with_a_message(client):
    response = client.get("/items/99")

    assert response.status_code == 404
    assert response.json() == {"detail": "item 99 not found"}


def test_item_id_must_be_a_number(client):
    assert client.get("/items/abc").status_code == 422
