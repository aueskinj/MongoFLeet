"""Read YAML/TOML manifests and apply environment overlays.

Parse errors report a position only: echoing the offending line could print a
credential that someone pasted into the file by mistake.
"""

import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from fleet_core.exceptions import ConfigError

MAX_BYTES = 1_000_000


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys instead of keeping the last one."""


def _construct_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[str] = set()
    for key_node, _ in node.value:
        if isinstance(key_node, yaml.ScalarNode):
            if key_node.value in seen:
                mark = key_node.start_mark
                raise ConfigError(f"duplicate key at line {mark.line + 1}")
            seen.add(key_node.value)
    loader.flatten_mapping(node)
    return loader.construct_mapping(node)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def _read(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ConfigError(f"{path}: larger than {MAX_BYTES} bytes")
        text = raw.decode("utf-8")
    except OSError as exc:
        raise ConfigError(f"{path}: {exc.strerror}") from None
    except UnicodeDecodeError:
        raise ConfigError(f"{path}: not valid UTF-8") from None

    suffix = path.suffix.lower()
    try:
        if suffix in {".yaml", ".yml"}:
            data = yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader subclass
        elif suffix == ".toml":
            data = tomllib.loads(text)
        else:
            raise ConfigError(f"{path}: expected a .yaml, .yml or .toml file")
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise ConfigError(f"{path}: invalid YAML{where}") from None
    except (yaml.YAMLError, tomllib.TOMLDecodeError, RecursionError):
        raise ConfigError(f"{path}: could not be parsed") from None

    if not isinstance(data, dict):
        raise ConfigError(f"{path}: the top level must be a mapping")
    return data


def _named(items: list[Any]) -> bool:
    return bool(items) and all(
        isinstance(i, dict) and isinstance(i.get("name"), str) for i in items
    )


def merge(base: Any, overlay: Any) -> Any:
    """Deep merge per ADR 0004. Inputs are not modified."""
    if isinstance(base, dict) and isinstance(overlay, dict):
        result = dict(base)
        for key, value in overlay.items():
            result[key] = merge(base[key], value) if key in base else value
        return result
    if isinstance(base, list) and isinstance(overlay, list) and _named(base) and _named(overlay):
        for items in (base, overlay):
            names = [i["name"] for i in items]
            if len(names) != len(set(names)):
                # Merging by name would silently drop one of them.
                raise ConfigError("cannot apply overlay to a list with duplicate names")
        merged = {i["name"]: i for i in base}
        for item in overlay:
            name = item["name"]
            merged[name] = merge(merged[name], item) if name in merged else item
        return list(merged.values())
    return overlay


def load_manifest(path: Path | str, overlays: Sequence[Path | str] = ()) -> dict[str, Any]:
    """Return the merged, not yet validated, manifest data."""
    data = _read(Path(path))
    for overlay in overlays:
        data = merge(data, _read(Path(overlay)))
    return data
