"""An in-memory replica set answering the commands the operations layer sends.

It encodes our reading of server behaviour; only the opt-in integration tests
check that reading against a real ``mongod``.
"""

from datetime import datetime, timedelta

from fleet_core.mongodb import MongoCommandError

NOW = datetime(2026, 12, 30, 6, 0, 0)


class FakeCluster:
    def __init__(self):
        self.config = None
        self.down: set[str] = set()
        self.lag: dict[str, int] = {}
        self.primary: str | None = None
        self.initiations = 0

    def connect(self, member):
        return _Client(self, f"{member.host}:{member.port}")


class _Client:
    def __init__(self, cluster, host):
        self.cluster, self.host = cluster, host

    def close(self):
        pass

    def run(self, command, database="admin"):
        c = self.cluster
        name = next(iter(command))
        if self.host in c.down:
            raise MongoCommandError("unreachable")
        if name == "ping":
            return {"ok": 1}
        if name == "replSetInitiate":
            c.config = command[name]
            c.primary = self.host
            c.initiations += 1
            return {"ok": 1}
        if c.config is None:
            raise MongoCommandError("no replset config", 94)
        if name == "replSetGetConfig":
            return {"config": c.config}
        if name == "replSetGetStatus":
            return {"members": [self._member(m) for m in c.config["members"]]}
        raise MongoCommandError(f"unsupported {name}", 59)

    def _member(self, m):
        c, host = self.cluster, m["host"]
        up = host not in c.down
        if not up:
            state = "(not reachable/healthy)"
        elif m["arbiterOnly"]:
            state = "ARBITER"
        else:
            state = "PRIMARY" if host == c.primary else "SECONDARY"
        return {
            "name": host,
            "stateStr": state,
            "health": int(up),
            "self": host == self.host,
            "optimeDate": NOW - timedelta(seconds=c.lag.get(host, 0)),
        }
