from datetime import date

import pytest
from fleet_core.backends import default_registry
from fleet_core.exceptions import ManifestInvalidError
from fleet_core.models import FleetManifest, summarize
from fleet_core.validation import require_valid, validate

SECRET = "hunter2-do-not-print"


def members(data):
    return data["replica_set"]["members"]


def add(data, name, **extra):
    members(data).append({"name": name, "host": f"{name}.internal", "zone": name, **extra})


def test_clean_production_manifest(data, codes):
    assert codes(data) == set()
    assert require_valid(data, default_registry()).fleet.name == "orders"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(unknown=1),
        lambda d: d["mongodb"].update(version=8.0),
        lambda d: d["replica_set"].update(members=[]),
        lambda d: members(d)[0].update(port="27017"),
        lambda d: members(d)[0].update(host="mongodb://u:p@h"),
        lambda d: d["security"].update(password=SECRET),
        lambda d: members(d)[0].update(host="db-1:27017"),
        lambda d: members(d)[0].update(priority="5"),
        lambda d: d["security"].update(keyfile=SECRET),
        lambda d: d["mongodb"].update(version=SECRET),
    ],
)
def test_structural_errors_block_and_never_echo_values(data, mutate):
    mutate(data)
    report = validate(data, default_registry())
    assert not report.ok
    assert report.manifest is None
    assert {i.code for i in report.issues} == {"STR001"}
    assert SECRET not in str(report.to_dict())
    with pytest.raises(ManifestInvalidError) as excinfo:
        require_valid(data, default_registry())
    assert SECRET not in str(excinfo.value)


@pytest.mark.parametrize(
    ("code", "mutate"),
    [
        ("SEM001", lambda d: members(d)[1].update(name="db-1")),
        ("SEM002", lambda d: members(d)[1].update(host="DB-1.internal.")),
        ("SEM004", lambda d: [add(d, f"x-{i}") for i in range(5)]),
        ("SEM005", lambda d: members(d)[0].update(votes=0, priority=1)),
        ("SEM006", lambda d: members(d)[0].update(hidden=True, priority=2)),
        ("SEM007", lambda d: add(d, "arb", arbiter=True, priority=1)),
        ("SEM008", lambda d: [m.update(priority=0) for m in members(d)]),
        ("SEM009", lambda d: d["replica_set"].update(write_concern={"w": 4})),
        ("SEM010", lambda d: d["mongodb"].update(version="12.0")),
        ("SEM012", lambda d: d["backup"]["policies"][0].update(destination="nope")),
        ("SEM013", lambda d: d["backup"]["policies"][0].update(schedule="61 2 * * *")),
        ("SEM013", lambda d: d["backup"]["policies"][0].update(schedule="@daily")),
        ("SEM014", lambda d: d["security"].update(cluster_auth="x509", tls={})),
        ("SEM015", lambda d: d["security"]["tls"].pop("ca")),
        ("SEM016", lambda d: d["security"].pop("keyfile")),
        ("SEM017", lambda d: d["backup"]["policies"][0].update(point_in_time_recovery=True)),
        ("SEM019", lambda d: d["backup"]["destinations"][0].pop("bucket")),
        ("SEM020", lambda d: d["backup"]["policies"][0].update(retention={})),
        ("CAP001", lambda d: d["backend"].update(type="nomad")),
        ("CAP002", lambda d: d["backend"].update(substrate="kubernetes")),
        ("CAP003", lambda d: d["mongodb"].update(install_method="image")),
        ("CAP005", lambda d: d["backup"]["policies"][0].update(method="snapshot")),
        ("SAF001", lambda d: d["security"].update(authorization=False)),
        ("SAF002", lambda d: d["security"]["tls"].update(mode="preferTLS")),
        ("SAF003", lambda d: members(d).pop()),
        ("SAF004", lambda d: add(d, "db-4")),
        ("SAF006", lambda d: d["replica_set"].update(write_concern={"w": 1})),
        ("SAF007", lambda d: members(d)[1].update(host="db-1.internal", port=27018)),
        ("SAF008", lambda d: [m.update(zone="same") for m in members(d)]),
        ("SAF009", lambda d: d["security"]["keyfile"].update(provider="env")),
        ("SAF010", lambda d: d["mongodb"].update(version="6.0.29")),
        ("SAF011", lambda d: d["backup"].update(policies=[])),
        ("SAF013", lambda d: members(d)[0].update(host="127.0.0.1")),
    ],
)
def test_rule_fires(data, codes, code, mutate):
    mutate(data)
    assert code in codes(data)


def test_kubernetes_rejects_host_paths(data, codes):
    data["backend"] = {"type": "juju", "substrate": "kubernetes"}
    data["mongodb"]["install_method"] = "image"
    assert codes(data) == set()
    members(data)[0]["data_path"] = "/srv/db"
    assert codes(data) == {"CAP004"}


def test_safety_is_only_a_warning_outside_production(data):
    data["fleet"]["environment"] = "development"
    data["security"]["authorization"] = False
    report = validate(data, default_registry())
    assert report.ok
    assert "SAF001" in {i.code for i in report.issues}


def test_end_of_life_depends_on_the_date(data):
    data["mongodb"]["version"] = "7.0"
    later = validate(data, default_registry(), today=date(2027, 9, 1))
    assert "SAF010" in {i.code for i in later.errors}


def test_psa_topology_summary_and_warnings(data, codes):
    members(data)[2]["arbiter"] = True
    topo = summarize(FleetManifest.model_validate(data).replica_set)
    assert (topo.voting, topo.data_bearing_voting, topo.majority) == (3, 2, 2)
    assert (topo.election_fault_tolerance, topo.majority_write_fault_tolerance) == (1, 0)
    assert {"SAF003", "SAF005", "SAF015"} <= codes(data)


@pytest.mark.parametrize(("size", "tolerance"), [(1, 0), (3, 1), (5, 2), (7, 3)])
def test_fault_tolerance(data, size, tolerance):
    data["replica_set"]["members"] = [{"name": f"m{i}", "host": f"m{i}"} for i in range(size)]
    topo = summarize(FleetManifest.model_validate(data).replica_set)
    assert topo.election_fault_tolerance == tolerance
    assert topo.majority_write_fault_tolerance == tolerance


def test_ipv6_hosts_and_integer_priority_are_accepted(data, codes):
    members(data)[0].update(host="fd00::1", priority=5)
    assert codes(data) == set()
