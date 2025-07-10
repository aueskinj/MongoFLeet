"""MongoDB and manifest consistency rules. Every finding here is an error."""

from collections import Counter
from collections.abc import Iterator

from fleet_core.models import FleetManifest, summarize
from fleet_core.validation.issues import Issue, Layer, Severity
from fleet_core.versions import release_line, supported_until

_CRON_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _valid_cron(expression: str) -> bool:
    """Numeric five-field cron: ``*``, ``n``, ``a-b``, lists and ``/step``."""
    fields = expression.split()
    if len(fields) != 5:
        return False
    for value, (low, high) in zip(fields, _CRON_RANGES, strict=True):
        for part in value.split(","):
            base, slash, step = part.partition("/")
            if slash and not (step.isdecimal() and int(step) > 0):
                return False
            if base == "*":
                continue
            bounds = base.split("-")
            if len(bounds) > 2 or not all(b.isdecimal() for b in bounds):
                return False
            numbers = [int(b) for b in bounds]
            if not all(low <= n <= high for n in numbers) or numbers != sorted(numbers):
                return False
    return True


def _error(code: str, path: str, message: str) -> Issue:
    return Issue(code, Layer.SEMANTIC, Severity.ERROR, path, message)


def _duplicates(values: list[str]) -> list[str]:
    return sorted(v for v, n in Counter(values).items() if n > 1)


def check(manifest: FleetManifest) -> Iterator[Issue]:
    yield from _topology(manifest)
    yield from _security(manifest)
    yield from _backup(manifest)
    if supported_until(release_line(manifest.mongodb.version)) is None:
        yield _error("SEM010", "mongodb.version", "unknown MongoDB release line")


def _topology(manifest: FleetManifest) -> Iterator[Issue]:
    rs = manifest.replica_set
    members = rs.members
    topo = summarize(rs)
    path = "replica_set.members"

    for name in _duplicates([m.name for m in members]):
        yield _error("SEM001", path, f"duplicate member name {name!r}")
    for address in _duplicates([f"{m.host.lower().rstrip('.')}:{m.port}" for m in members]):
        yield _error("SEM002", path, f"duplicate member address {address}")
    if topo.members > 50:
        yield _error("SEM003", path, "a replica set allows at most 50 members")
    if topo.voting > 7:
        yield _error("SEM004", path, "a replica set allows at most 7 voting members")

    for member in members:
        where = f"{path}[{member.name}]"
        priority = member.effective_priority
        if member.votes == 0 and priority != 0:
            yield _error("SEM005", where, "a non-voting member must have priority 0")
        if member.hidden and priority != 0:
            yield _error("SEM006", where, "a hidden member must have priority 0")
        if member.arbiter and (priority != 0 or member.votes != 1 or member.hidden):
            yield _error("SEM007", where, "an arbiter needs priority 0, one vote and not hidden")

    if topo.electable == 0:
        yield _error("SEM008", path, "no voting, data-bearing member can become primary")
    data_members = sum(not m.arbiter for m in members)
    w = rs.write_concern.w
    if isinstance(w, int) and w > data_members:
        yield _error("SEM009", "replica_set.write_concern.w", "exceeds data-bearing members")


def _security(manifest: FleetManifest) -> Iterator[Issue]:
    security = manifest.security
    tls = security.tls
    for name in _duplicates([f"{u.database}.{u.name}" for u in security.users]):
        yield _error("SEM011", "security.users", f"duplicate user {name!r}")
    if security.cluster_auth == "x509" and tls.mode == "disabled":
        yield _error("SEM014", "security.cluster_auth", "x509 requires TLS")
    if tls.mode != "disabled" and (tls.ca is None or tls.certificate_key is None):
        yield _error("SEM015", "security.tls", "TLS requires both ca and certificate_key")
    if (
        security.authorization
        and security.cluster_auth == "keyfile"
        and security.keyfile is None
        and len(manifest.replica_set.members) > 1
    ):
        yield _error("SEM016", "security.keyfile", "members need a keyfile to authenticate")
    if security.users and not security.authorization:
        yield _error("SEM021", "security.users", "users have no effect without authorization")


def _backup(manifest: FleetManifest) -> Iterator[Issue]:
    backup = manifest.backup
    for name in _duplicates([d.name for d in backup.destinations]):
        yield _error("SEM011", "backup.destinations", f"duplicate destination {name!r}")
    for name in _duplicates([p.name for p in backup.policies]):
        yield _error("SEM011", "backup.policies", f"duplicate policy {name!r}")

    for destination in backup.destinations:
        where = f"backup.destinations[{destination.name}]"
        if destination.type == "s3" and not destination.bucket:
            yield _error("SEM019", where, "an s3 destination requires bucket")
        if destination.type == "local" and not destination.path:
            yield _error("SEM019", where, "a local destination requires path")

    known = {d.name for d in backup.destinations}
    for policy in backup.policies:
        where = f"backup.policies[{policy.name}]"
        if policy.destination not in known:
            yield _error("SEM012", where, f"unknown destination {policy.destination!r}")
        if not _valid_cron(policy.schedule):
            yield _error("SEM013", where, "schedule is not a numeric five-field cron expression")
        if policy.point_in_time_recovery:
            yield _error("SEM017", where, "point-in-time recovery is not implemented yet")
        if policy.method == "snapshot" and "oplog" in policy.model_fields_set and policy.oplog:
            yield _error("SEM018", where, "oplog capture applies only to logical backups")
        if policy.retention.keep_last is None and policy.retention.keep_days is None:
            yield _error("SEM020", where, "retention needs keep_last or keep_days")
