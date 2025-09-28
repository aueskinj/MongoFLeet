"""Turn ``replSetGetStatus`` output into diagnoses with a suggested next step.

Pure functions: no I/O.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from fleet_core.models import Alerts

_SERVING = {"PRIMARY", "SECONDARY", "ARBITER"}


class HealthState(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"  # no primary: writes fail
    UNINITIALIZED = "uninitialized"


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    action: str


@dataclass(frozen=True)
class MemberHealth:
    host: str
    state: str
    reachable: bool
    lag_seconds: float | None


@dataclass(frozen=True)
class HealthReport:
    state: HealthState
    members: tuple[MemberHealth, ...] = ()
    findings: tuple[Finding, ...] = ()


def assess(
    status: Mapping[str, Any],
    config: Mapping[str, Any],
    *,
    alerts: Alerts,
    oplog_window_hours: float | None = None,
) -> HealthReport:
    raw = status.get("members", [])
    primary = next((m for m in raw if m.get("stateStr") == "PRIMARY"), None)
    members: list[MemberHealth] = []
    findings: list[Finding] = []

    for item in raw:
        host, state = str(item["name"]), str(item.get("stateStr", "UNKNOWN"))
        reachable = item.get("health", 1) == 1
        lag = None
        if primary and reachable and state == "SECONDARY":
            delta = primary["optimeDate"] - item["optimeDate"]
            lag = max(delta.total_seconds(), 0.0)
        members.append(MemberHealth(host, state, reachable, lag))

        if not reachable:
            findings.append(
                Finding(
                    "MEMBER_UNREACHABLE",
                    f"{host} does not answer heartbeats",
                    "Check that the process is running and the network path is open.",
                )
            )
        elif state not in _SERVING:
            findings.append(
                Finding(
                    "MEMBER_NOT_SERVING",
                    f"{host} is in state {state}",
                    "Initial sync and recovery can be normal; read its log if this persists.",
                )
            )
        elif lag is not None and lag > alerts.replication_lag_seconds:
            findings.append(
                Finding(
                    "REPLICATION_LAG",
                    f"{host} is {lag:.0f}s behind the primary",
                    "Check disk and network load on that member.",
                )
            )

    voters = {m["host"] for m in config.get("members", []) if m.get("votes", 1) == 1}
    serving = sum(m.host in voters and m.reachable and m.state in _SERVING for m in members)
    majority = len(voters) // 2 + 1
    if primary is None:
        findings.append(
            Finding(
                "NO_PRIMARY",
                f"no primary; {serving} of {len(voters)} voters are serving",
                f"Restore at least {majority} voters. Do not force a reconfiguration.",
            )
        )
    elif len(voters) > 2 and serving <= majority and serving < len(voters):
        findings.append(
            Finding(
                "MAJORITY_AT_RISK",
                "losing one more voter would lose the primary",
                "Repair failed members before doing any maintenance.",
            )
        )
    if oplog_window_hours is not None and oplog_window_hours < alerts.oplog_window_hours:
        findings.append(
            Finding(
                "OPLOG_WINDOW_SHORT",
                f"the oplog covers {oplog_window_hours:.1f}h",
                "Increase the oplog size, or a member that is down longer needs a full resync.",
            )
        )

    if primary is None:
        overall = HealthState.UNAVAILABLE
    else:
        overall = HealthState.DEGRADED if findings else HealthState.HEALTHY
    return HealthReport(overall, tuple(members), tuple(findings))
