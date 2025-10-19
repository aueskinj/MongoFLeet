from pathlib import Path

import pytest
from fakes import FakeCluster
from fleet_core.backends import ActionResult, MemberState, ObservedState, default_registry
from fleet_core.config import load_manifest
from fleet_core.exceptions import FleetError
from fleet_core.local import main, up
from fleet_core.mongodb import HealthState
from fleet_core.validation import require_valid

LOCAL = Path(__file__).parents[2] / "examples" / "local.yaml"


class Recorder:
    def __init__(self, running=True):
        self.calls, self.running = [], running

    def execute(self, manifest, action, *, timeout):
        self.calls.append((action.kind.value, action.member.name))
        return ActionResult(action.operation_id, True)

    def discover(self, manifest, *, timeout):
        return ObservedState(
            {
                m.name: MemberState(m.name, True, True, self.running)
                for m in manifest.replica_set.members
            }
        )


@pytest.fixture
def manifest():
    return require_valid(load_manifest(LOCAL), default_registry())


def test_up_orders_steps_and_reports_health(manifest):
    backend, cluster = Recorder(), FakeCluster()
    report = up(manifest, backend, cluster.connect, timeout=5)
    assert report.state is HealthState.HEALTHY
    assert [c[0] for c in backend.calls] == ["install"] * 3 + ["configure"] * 3 + ["start"] * 3


def test_up_does_not_initiate_if_a_container_is_not_running(manifest):
    cluster = FakeCluster()
    with pytest.raises(FleetError, match="not running"):
        up(manifest, Recorder(running=False), cluster.connect, timeout=5)
    assert cluster.initiations == 0


@pytest.mark.parametrize(
    "argv", [["down", str(LOCAL), "--delete-data"], ["up", str(LOCAL), "--delete-data", "--yes"]]
)
def test_data_deletion_needs_explicit_confirmation(argv):
    with pytest.raises(SystemExit) as excinfo:
        main(argv)
    assert excinfo.value.code == 2


def test_production_manifest_is_refused(capsys):
    examples = LOCAL.parent
    args = ["up", str(examples / "fleet.yaml"), "--overlay", str(examples / "production.yaml")]
    assert main(args) == 3
    assert "cannot run this manifest" in capsys.readouterr().err
