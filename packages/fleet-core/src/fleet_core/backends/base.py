"""The contract every execution backend implements."""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from fleet_core.models import FleetManifest, Member


class Capability(StrEnum):
    HOST_FILESYSTEM = "host-filesystem"
    PACKAGE_INSTALL = "package-install"
    CONTAINER_IMAGE = "container-image"
    SYSTEMD = "systemd"
    STORAGE_SNAPSHOT = "storage-snapshot"


class ActionKind(StrEnum):
    INSTALL = "install"
    CONFIGURE = "configure"
    START = "start"
    STOP = "stop"
    RESTART = "restart"
    REMOVE = "remove"


@dataclass(frozen=True)
class Action:
    kind: ActionKind
    member: Member
    operation_id: str


@dataclass(frozen=True)
class ActionResult:
    operation_id: str
    #: False when the infrastructure was already in the requested state.
    changed: bool
    detail: str = ""


@dataclass(frozen=True)
class MemberState:
    name: str
    installed: bool
    configured: bool
    running: bool


@dataclass(frozen=True)
class ObservedState:
    members: Mapping[str, MemberState]


@dataclass(frozen=True)
class BackendProfile:
    """What a backend can do, per substrate. Known without contacting anything."""

    name: str
    substrates: Mapping[str, frozenset[Capability]]


class Backend(ABC):
    """Infrastructure operations for single members.

    Contract (enforced by ``tests/contract``):

    * ``discover`` never changes anything.
    * ``execute`` is idempotent: repeating an action reports ``changed=False``.
      RESTART is the exception and always changes.
    * Failures raise ``BackendError``; they are never reported as a result.
    * Success means only that the backend accepted the change. The caller must
      verify the outcome through ``discover`` and the database itself.
    """

    profile: BackendProfile

    @abstractmethod
    def discover(self, manifest: FleetManifest, *, timeout: float) -> ObservedState: ...

    @abstractmethod
    def execute(
        self, manifest: FleetManifest, action: Action, *, timeout: float
    ) -> ActionResult: ...
