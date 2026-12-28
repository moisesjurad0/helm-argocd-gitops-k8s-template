"""A deliberately small API: the subject of this repository is how it is delivered.

Two endpoints matter to Kubernetes:

- ``/healthz`` (liveness): the process can answer. Failing it restarts the container.
- ``/readyz`` (readiness): startup has finished. Failing it only removes the pod from the Service.
"""

import os
import socket
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

# Invented sample data. A real service would read its own store here.
CATALOGUE = (
    {"id": 1, "name": "Juniper desk lamp", "category": "lighting", "in_stock": True},
    {"id": 2, "name": "Basalt bookend", "category": "storage", "in_stock": True},
    {"id": 3, "name": "Larch pen tray", "category": "storage", "in_stock": False},
)


def create_app() -> FastAPI:
    state = {"ready": False}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Warm-up work (connections, caches) belongs here; readiness follows it.
        state["ready"] = True
        yield
        state["ready"] = False

    app = FastAPI(title="sample-api", lifespan=lifespan)

    @app.get("/")
    def root() -> dict:
        return {
            "service": "sample-api",
            "version": os.getenv("APP_VERSION", "dev"),
            "environment": os.getenv("APP_ENVIRONMENT", "local"),
            "instance": socket.gethostname(),
        }

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        if not state["ready"]:
            return JSONResponse({"status": "starting"}, status_code=503)
        return JSONResponse({"status": "ready"})

    @app.get("/items")
    def list_items() -> list[dict]:
        return list(CATALOGUE)

    @app.get("/items/{item_id}")
    def get_item(item_id: int) -> dict:
        for item in CATALOGUE:
            if item["id"] == item_id:
                return item
        raise HTTPException(status_code=404, detail=f"item {item_id} not found")

    return app


app = create_app()
