"""Exception hierarchy. Messages must never include manifest values that could be secrets."""


class FleetError(Exception):
    """Base class for all MongoDB Fleet errors."""


class ConfigError(FleetError):
    """A manifest could not be read, parsed or merged."""


class ManifestInvalidError(FleetError):
    """Validation found errors, so no mutation may take place."""

    def __init__(self, codes: list[str]) -> None:
        super().__init__(f"manifest failed validation: {', '.join(codes)}")
        self.codes = codes


class BackendError(FleetError):
    """A backend could not be resolved or could not perform an operation."""
