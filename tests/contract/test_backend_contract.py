"""Runs the contract against an in-memory double. No real backend exists yet."""

import pytest
from contract import BackendContract
from fleet_core.backends import (
    Action,
    ActionKind,
    ActionResult,
    Backend,
    BackendProfile,
    BackendRegistry,
    MemberState,
    ObservedState,
    default_registry,
)
from fleet_core.exceptions import BackendError
from fleet_core.models import FleetManifest


@pytest.fixture
def manifest():
    return FleetManifest.model_validate(
        {
            "api_version": "mongofleet.dev/v1alpha1",
            "fleet": {"name": "t", "environment": "development"},
            "mongodb": {"version": "8.0", "install_method": "image"},
            "backend": {"type": "fake", "substrate": "container"},
            "replica_set": {"name": "rs0", "members": [{"name": "a", "host": "a"}]},
        }
    )


class FakeBackend(Backend):
    profile = BackendProfile("fake", {"container": frozenset()})

    def __init__(self):
        self.state = {}

    def discover(self, manifest, *, timeout):
        return ObservedState(
            {
                m.name: self.state.get(m.name, MemberState(m.name, False, False, False))
                for m in manifest.replica_set.members
            }
        )

    def execute(self, manifest, action: Action, *, timeout):
        name = action.member.name
        now = self.state.get(name, MemberState(name, False, False, False))
        installed, configured, running = now.installed, now.configured, now.running
        match action.kind:
            case ActionKind.INSTALL:
                installed = True
            case ActionKind.CONFIGURE if installed:
                configured = True
            case ActionKind.START if configured:
                running = True
            case ActionKind.RESTART if running:
                return ActionResult(action.operation_id, True)
            case ActionKind.STOP:
                running = False
            case ActionKind.REMOVE:
                installed = configured = running = False
            case _:
                raise BackendError(f"cannot {action.kind} {name}")
        new = MemberState(name, installed, configured, running)
        self.state[name] = new
        return ActionResult(action.operation_id, new != now)


class TestFakeBackend(BackendContract):
    error = BackendError

    @pytest.fixture
    def backend(self):
        return FakeBackend()


def test_only_docker_is_implemented():
    registry = default_registry()
    assert registry.names() == ["docker", "juju", "linux"]
    assert registry.is_implemented("docker")
    for name in ("juju", "linux"):
        assert not registry.is_implemented(name)
        with pytest.raises(BackendError, match="not implemented"):
            registry.create(name)


def test_registration_is_explicit_and_unique():
    registry = BackendRegistry()
    with pytest.raises(BackendError, match="unknown"):
        registry.create("fake")
    registry.register(FakeBackend.profile, FakeBackend)
    assert isinstance(registry.create("fake"), FakeBackend)
    with pytest.raises(BackendError, match="already"):
        registry.register(FakeBackend.profile)
