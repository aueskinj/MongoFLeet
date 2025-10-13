"""Declared capabilities of the three backends."""

from fleet_core.backends.base import BackendProfile, Capability

_MACHINE = frozenset({Capability.HOST_FILESYSTEM, Capability.PACKAGE_INSTALL, Capability.SYSTEMD})
_MACHINES = {s: _MACHINE for s in ("vm", "lxd", "bare-metal")}

LINUX = BackendProfile("linux", _MACHINES)
JUJU = BackendProfile("juju", {**_MACHINES, "kubernetes": frozenset({Capability.CONTAINER_IMAGE})})
DOCKER = BackendProfile("docker", {"container": frozenset({Capability.CONTAINER_IMAGE})})
