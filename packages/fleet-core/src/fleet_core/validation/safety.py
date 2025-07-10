"""Configurations that work but put availability, data or secrets at risk.

Most findings are errors in production and warnings elsewhere.
"""

from collections import Counter
from collections.abc import Iterator
from datetime import date

from fleet_core.models import FleetManifest, SecretRef, summarize
from fleet_core.validation.issues import Issue, Layer, Severity
from fleet_core.versions import release_line, supported_until

_LOOPBACK = ("localhost", "::1")


def _secret_refs(manifest: FleetManifest) -> Iterator[SecretRef]:
    security = manifest.security
    candidates = [security.keyfile, security.tls.ca, security.tls.certificate_key]
    candidates += [u.password for u in security.users]
    candidates += [d.credentials for d in manifest.backup.destinations]
    candidates += [p.encryption_key for p in manifest.backup.policies]
    yield from (c for c in candidates if c is not None)


def check(manifest: FleetManifest, today: date) -> Iterator[Issue]:
    production = manifest.fleet.environment == "production"
    strict = Severity.ERROR if production else Severity.WARNING

    def issue(code: str, path: str, message: str, severity: Severity = strict) -> Issue:
        return Issue(code, Layer.SAFETY, severity, path, message)

    warn = Severity.WARNING
    security = manifest.security
    rs = manifest.replica_set
    topo = summarize(rs)
    members = "replica_set.members"

    if not security.authorization:
        yield issue("SAF001", "security.authorization", "authorization is disabled")
    if security.tls.mode != "requireTLS":
        yield issue("SAF002", "security.tls.mode", "unencrypted connections are accepted")
    if topo.data_bearing_voting < 3:
        yield issue("SAF003", members, "fewer than 3 data-bearing voting members")
    if topo.voting % 2 == 0:
        yield issue("SAF004", members, "an even number of voters adds no fault tolerance", warn)
    if any(m.arbiter for m in rs.members):
        yield issue("SAF005", members, "arbiters vote but hold no data", warn)
        if topo.election_fault_tolerance > topo.majority_write_fault_tolerance:
            yield issue(
                "SAF015",
                members,
                "the set can keep a primary after losses that stall majority writes",
                warn,
            )
    if rs.write_concern.w != "majority":
        yield issue(
            "SAF006", "replica_set.write_concern", "acknowledged writes can be rolled back", warn
        )

    voters = [m for m in rs.members if m.votes == 1]
    hosts = Counter(m.host.lower().rstrip(".") for m in voters)
    if any(n > 1 for n in hosts.values()):
        yield issue("SAF007", members, "several voting members share one host")
    zones = Counter(m.zone for m in voters if m.zone)
    if len(voters) > 1:
        if any(not m.zone for m in voters):
            yield issue("SAF008", members, "failure zones are not declared for all voters", warn)
        elif max(zones.values()) >= topo.majority:
            yield issue("SAF008", members, "one failure zone holds a voting majority", warn)

    if production and any(ref.provider == "env" for ref in _secret_refs(manifest)):
        yield issue("SAF009", "security", "the env secret provider is for development only")

    end = supported_until(release_line(manifest.mongodb.version))
    if end is not None and end < today:
        yield issue("SAF010", "mongodb.version", f"release line reached end of life on {end}")

    if production:
        if not manifest.backup.policies:
            yield issue("SAF011", "backup.policies", "no backup policy is configured")
        if any(p.encryption_key is None for p in manifest.backup.policies):
            yield issue("SAF012", "backup.policies", "backups are not encrypted", warn)
        if any(m.host.lower() in _LOOPBACK or m.host.startswith("127.") for m in rs.members):
            yield issue("SAF013", members, "loopback addresses cannot form a real deployment")
        destinations = manifest.backup.destinations
        if destinations and all(d.type == "local" for d in destinations):
            yield issue("SAF014", "backup.destinations", "all backups stay on local disk", warn)
