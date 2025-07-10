from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from fleet_core.models import FleetManifest


class Layer(StrEnum):
    STRUCTURAL = "structural"
    SEMANTIC = "semantic"
    CAPABILITY = "capability"
    SAFETY = "safety"


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Issue:
    code: str
    layer: Layer
    severity: Severity
    path: str
    message: str


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple[Issue, ...]
    #: Set only when the structure was valid.
    manifest: FleetManifest | None

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.ERROR)

    @property
    def ok(self) -> bool:
        return self.manifest is not None and not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {"valid": self.ok, "issues": [asdict(i) for i in self.issues]}
