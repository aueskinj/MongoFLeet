"""The narrow interface the operations layer needs, and its PyMongo adapter."""

from collections.abc import Callable, Mapping
from typing import Any, Protocol

from fleet_core.exceptions import FleetError
from fleet_core.models import Member
from fleet_core.security import redact_text

NOT_YET_INITIALIZED = 94


class MongoCommandError(FleetError):
    """A command failed or the server was unreachable (``code`` is None)."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(redact_text(message))
        self.code = code


class AdminClient(Protocol):
    def run(self, command: Mapping[str, Any], database: str = "admin") -> Mapping[str, Any]: ...

    def close(self) -> None: ...


Connect = Callable[[Member], AdminClient]


class _PyMongoClient:
    def __init__(self, host: str, port: int, timeout: float) -> None:
        try:
            from pymongo import MongoClient
        except ImportError:
            raise MongoCommandError("install fleet-core[mongodb] to talk to MongoDB") from None

        millis = int(timeout * 1000)
        # directConnection: talk to this member only, and do not resolve the set's
        # internal host names from outside its network.
        self._client: Any = MongoClient(
            host,
            port,
            directConnection=True,
            serverSelectionTimeoutMS=millis,
            connectTimeoutMS=millis,
            socketTimeoutMS=millis,
        )

    def run(self, command: Mapping[str, Any], database: str = "admin") -> Mapping[str, Any]:
        from pymongo.errors import OperationFailure, PyMongoError

        try:
            result: Mapping[str, Any] = self._client[database].command(dict(command))
        except OperationFailure as exc:
            raise MongoCommandError(str(exc), exc.code) from None
        except PyMongoError as exc:
            raise MongoCommandError(str(exc)) from None
        return result

    def close(self) -> None:
        self._client.close()


def connect_direct(host: str, port: int, *, timeout: float = 3.0) -> AdminClient:
    """Unauthenticated, unencrypted connection: local development only."""
    return _PyMongoClient(host, port, timeout)
