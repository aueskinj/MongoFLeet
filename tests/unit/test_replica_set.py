import pytest
from fakes import FakeCluster
from fleet_core.models import FleetManifest
from fleet_core.mongodb import HealthState, build_config, collect_health, ensure_initiated
from fleet_core.mongodb.replica_set import Clock, ReplicaSetError

H1, H2, H3 = (f"db-{i}.internal:27017" for i in (1, 2, 3))


@pytest.fixture
def manifest(data):
    return FleetManifest.model_validate(data)


@pytest.fixture
def clock():
    now = [0.0]
    return Clock(lambda: now[0], lambda s: now.__setitem__(0, now[0] + s))


def codes(report):
    return {f.code for f in report.findings}


def test_initiation_is_idempotent(manifest, clock):
    cluster = FakeCluster()
    assert ensure_initiated(manifest, cluster.connect, timeout=5, clock=clock)
    assert not ensure_initiated(manifest, cluster.connect, timeout=5, clock=clock)
    assert cluster.initiations == 1
    assert cluster.config == build_config(manifest)


def test_no_initiation_while_a_member_is_unreachable(manifest, clock):
    cluster = FakeCluster()
    cluster.down.add(H3)
    with pytest.raises(ReplicaSetError, match="timed out"):
        ensure_initiated(manifest, cluster.connect, timeout=5, clock=clock)
    assert cluster.initiations == 0
    assert clock.now() == pytest.approx(5)


def test_existing_set_is_never_reconfigured(manifest, clock):
    cluster = FakeCluster()
    cluster.config = build_config(manifest)
    cluster.config["members"].pop()
    cluster.primary = H1
    with pytest.raises(ReplicaSetError, match="missing member db-3"):
        ensure_initiated(manifest, cluster.connect, timeout=5, clock=clock)
    assert cluster.initiations == 0


def test_health_states(manifest, clock):
    cluster = FakeCluster()
    assert collect_health(manifest, cluster.connect).state is HealthState.UNINITIALIZED
    ensure_initiated(manifest, cluster.connect, timeout=5, clock=clock)
    assert collect_health(manifest, cluster.connect).state is HealthState.HEALTHY

    cluster.lag[H2] = 120
    report = collect_health(manifest, cluster.connect)
    assert report.state is HealthState.DEGRADED
    assert codes(report) == {"REPLICATION_LAG"}

    cluster.lag.clear()
    cluster.down.add(H3)
    assert codes(collect_health(manifest, cluster.connect)) == {
        "MEMBER_UNREACHABLE",
        "MAJORITY_AT_RISK",
    }

    cluster.primary = None
    cluster.down.add(H2)
    report = collect_health(manifest, cluster.connect)
    assert report.state is HealthState.UNAVAILABLE
    assert "NO_PRIMARY" in codes(report)

    cluster.down.add(H1)
    assert collect_health(manifest, cluster.connect).state is HealthState.UNAVAILABLE


@pytest.mark.parametrize(
    ("used", "hours", "warns"),
    [(0.01, 0, False), (0.95, 2, True), (1.05, 2, True), (0.95, 48, False)],
)
def test_oplog_window_is_judged_only_once_the_oplog_is_full(manifest, clock, used, hours, warns):
    cluster = FakeCluster()
    cluster.oplog_used, cluster.oplog_seconds = used, hours * 3600
    ensure_initiated(manifest, cluster.connect, timeout=5, clock=clock)
    assert ("OPLOG_WINDOW_SHORT" in codes(collect_health(manifest, cluster.connect))) is warns
