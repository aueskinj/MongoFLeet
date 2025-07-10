from collections.abc import Mapping
from datetime import date
from typing import Any

from pydantic import ValidationError

from fleet_core.backends.registry import BackendRegistry
from fleet_core.exceptions import ManifestInvalidError
from fleet_core.models import FleetManifest
from fleet_core.validation import capability, safety, semantic
from fleet_core.validation.issues import Issue, Layer, Severity, ValidationReport


def validate(
    data: Mapping[str, Any], registry: BackendRegistry, *, today: date | None = None
) -> ValidationReport:
    """Run all four layers. Structural failure stops the later ones."""
    try:
        manifest = FleetManifest.model_validate(dict(data))
    except ValidationError as exc:
        issues = tuple(
            Issue(
                "STR001",
                Layer.STRUCTURAL,
                Severity.ERROR,
                ".".join(str(p) for p in e["loc"]),
                e["msg"],
            )
            for e in exc.errors(include_input=False, include_url=False, include_context=False)
        )
        return ValidationReport(issues, None)

    found = (
        *semantic.check(manifest),
        *capability.check(manifest, registry),
        *safety.check(manifest, today or date.today()),
    )
    return ValidationReport(tuple(found), manifest)


def require_valid(
    data: Mapping[str, Any], registry: BackendRegistry, *, today: date | None = None
) -> FleetManifest:
    """The gate every mutating workflow must pass before touching infrastructure."""
    report = validate(data, registry, today=today)
    if report.manifest is None or report.errors:
        raise ManifestInvalidError(sorted({i.code for i in report.errors}))
    return report.manifest
