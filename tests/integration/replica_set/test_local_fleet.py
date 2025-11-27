"""Against real MongoDB. Opt in with MONGOFLEET_MONGO_IT=1 (pulls mongo:8.0)."""

import os
from pathlib import Path

import pytest
from fleet_core.backends import default_registry
from fleet_core.backends.docker import DockerBackend
from fleet_core.backends.docker.backend import container_name
from fleet_core.config import load_manifest
from fleet_core.local import _connect_loopback, up
from fleet_core.mongodb import HealthState, collect_health
from fleet_core.mongodb.replica_set import Clock, _oplog_is_full, poll
from fleet_core.validation import require_valid

pytestmark = pytest.mark.skipif(
    os.environ.get("MONGOFLEET_MONGO_IT") != "1", reason="set MONGOFLEET_MONGO_IT=1"
)
LOCAL = Path(__file__).parents[3] / "examples" / "local.yaml"


def primary_of(report):
    return next((m.host for m in report.members if m.state == "PRIMARY"), None)


def test_deploy_is_idempotent_and_survives_primary_loss():
    import docker

    data = load_manifest(LOCAL)
    data["fleet"]["name"] = "it-local"
    manifest = require_valid(data, default_registry())
    backend, engine = DockerBackend(), docker.from_env()
    try:
        assert up(manifest, backend, _connect_loopback, timeout=120).state is HealthState.HEALTHY
        report = up(manifest, backend, _connect_loopback, timeout=120)
        assert report.state is HealthState.HEALTHY
        old = primary_of(report)
        # The oplog warning is skipped on errors, so prove the query works on a real server.
        member = next(m for m in manifest.replica_set.members if old.startswith(f"{m.name}:"))
        client = _connect_loopback(member)
        try:
            assert _oplog_is_full(client) is False
        finally:
            client.close()
        box = engine.containers.get(container_name("it-local", old.split(":")[0]))
        box.kill()

        def elected():
            current = collect_health(manifest, _connect_loopback)
            return current if primary_of(current) not in (None, old) else None

        degraded = poll(elected, timeout=60, what="a new primary", clock=Clock())
        assert degraded.state is HealthState.DEGRADED

        box.start()

        def healthy():
            current = collect_health(manifest, _connect_loopback)
            return current if current.state is HealthState.HEALTHY else None

        poll(healthy, timeout=90, what="recovery", clock=Clock())
    finally:
        backend.destroy(manifest, timeout=30)
