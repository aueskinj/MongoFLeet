"""Can the selected backend and substrate actually do what is declared?"""

from collections.abc import Iterator

from fleet_core.backends.base import Capability
from fleet_core.backends.registry import BackendRegistry
from fleet_core.models import FleetManifest
from fleet_core.validation.issues import Issue, Layer, Severity

_INSTALL = {"package": Capability.PACKAGE_INSTALL, "image": Capability.CONTAINER_IMAGE}


def _error(code: str, path: str, message: str) -> Issue:
    return Issue(code, Layer.CAPABILITY, Severity.ERROR, path, message)


def check(manifest: FleetManifest, registry: BackendRegistry) -> Iterator[Issue]:
    spec = manifest.backend
    profile = registry.profile(spec.type)
    if profile is None:
        known = ", ".join(registry.names())
        yield _error("CAP001", "backend.type", f"unknown backend; registered: {known}")
        return
    capabilities = profile.substrates.get(spec.substrate)
    if capabilities is None:
        yield _error(
            "CAP002", "backend.substrate", f"{profile.name} does not support {spec.substrate}"
        )
        return

    method = manifest.mongodb.install_method
    if _INSTALL[method] not in capabilities:
        yield _error(
            "CAP003", "mongodb.install_method", f"{method!r} is not available on this substrate"
        )
    if Capability.HOST_FILESYSTEM not in capabilities and any(
        m.data_path for m in manifest.replica_set.members
    ):
        yield _error("CAP004", "replica_set.members", "data_path cannot be set on this substrate")
    if Capability.STORAGE_SNAPSHOT not in capabilities and any(
        p.method == "snapshot" for p in manifest.backup.policies
    ):
        yield _error("CAP005", "backup.policies", "snapshot backups are not available")
