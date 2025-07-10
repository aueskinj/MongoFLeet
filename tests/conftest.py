import copy
from datetime import date
from typing import Any

import pytest
from fleet_core.backends import default_registry
from fleet_core.validation import validate

TODAY = date(2026, 12, 29)


def _ref(key: str) -> dict[str, str]:
    return {"provider": "vault", "key": key}


_PRODUCTION: dict[str, Any] = {
    "api_version": "mongofleet.dev/v1alpha1",
    "fleet": {"name": "orders", "environment": "production"},
    "mongodb": {"version": "8.0", "install_method": "package"},
    "backend": {"type": "linux", "substrate": "vm"},
    "replica_set": {
        "name": "rs0",
        "members": [
            {"name": f"db-{i}", "host": f"db-{i}.internal", "zone": f"zone-{i}"} for i in (1, 2, 3)
        ],
    },
    "security": {
        "keyfile": _ref("keyfile"),
        "tls": {"mode": "requireTLS", "ca": _ref("ca"), "certificate_key": _ref("cert")},
    },
    "backup": {
        "destinations": [{"name": "offsite", "type": "s3", "bucket": "backups"}],
        "policies": [
            {
                "name": "nightly",
                "destination": "offsite",
                "schedule": "0 2 * * *",
                "encryption_key": _ref("backup"),
                "retention": {"keep_days": 30},
            }
        ],
    },
}


@pytest.fixture
def data() -> dict[str, Any]:
    """A production manifest with no findings. Tests mutate their own copy."""
    return copy.deepcopy(_PRODUCTION)


@pytest.fixture
def codes():
    def run(manifest: dict[str, Any]) -> set[str]:
        return {i.code for i in validate(manifest, default_registry(), today=TODAY).issues}

    return run
