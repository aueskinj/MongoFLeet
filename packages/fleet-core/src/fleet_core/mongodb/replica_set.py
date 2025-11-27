"""Replica set initiation and inspection.

This module never reconfigures an existing set: a difference between the
manifest and the live configuration is reported as an error.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any, TypeVar

from fleet_core.exceptions import FleetError
from fleet_core.models import FleetManifest, Member
from fleet_core.mongodb.client import NOT_YET_INITIALIZED, AdminClient, Connect, MongoCommandError
from fleet_core.mongodb.health import HealthReport, HealthState, assess


class ReplicaSetError(FleetError):
    pass


@dataclass(frozen=True)
class Clock:
    now: Callable[[], float] = time.monotonic
    pause: Callable[[float], None] = time.sleep


T = TypeVar("T")


def poll(probe: Callable[[], T | None], *, timeout: float, what: str, clock: Clock) -> T:
    """Call ``probe`` with exponential backoff until it returns a value or time runs out."""
    deadline, delay = clock.now() + timeout, 0.2
    while True:
        result = probe()
        if result is not None:
            return result
        remaining = deadline - clock.now()
        if remaining <= 0:
            raise ReplicaSetError(f"timed out after {timeout:.0f}s waiting for {what}")
        clock.pause(min(delay, remaining))
        delay = min(delay * 2, 3.0)


def build_config(manifest: FleetManifest) -> dict[str, Any]:
    return {
        "_id": manifest.replica_set.name,
        "members": [
            {
                "_id": index,
                "host": f"{m.host}:{m.port}",
                "priority": m.effective_priority,
                "votes": m.votes,
                "hidden": m.hidden,
                "arbiterOnly": m.arbiter,
            }
            for index, m in enumerate(manifest.replica_set.members)
        ],
    }


def _differences(desired: Mapping[str, Any], actual: Mapping[str, Any]) -> list[str]:
    found = []
    if desired["_id"] != actual.get("_id"):
        found.append("replica set name")
    want = {m["host"]: m for m in desired["members"]}
    have = {m["host"]: m for m in actual.get("members", [])}
    found += [f"missing member {h}" for h in sorted(want.keys() - have.keys())]
    found += [f"unexpected member {h}" for h in sorted(have.keys() - want.keys())]
    for host in sorted(want.keys() & have.keys()):
        for key in ("priority", "votes", "hidden", "arbiterOnly"):
            if want[host][key] != have[host].get(key):
                found.append(f"{host} {key}")
    return found


def _config_of(client: AdminClient) -> Mapping[str, Any] | None:
    try:
        config: Mapping[str, Any] = client.run({"replSetGetConfig": 1})["config"]
    except MongoCommandError as exc:
        if exc.code == NOT_YET_INITIALIZED:
            return None
        raise
    return config


def _ping(connect: Connect, member: Member) -> bool | None:
    client = connect(member)
    try:
        client.run({"ping": 1})
    except MongoCommandError:
        return None
    finally:
        client.close()
    return True


def _oplog_is_full(client: AdminClient) -> bool:
    reply = client.run(
        {"aggregate": "oplog.rs", "pipeline": [{"$collStats": {"storageStats": {}}}], "cursor": {}},
        "local",
    )
    stats = reply["cursor"]["firstBatch"][0]["storageStats"]
    return bool(stats["size"] >= 0.9 * stats["maxSize"])


def oplog_window_hours(client: AdminClient) -> float | None:
    """Hours of history the oplog retains, or None if that cannot be judged yet.

    Until the oplog has filled up, nothing has been discarded and the span only
    reflects how long the set has existed.
    """
    try:
        if not _oplog_is_full(client):
            return None
        ends = []
        for direction in (1, -1):
            reply = client.run(
                {"find": "oplog.rs", "sort": {"$natural": direction}, "limit": 1}, "local"
            )
            ends.append(reply["cursor"]["firstBatch"][0]["ts"].time)
    except (MongoCommandError, KeyError, IndexError, AttributeError):
        return None
    return float(ends[1] - ends[0]) / 3600


def collect_health(manifest: FleetManifest, connect: Connect) -> HealthReport:
    """Report from the primary's point of view when there is one."""
    fallback: HealthReport | None = None
    reachable = 0
    for member in manifest.replica_set.members:
        client = connect(member)
        try:
            client.run({"ping": 1})
            reachable += 1
            config = _config_of(client)
            if config is None:
                continue
            status = client.run({"replSetGetStatus": 1})
            is_primary = any(
                m.get("self") and m.get("stateStr") == "PRIMARY" for m in status.get("members", [])
            )
            report = assess(
                status,
                config,
                alerts=manifest.monitoring.alerts,
                oplog_window_hours=oplog_window_hours(client) if is_primary else None,
            )
        except MongoCommandError:
            continue
        finally:
            client.close()
        if is_primary:
            return report
        fallback = fallback or report
    if fallback:
        return fallback
    return HealthReport(HealthState.UNINITIALIZED if reachable else HealthState.UNAVAILABLE)


def ensure_initiated(
    manifest: FleetManifest, connect: Connect, *, timeout: float, clock: Clock | None = None
) -> bool:
    """Initiate the set if no member has a configuration. Return True if this call did.

    Every member must be reachable first, so that a set which already exists on
    an unreachable member cannot be initiated a second time.
    """
    clock = clock or Clock()
    members = manifest.replica_set.members
    desired = build_config(manifest)
    configs = []
    for member in members:
        poll(partial(_ping, connect, member), timeout=timeout, what=member.name, clock=clock)
        client = connect(member)
        try:
            configs.append(_config_of(client))
        finally:
            client.close()

    existing = [c for c in configs if c is not None]
    for config in existing:
        differences = _differences(desired, config)
        if differences:
            raise ReplicaSetError(
                "the live replica set differs from the manifest and will not be changed: "
                + "; ".join(differences)
            )

    changed = not existing
    if changed:
        electable = [m for m in members if m.votes and not m.arbiter and m.effective_priority > 0]
        first = max(electable, key=lambda m: m.effective_priority)
        client = connect(first)
        try:
            client.run({"replSetInitiate": desired})
        finally:
            client.close()

    def settled() -> bool | None:
        report = collect_health(manifest, connect)
        converged = (
            len(report.members) == len(members)
            and any(m.state == "PRIMARY" for m in report.members)
            and all(
                m.reachable and m.state in {"PRIMARY", "SECONDARY", "ARBITER"}
                for m in report.members
            )
        )
        return True if converged else None

    poll(settled, timeout=timeout, what="a primary and healthy members", clock=clock)
    return changed
