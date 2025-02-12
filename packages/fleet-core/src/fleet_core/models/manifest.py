"""Fleet manifest schema (structural validation).

Only shape and type rules belong here. Rules that relate fields to each other
live in ``fleet_core.validation`` so that all of them can be reported at once.
"""

from ipaddress import IPv6Address
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")]
# Hostname, IPv4 or bare IPv6 address. No scheme, credentials or port.


def _no_embedded_port(host: str) -> str:
    if ":" in host:
        try:
            IPv6Address(host)
        except ValueError:
            raise ValueError("a colon is only allowed in an IPv6 address; use 'port'") from None
    return host


Host = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9._:-]+$", max_length=253),
    AfterValidator(_no_embedded_port),
]
AbsPath = Annotated[str, StringConstraints(pattern=r"^/[^\x00]*$")]
Version = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+(\.\d+)?$")]
Port = Annotated[int, Field(ge=1, le=65535)]
Environment = Literal["development", "staging", "production"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class SecretRef(Model):
    """A pointer to a secret. The manifest never carries the value itself."""

    provider: Literal["env", "juju", "vault"]
    key: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class FleetIdentity(Model):
    name: Name
    environment: Environment


class MongoDBSpec(Model):
    version: Version
    install_method: Literal["package", "image"]


class BackendSpec(Model):
    type: Name
    substrate: Literal["vm", "lxd", "bare-metal", "kubernetes", "container"]


class Member(Model):
    name: Name
    host: Host
    port: Port = 27017
    votes: Literal[0, 1] = 1
    priority: Annotated[float, Field(ge=0, le=1000)] | None = None
    hidden: bool = False
    arbiter: bool = False
    data_path: AbsPath | None = None
    zone: Name | None = None

    @property
    def effective_priority(self) -> float:
        """Declared priority, or the only legal default for this kind of member."""
        if self.priority is not None:
            return self.priority
        return 0.0 if self.hidden or self.arbiter or self.votes == 0 else 1.0


class WriteConcern(Model):
    w: Literal["majority"] | Annotated[int, Field(ge=0, le=50)] = "majority"
    journal: bool = True
    timeout_ms: Annotated[int, Field(ge=0)] = 10_000


class ReplicaSetSpec(Model):
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    members: Annotated[list[Member], Field(min_length=1)]
    write_concern: WriteConcern = WriteConcern()
    read_concern: Literal["local", "available", "majority", "linearizable"] = "majority"
    read_preference: Literal[
        "primary", "primaryPreferred", "secondary", "secondaryPreferred", "nearest"
    ] = "primary"


class Role(Model):
    role: Annotated[str, StringConstraints(min_length=1)]
    db: Annotated[str, StringConstraints(min_length=1)]


class User(Model):
    name: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    database: str = "admin"
    roles: Annotated[list[Role], Field(min_length=1)]
    password: SecretRef


class TLSSpec(Model):
    mode: Literal["disabled", "preferTLS", "requireTLS"] = "disabled"
    ca: SecretRef | None = None
    certificate_key: SecretRef | None = None


class SecuritySpec(Model):
    authorization: bool = True
    cluster_auth: Literal["keyfile", "x509"] = "keyfile"
    keyfile: SecretRef | None = None
    tls: TLSSpec = TLSSpec()
    users: list[User] = []


class BackupDestination(Model):
    name: Name
    type: Literal["local", "s3"]
    path: AbsPath | None = None
    bucket: str | None = None
    endpoint: Annotated[str, StringConstraints(pattern=r"^https?://[^@\s]+$")] | None = None
    credentials: SecretRef | None = None


class Retention(Model):
    keep_last: Annotated[int, Field(ge=1)] | None = None
    keep_days: Annotated[int, Field(ge=1)] | None = None


class BackupPolicy(Model):
    name: Name
    destination: Name
    schedule: str
    method: Literal["logical", "snapshot"] = "logical"
    oplog: bool = True
    point_in_time_recovery: bool = False
    compression: Literal["gzip", "none"] = "gzip"
    encryption_key: SecretRef | None = None
    retention: Retention


class BackupSpec(Model):
    destinations: list[BackupDestination] = []
    policies: list[BackupPolicy] = []


class Metrics(Model):
    enabled: bool = False
    bind_address: Host = "127.0.0.1"
    port: Port = 9216


class Alerts(Model):
    replication_lag_seconds: Annotated[int, Field(ge=1)] = 30
    oplog_window_hours: Annotated[int, Field(ge=1)] = 24


class Monitoring(Model):
    metrics: Metrics = Metrics()
    alerts: Alerts = Alerts()


class Resources(Model):
    """Per data-bearing member."""

    cpus: Annotated[int, Field(ge=1)] | None = None
    memory_gib: Annotated[int, Field(ge=1)] | None = None
    storage_gib: Annotated[int, Field(ge=1)] | None = None
    oplog_size_mb: Annotated[int, Field(ge=990)] | None = None


class FleetManifest(Model):
    api_version: Literal["mongofleet.dev/v1alpha1"]
    fleet: FleetIdentity
    mongodb: MongoDBSpec
    backend: BackendSpec
    replica_set: ReplicaSetSpec
    security: SecuritySpec = SecuritySpec()
    backup: BackupSpec = BackupSpec()
    monitoring: Monitoring = Monitoring()
    resources: Resources = Resources()
