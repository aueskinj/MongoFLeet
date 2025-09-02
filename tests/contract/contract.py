"""Behaviour every Backend must show. Subclass and provide ``backend`` and ``manifest``."""

import pytest
from fleet_core.backends import Action, ActionKind, Backend

ONCE = [ActionKind.INSTALL, ActionKind.CONFIGURE, ActionKind.START]


class BackendContract:
    @pytest.fixture
    def backend(self) -> Backend:
        raise NotImplementedError

    def test_discover_is_read_only(self, backend, manifest):
        first = backend.discover(manifest, timeout=5)
        assert backend.discover(manifest, timeout=5) == first

    def test_lifecycle_is_idempotent(self, backend, manifest):
        member = manifest.replica_set.members[0]
        for kind in [*ONCE, ActionKind.STOP, ActionKind.REMOVE]:
            action = Action(kind, member, f"op-{kind}")
            first = backend.execute(manifest, action, timeout=5)
            assert first.changed
            assert first.operation_id == action.operation_id
            assert not backend.execute(manifest, action, timeout=5).changed

    def test_discover_reflects_execute(self, backend, manifest):
        member = manifest.replica_set.members[0]
        for kind in ONCE:
            backend.execute(manifest, Action(kind, member, "op"), timeout=5)
        state = backend.discover(manifest, timeout=5).members[member.name]
        assert state.installed and state.configured and state.running

    def test_restart_always_changes(self, backend, manifest):
        member = manifest.replica_set.members[0]
        for kind in ONCE:
            backend.execute(manifest, Action(kind, member, "op"), timeout=5)
        for _ in range(2):
            assert backend.execute(
                manifest, Action(ActionKind.RESTART, member, "r"), timeout=5
            ).changed

    def test_impossible_action_raises(self, backend, manifest):
        member = manifest.replica_set.members[0]
        with pytest.raises(self.error):
            backend.execute(manifest, Action(ActionKind.START, member, "op"), timeout=5)
