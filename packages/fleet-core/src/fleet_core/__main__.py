"""Minimal manifest checker: ``python -m fleet_core {validate,inspect}``.

The full ``mongofleet`` CLI arrives in phase 3.

Exit codes: 0 valid, 1 validation errors, 2 unreadable manifest or bad usage.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from fleet_core.backends import default_registry
from fleet_core.config import load_manifest
from fleet_core.exceptions import ConfigError
from fleet_core.models import summarize
from fleet_core.security import redact
from fleet_core.validation import validate


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fleet_core", description=__doc__)
    parser.add_argument("command", choices=["validate", "inspect"])
    parser.add_argument("manifest")
    parser.add_argument("--overlay", action="append", default=[], help="repeatable")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    registry = default_registry()
    try:
        data = load_manifest(args.manifest, args.overlay)
    except ConfigError as exc:
        if args.json:
            print(json.dumps({"valid": False, "error": str(exc)}))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    report = validate(data, registry)
    result: dict[str, Any] = report.to_dict()
    if args.command == "inspect" and report.manifest is not None:
        manifest = report.manifest
        result["topology"] = asdict(summarize(manifest.replica_set))
        result["backend_implemented"] = registry.is_implemented(manifest.backend.type)
        result["manifest"] = redact(manifest.model_dump(mode="json"))

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for issue in report.issues:
            print(f"{issue.severity:7} {issue.code} {issue.path}: {issue.message}")
        if "topology" in result:
            for key, value in result["topology"].items():
                print(f"{key.replace('_', ' ')}: {value}")
            if not result["backend_implemented"]:
                print("note: this backend is not implemented yet")
        print("valid" if report.ok else "invalid")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
