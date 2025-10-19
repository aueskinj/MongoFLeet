"""Run a development fleet: ``python -m fleet_core.local {up,status,down}``.

A stopgap until the phase 3 reconciler and CLI. It takes no operation lock, so
do not run two of these against one fleet at the same time.

Exit codes: 0 healthy or done, 1 invalid manifest or unhealthy fleet,
2 unreadable manifest or bad usage, 3 operation failed.
"""

import argparse
import json
import sys
import uuid
from collections.abc import Sequence
from dataclasses import asdict

from fleet_core.backends import Action, ActionKind, default_registry
from fleet_core.backends.docker import DockerBackend
from fleet_core.config import load_manifest
from fleet_core.exceptions import ConfigError, FleetError, ManifestInvalidError
from fleet_core.models import FleetManifest, Member
from fleet_core.mongodb import (
    AdminClient,
    Connect,
    HealthReport,
    HealthState,
    collect_health,
    connect_direct,
    ensure_initiated,
)
from fleet_core.mongodb.replica_set import Clock
from fleet_core.validation import require_valid


def _connect_loopback(member: Member) -> AdminClient:
    return connect_direct("127.0.0.1", member.port)


def up(
    manifest: FleetManifest,
    backend: DockerBackend,
    connect: Connect,
    *,
    timeout: float,
    clock: Clock | None = None,
) -> HealthReport:
    operation = uuid.uuid4().hex
    for kind in (ActionKind.INSTALL, ActionKind.CONFIGURE, ActionKind.START):
        for member in manifest.replica_set.members:
            result = backend.execute(manifest, Action(kind, member, operation), timeout=timeout)
            _log(operation, kind, member.name, result.changed)
    observed = backend.discover(manifest, timeout=timeout)
    stopped = [n for n, state in observed.members.items() if not state.running]
    if stopped:
        raise FleetError(f"containers are not running after start: {', '.join(stopped)}")
    initiated = ensure_initiated(manifest, connect, timeout=timeout, clock=clock)
    _log(operation, "initiate", manifest.replica_set.name, initiated)
    return collect_health(manifest, connect)


def down(manifest: FleetManifest, backend: DockerBackend, *, timeout: float) -> None:
    operation = uuid.uuid4().hex
    for member in manifest.replica_set.members:
        action = Action(ActionKind.REMOVE, member, operation)
        result = backend.execute(manifest, action, timeout=timeout)
        _log(operation, ActionKind.REMOVE, member.name, result.changed)


def _log(operation: str, step: str, target: str, changed: bool) -> None:
    record = {"operation_id": operation, "step": step, "target": target, "changed": changed}
    print(json.dumps(record), file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fleet_core.local", description=__doc__)
    parser.add_argument("command", choices=["up", "status", "down"])
    parser.add_argument("manifest")
    parser.add_argument("--overlay", action="append", default=[])
    parser.add_argument("--timeout", type=float, default=90.0, help="per step, seconds")
    parser.add_argument("--delete-data", action="store_true", help="with down: delete volumes")
    parser.add_argument("--yes", action="store_true", help="confirm --delete-data")
    args = parser.parse_args(argv)
    if args.delete_data and (args.command != "down" or not args.yes):
        parser.error("--delete-data is only valid as: down --delete-data --yes")

    try:
        data = load_manifest(args.manifest, args.overlay)
        manifest = require_valid(data, default_registry())
        backend = DockerBackend()
        if args.command == "down":
            if args.delete_data:
                backend.destroy(manifest, timeout=args.timeout)
            else:
                down(manifest, backend, timeout=args.timeout)
            return 0
        if args.command == "up":
            report = up(manifest, backend, _connect_loopback, timeout=args.timeout)
        else:
            backend.discover(manifest, timeout=args.timeout)  # refuses unsupported manifests
            report = collect_health(manifest, _connect_loopback)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ManifestInvalidError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except FleetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(asdict(report), indent=2))
    return 0 if report.state is HealthState.HEALTHY else 1


if __name__ == "__main__":
    sys.exit(main())
