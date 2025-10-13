"""Local development fleets in Docker containers.

Deliberately limited: no authentication and no TLS, so it refuses anything that
is not a development manifest. Ports are published on the loopback interface only.
"""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fleet_core.backends.base import (
    Action,
    ActionKind,
    ActionResult,
    Backend,
    MemberState,
    ObservedState,
)
from fleet_core.backends.profiles import DOCKER
from fleet_core.exceptions import BackendError
from fleet_core.models import FleetManifest, Member
from fleet_core.versions import release_line

PREFIX = "mongofleet"
DATA_DIR = "/data/db"


def check_supported(manifest: FleetManifest) -> None:
    problems = []
    if manifest.fleet.environment != "development":
        problems.append("environment must be development")
    if manifest.security.authorization:
        problems.append("security.authorization must be false (not implemented)")
    if manifest.security.tls.mode != "disabled":
        problems.append("security.tls.mode must be disabled (not implemented)")
    if manifest.backend.type != "docker":
        problems.append("backend.type must be docker")
    if problems:
        raise BackendError("the docker backend cannot run this manifest: " + "; ".join(problems))


def container_name(fleet: str, member: str) -> str:
    # "_" cannot occur in manifest names, so two fleets can never share a name.
    return f"{PREFIX}_{fleet}_{member}"


def volume_name(fleet: str, member: str) -> str:
    return f"{container_name(fleet, member)}_data"


def network_name(fleet: str) -> str:
    return f"{PREFIX}_{fleet}"


class DockerBackend(Backend):
    profile = DOCKER

    def __init__(self, image: str | None = None, client: Any = None) -> None:
        self._image_override = image
        self._client = client

    # -- helpers ---------------------------------------------------------------

    @contextmanager
    def _docker(self, timeout: float) -> Iterator[Any]:
        try:
            import docker
            from docker.errors import DockerException
            from requests import RequestException
        except ImportError:
            raise BackendError("install fleet-core[docker] to use the docker backend") from None
        try:
            if self._client is None:
                self._client = docker.from_env()
            self._client.api.timeout = timeout
            yield self._client
        except (DockerException, RequestException) as exc:
            raise BackendError(f"docker: {exc}") from None

    def _image(self, manifest: FleetManifest) -> str:
        return self._image_override or f"mongo:{manifest.mongodb.version}"

    def _labels(self, manifest: FleetManifest, member: str) -> dict[str, str]:
        return {f"{PREFIX}.fleet": manifest.fleet.name, f"{PREFIX}.member": member}

    def _spec(self, manifest: FleetManifest, member: Member) -> dict[str, Any]:
        command = [
            "mongod",
            "--replSet",
            manifest.replica_set.name,
            "--bind_ip_all",
            "--port",
            str(member.port),
        ]
        if manifest.resources.oplog_size_mb:
            command += ["--oplogSize", str(manifest.resources.oplog_size_mb)]
        return {
            "image": self._image(manifest),
            "command": command,
            "port": member.port,
            "host": member.host,
        }

    def _hash(self, manifest: FleetManifest, member: Member) -> str:
        encoded = json.dumps(self._spec(manifest, member), sort_keys=True).encode()
        return hashlib.sha256(encoded).hexdigest()

    def _owned(self, resource: Any, manifest: FleetManifest, member: str | None) -> Any:
        """Refuse to touch a resource that merely has the name we would use."""
        attrs = resource.attrs
        labels = attrs.get("Labels") or (attrs.get("Config") or {}).get("Labels") or {}
        expected = {f"{PREFIX}.fleet": manifest.fleet.name}
        if member is not None:
            expected[f"{PREFIX}.member"] = member
        if any(labels.get(k) != v for k, v in expected.items()):
            raise BackendError(f"{resource.name} exists but was not created by this fleet")
        return resource

    def _find(self, collection: Any, name: str, manifest: FleetManifest, member: str | None) -> Any:
        from docker.errors import NotFound

        try:
            resource = collection.get(name)
        except NotFound:
            return None
        return self._owned(resource, manifest, member)

    # -- contract --------------------------------------------------------------

    def discover(self, manifest: FleetManifest, *, timeout: float) -> ObservedState:
        check_supported(manifest)
        states = {}
        fleet = manifest.fleet.name
        with self._docker(timeout) as client:
            network = self._find(client.networks, network_name(fleet), manifest, None)
            for member in manifest.replica_set.members:
                name = member.name
                volume = self._find(client.volumes, volume_name(fleet, name), manifest, name)
                box = self._find(client.containers, container_name(fleet, name), manifest, name)
                current = box is not None and box.labels.get(f"{PREFIX}.config") == self._hash(
                    manifest, member
                )
                states[name] = MemberState(
                    name,
                    installed=network is not None and volume is not None,
                    configured=current,
                    running=box is not None and box.status == "running",
                )
        return ObservedState(states)

    def execute(self, manifest: FleetManifest, action: Action, *, timeout: float) -> ActionResult:
        check_supported(manifest)
        with self._docker(timeout) as client:
            changed = self._apply(client, manifest, action.kind, action.member, timeout)
        return ActionResult(action.operation_id, changed)

    def _apply(
        self,
        client: Any,
        manifest: FleetManifest,
        kind: ActionKind,
        member: Member,
        timeout: float,
    ) -> bool:
        fleet = manifest.fleet.name
        name = container_name(fleet, member.name)
        box = self._find(client.containers, name, manifest, member.name)

        if kind is ActionKind.INSTALL:
            return self._install(client, manifest, member)
        if kind is ActionKind.CONFIGURE:
            return self._configure(client, manifest, member, box)
        if kind is ActionKind.REMOVE:
            if box is None:
                return False
            if box.status == "running":
                box.stop(timeout=int(timeout))
            box.remove(v=True)  # anonymous volumes only; the named data volume is kept
            return True
        if kind is ActionKind.STOP:
            if box is None or box.status != "running":
                return False
            box.stop(timeout=int(timeout))
            return True
        if box is None:
            raise BackendError(f"cannot {kind} {member.name}: it is not configured")
        if kind is ActionKind.START:
            if box.status == "running":
                return False
            box.start()
            return True
        if box.status != "running":
            raise BackendError(f"cannot restart {member.name}: it is not running")
        box.restart(timeout=int(timeout))
        return True

    def _install(self, client: Any, manifest: FleetManifest, member: Member) -> bool:
        from docker.errors import ImageNotFound

        fleet, changed = manifest.fleet.name, False
        image = self._image(manifest)
        try:
            client.images.get(image)
        except ImageNotFound:
            client.images.pull(image)
            changed = True
        if self._find(client.networks, network_name(fleet), manifest, None) is None:
            client.networks.create(
                network_name(fleet), driver="bridge", labels={f"{PREFIX}.fleet": fleet}
            )
            changed = True
        line = release_line(manifest.mongodb.version)
        volume = self._find(client.volumes, volume_name(fleet, member.name), manifest, member.name)
        if volume is None:
            client.volumes.create(
                volume_name(fleet, member.name),
                labels={**self._labels(manifest, member.name), f"{PREFIX}.line": line},
            )
            return True
        existing = (volume.attrs.get("Labels") or {}).get(f"{PREFIX}.line")
        if existing != line:
            raise BackendError(
                f"{member.name} holds {existing} data; changing to {line} needs an upgrade "
                "workflow that does not exist yet"
            )
        return changed

    def _configure(self, client: Any, manifest: FleetManifest, member: Member, box: Any) -> bool:
        fleet = manifest.fleet.name
        digest = self._hash(manifest, member)
        if box is not None:
            if box.labels.get(f"{PREFIX}.config") == digest:
                return False
            if box.status == "running":
                # Recreating members one by one without health checks could lose quorum.
                raise BackendError(
                    f"{member.name} has changed configuration but is running; stop the fleet first"
                )
            box.remove(v=True)
        spec = self._spec(manifest, member)
        created = client.containers.create(
            spec["image"],
            spec["command"],
            name=container_name(fleet, member.name),
            labels={**self._labels(manifest, member.name), f"{PREFIX}.config": digest},
            volumes={volume_name(fleet, member.name): {"bind": DATA_DIR, "mode": "rw"}},
            ports={f"{member.port}/tcp": ("127.0.0.1", member.port)},
            network=network_name(fleet),
            networking_config={
                network_name(fleet): client.api.create_endpoint_config(aliases=[member.host])
            },
            restart_policy={"Name": "unless-stopped"},
        )
        return created is not None

    def destroy(self, manifest: FleetManifest, *, timeout: float) -> None:
        """Delete containers, network AND DATA VOLUMES. Callers must confirm first."""
        check_supported(manifest)
        fleet = manifest.fleet.name
        with self._docker(timeout) as client:
            for member in manifest.replica_set.members:
                self._apply(client, manifest, ActionKind.REMOVE, member, timeout)
                volume = self._find(
                    client.volumes, volume_name(fleet, member.name), manifest, member.name
                )
                if volume is not None:
                    volume.remove()
            network = self._find(client.networks, network_name(fleet), manifest, None)
            if network is not None:
                network.remove()
