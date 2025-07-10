"""MongoDB Server release lines and end-of-life dates.

Source: https://www.mongodb.com/legal/support-policy/lifecycles
(checked 2026-12-29 through search results). "Known" does not mean tested:
this project has not yet run against any server version.
"""

from datetime import date

_END_OF_LIFE: dict[str, date] = {
    "6.0": date(2025, 7, 31),
    "7.0": date(2027, 8, 31),
    "8.0": date(2029, 10, 31),
    "8.2": date(2026, 7, 31),
    "8.3": date(2029, 10, 31),
    "9.0": date(2031, 10, 31),
}


def release_line(version: str) -> str:
    return ".".join(version.split(".")[:2])


def supported_until(line: str) -> date | None:
    return _END_OF_LIFE.get(line)
