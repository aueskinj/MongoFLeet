"""Explicit backend registration. Callers receive a registry; there is no global one."""

from collections.abc import Callable

from fleet_core.backends.base import Backend, BackendProfile, Capability
from fleet_core.exceptions import BackendError

BackendFactory = Callable[[], Backend]


class BackendRegistry:
    def __init__(self) -> None:
        self._entries: dict[str, tuple[BackendProfile, BackendFactory | None]] = {}

    def register(self, profile: BackendProfile, factory: BackendFactory | None = None) -> None:
        """Register a profile. Without a factory the backend is declared but not usable."""
        if profile.name in self._entries:
            raise BackendError(f"backend {profile.name!r} is already registered")
        self._entries[profile.name] = (profile, factory)

    def profile(self, name: str) -> BackendProfile | None:
        entry = self._entries.get(name)
        return entry[0] if entry else None

    def names(self) -> list[str]:
        return sorted(self._entries)

    def is_implemented(self, name: str) -> bool:
        entry = self._entries.get(name)
        return entry is not None and entry[1] is not None

    def create(self, name: str) -> Backend:
        entry = self._entries.get(name)
        if entry is None:
            raise BackendError(f"unknown backend {name!r}")
        factory = entry[1]
        if factory is None:
            raise BackendError(f"backend {name!r} is planned but not implemented yet")
        return factory()


def default_registry() -> BackendRegistry:
    """Profiles of the three planned backends. None has an implementation yet."""
    cap = Capability
    machine = frozenset({cap.HOST_FILESYSTEM, cap.PACKAGE_INSTALL, cap.SYSTEMD})
    registry = BackendRegistry()
    registry.register(BackendProfile("linux", {s: machine for s in ("vm", "lxd", "bare-metal")}))
    registry.register(
        BackendProfile(
            "juju",
            {
                **{s: machine for s in ("vm", "lxd", "bare-metal")},
                "kubernetes": frozenset({cap.CONTAINER_IMAGE}),
            },
        )
    )
    registry.register(BackendProfile("docker", {"container": frozenset({cap.CONTAINER_IMAGE})}))
    return registry
