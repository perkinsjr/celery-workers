#!/usr/bin/env python3
"""Provision Burbot's Unkey project resources through the public v2 API."""

from __future__ import annotations

import json
import os
import stat
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, load_dotenv

load_dotenv()

API_BASE = "https://api.unkey.com/v2"
PROJECT = os.getenv("UNKEY_PROJECT", "burbot")
KEYSPACE_NAME = os.getenv("UNKEY_KEYSPACE_NAME", "burbot-production")
IDENTITY_EXTERNAL_ID = os.getenv("UNKEY_TEST_IDENTITY", "burbot-live-test")
STATE_PATH = Path(os.getenv("UNKEY_STATE_PATH", ".unkey-state.json"))
TEST_KEY_PATH = Path(os.getenv("UNKEY_TEST_KEY_PATH", ".unkey-test-key"))

APP_CONFIG = {
    "api": {
        "BURBOT_ROLE": "api",
        "BURBOT_SERVICE_NAME": "burbot-api",
        "PORT": "8080",
    },
    "ingest": {
        "BURBOT_ROLE": "ingest",
        "BURBOT_SERVICE_NAME": "burbot-ingest",
        "BURBOT_WORKER_CONCURRENCY": "2",
    },
    "enrichment": {
        "BURBOT_ROLE": "enrichment",
        "BURBOT_SERVICE_NAME": "burbot-enrichment",
        "BURBOT_WORKER_CONCURRENCY": "2",
    },
    "maintenance": {
        "BURBOT_ROLE": "maintenance",
        "BURBOT_SERVICE_NAME": "burbot-maintenance",
        "BURBOT_WORKER_CONCURRENCY": "1",
    },
    "scheduler": {
        "BURBOT_ROLE": "scheduler",
        "BURBOT_SERVICE_NAME": "burbot-scheduler",
        "BURBOT_BEAT_SCHEDULE_PATH": "/tmp/celerybeat-schedule",
    },
}

PERMISSIONS = {
    "documents.submit": "Submit synthetic documents for asynchronous processing",
    "documents.read": "Read the status of owned document-processing jobs",
    "documents.replay": "Replay eligible owned document-processing jobs",
}


class ApiError(RuntimeError):
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        super().__init__(f"Unkey API returned HTTP {status}: {body.get('error', body)}")
        self.status = status
        self.body = body


def load_root_key() -> str:
    if value := os.getenv("UNKEY_ROOT_KEY"):
        return value
    config_path = Path.home() / ".unkey" / "config.toml"
    if not config_path.exists():
        raise RuntimeError("UNKEY_ROOT_KEY is unset and ~/.unkey/config.toml does not exist")
    value = tomllib.loads(config_path.read_text()).get("root_key")
    if not isinstance(value, str) or not value:
        raise RuntimeError("~/.unkey/config.toml does not contain a root_key")
    return value


def post(root_key: str, operation: str, body: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{API_BASE}/{operation}",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {root_key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            payload = json.load(error)
        except (json.JSONDecodeError, ValueError):
            payload = {"error": {"detail": error.reason}}
        raise ApiError(error.code, payload) from error


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {}
    return json.loads(STATE_PATH.read_text())


def save_private(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def save_state(state: dict[str, Any]) -> None:
    save_private(STATE_PATH, json.dumps(state, indent=2, sort_keys=True) + "\n")


def require_deployment_env() -> dict[str, str]:
    values = {key: value for key, value in dotenv_values(".env").items() if value is not None}
    required = (
        "BURBOT_DATABASE_URL",
        "BURBOT_BROKER_URL",
        "BURBOT_OTEL_EXPORTER_ENDPOINT",
        "OTEL_EXPORTER_OTLP_HEADERS",
    )
    missing = [key for key in required if not values.get(key)]
    if missing:
        raise RuntimeError(f".env is missing required values: {', '.join(missing)}")
    return {key: str(values[key]) for key in required}


def ensure_project(root_key: str) -> dict[str, Any]:
    result = post(root_key, "projects.listProjects", {"limit": 100, "search": PROJECT})
    exact = [project for project in result["data"] if project["slug"] == PROJECT]
    if exact:
        print(f"reuse project {PROJECT}")
        return exact[0]
    created = post(root_key, "projects.createProject", {"name": PROJECT, "slug": PROJECT})
    print(f"created project {PROJECT}")
    return {"id": created["data"]["projectId"], "name": PROJECT, "slug": PROJECT}


def ensure_apps(root_key: str) -> dict[str, str]:
    result = post(root_key, "apps.listApps", {"project": PROJECT, "limit": 100})
    existing = {app["slug"]: app["id"] for app in result["data"]}
    for slug in APP_CONFIG:
        if slug not in existing:
            result = post(
                root_key,
                "apps.createApp",
                {"project": PROJECT, "name": slug, "slug": slug},
            )
            existing[slug] = result["data"]["appId"]
            print(f"created app {slug}")
        else:
            print(f"reuse app {slug}")
    return {slug: existing[slug] for slug in APP_CONFIG}


def configure_apps(root_key: str, deployment_env: dict[str, str]) -> None:
    for environment in ("preview", "production"):
        common = {
            "BURBOT_ENVIRONMENT": "production",
            "BURBOT_AUTH_MODE": "unkey_sentinel",
            **deployment_env,
        }
        for slug, specific in APP_CONFIG.items():
            variables = [
                {"key": key, "value": value, "kind": "writeonly"}
                for key, value in {**common, **specific}.items()
            ]
            post(
                root_key,
                "environments.setEnvironmentVariables",
                {
                    "project": PROJECT,
                    "app": slug,
                    "environment": environment,
                    "variables": variables,
                    "prune": False,
                },
            )
            print(f"configured {environment} variables for {slug}")


def ensure_keyspace(root_key: str, state: dict[str, Any]) -> str:
    if value := os.getenv("UNKEY_KEYSPACE_ID") or state.get("keyspaceId"):
        print(f"reuse keyspace {value}")
        return str(value)
    try:
        result = post(root_key, "apis.createApi", {"name": KEYSPACE_NAME})
    except ApiError as error:
        if error.status == 409:
            raise RuntimeError(
                f"keyspace {KEYSPACE_NAME!r} already exists; set UNKEY_KEYSPACE_ID in .env"
            ) from error
        raise
    value = str(result["data"]["apiId"])
    print(f"created keyspace {KEYSPACE_NAME}")
    return value


def ensure_permissions(root_key: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for slug, description in PERMISSIONS.items():
        result = post(root_key, "permissions.listPermissions", {"limit": 100, "search": slug})
        exact = [permission for permission in result["data"] if permission["slug"] == slug]
        if exact:
            found[slug] = exact[0]["id"]
            print(f"reuse permission {slug}")
            continue
        result = post(
            root_key,
            "permissions.createPermission",
            {"name": slug, "slug": slug, "description": description},
        )
        found[slug] = result["data"]["permissionId"]
        print(f"created permission {slug}")
    return found


def ensure_identity(root_key: str, state: dict[str, Any]) -> str | None:
    if value := state.get("identityId"):
        print(f"reuse identity {IDENTITY_EXTERNAL_ID}")
        return str(value)
    try:
        result = post(
            root_key,
            "identities.createIdentity",
            {"externalId": IDENTITY_EXTERNAL_ID, "meta": {"purpose": "burbot-live-test"}},
        )
    except ApiError as error:
        if error.status == 409:
            print(f"reuse identity {IDENTITY_EXTERNAL_ID}")
            return None
        raise
    print(f"created identity {IDENTITY_EXTERNAL_ID}")
    return str(result["data"]["identityId"])


def ensure_test_key(root_key: str, keyspace_id: str, state: dict[str, Any]) -> str:
    if state.get("testKeyId") and TEST_KEY_PATH.exists():
        print("reuse existing local end-to-end test key")
        return str(state["testKeyId"])
    result = post(
        root_key,
        "keys.createKey",
        {
            "apiId": keyspace_id,
            "prefix": "burbot",
            "name": "Burbot live end-to-end test",
            "externalId": IDENTITY_EXTERNAL_ID,
            "permissions": list(PERMISSIONS),
            "ratelimits": [
                {"name": "requests", "limit": 60, "duration": 60_000, "autoApply": True}
            ],
            "enabled": True,
        },
    )
    save_private(TEST_KEY_PATH, str(result["data"]["key"]) + "\n")
    print(f"created test key; plaintext saved to {TEST_KEY_PATH} with mode 0600")
    return str(result["data"]["keyId"])


def main() -> None:
    deployment_env = require_deployment_env()
    root_key = load_root_key()
    state = load_state()
    project = ensure_project(root_key)
    apps = ensure_apps(root_key)
    configure_apps(root_key, deployment_env)
    keyspace_id = ensure_keyspace(root_key, state)
    permissions = ensure_permissions(root_key)
    identity_id = ensure_identity(root_key, state)
    state.update(
        {
            "projectId": project["id"],
            "projectSlug": PROJECT,
            "apps": apps,
            "keyspaceId": keyspace_id,
            "permissions": permissions,
        }
    )
    if identity_id is not None:
        state["identityId"] = identity_id
    save_state(state)
    state["testKeyId"] = ensure_test_key(root_key, keyspace_id, state)
    save_state(state)
    print(f"provisioning complete; non-secret resource state saved to {STATE_PATH}")


if __name__ == "__main__":
    main()
