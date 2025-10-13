"""The backend contract against a real Docker engine.

Uses a stand-in image whose ``mongod`` only sleeps, so this checks container,
volume and network handling and says nothing about MongoDB itself.
"""

import io
import shutil
import subprocess
import tarfile
import uuid

import pytest
from contract import BackendContract
from fleet_core.backends import Action, ActionKind
from fleet_core.backends.docker import DockerBackend
from fleet_core.exceptions import BackendError
from fleet_core.models import FleetManifest

docker = pytest.importorskip("docker")
STUB = "mongofleet-test-stub:latest"
SOURCE = """
#include <signal.h>
#include <unistd.h>
static void stop(int s) { (void)s; _exit(0); }
int main(void) { signal(SIGTERM, stop); for (;;) pause(); }
"""


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    try:
        client = docker.from_env()
        client.ping()
    except Exception:
        pytest.skip("no Docker engine")
    compiler = shutil.which("gcc")
    if not compiler:
        pytest.skip("gcc is needed to build the stand-in image")
    work = tmp_path_factory.mktemp("stub")
    (work / "stub.c").write_text(SOURCE)
    subprocess.run(  # noqa: S603
        [compiler, "-static", "-o", str(work / "mongod"), str(work / "stub.c")], check=True
    )
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        tar.add(work / "mongod", arcname="usr/local/bin/mongod")
    client.api.import_image_from_data(
        archive.getvalue(), repository=STUB, changes=["ENV PATH=/usr/local/bin"]
    )
    yield client
    client.images.remove(STUB, force=True)


def make(**changes):
    data = {
        "api_version": "mongofleet.dev/v1alpha1",
        "fleet": {"name": f"t{uuid.uuid4().hex[:8]}", "environment": "development"},
        "mongodb": {"version": "8.0", "install_method": "image"},
        "backend": {"type": "docker", "substrate": "container"},
        "replica_set": {"name": "rs0", "members": [{"name": "a", "host": "a", "port": 37117}]},
        "security": {"authorization": False},
    }
    data.update(changes)
    return FleetManifest.model_validate(data)


@pytest.fixture
def manifest(engine):
    value = make()
    yield value
    DockerBackend(STUB, engine).destroy(value, timeout=20)


def run(backend, manifest, *kinds):
    member = manifest.replica_set.members[0]
    return [
        backend.execute(manifest, Action(kind, member, "op"), timeout=20).changed for kind in kinds
    ]


UP = (ActionKind.INSTALL, ActionKind.CONFIGURE, ActionKind.START)


class TestDockerBackend(BackendContract):
    error = BackendError

    @pytest.fixture
    def backend(self, engine):
        return DockerBackend(STUB, engine)


def test_data_survives_remove_and_version_change_is_refused(engine, manifest):
    backend = DockerBackend(STUB, engine)
    run(backend, manifest, *UP, ActionKind.REMOVE)
    assert backend.discover(manifest, timeout=20).members["a"].installed
    newer = make(
        fleet=manifest.fleet.model_dump(), mongodb={"version": "9.0", "install_method": "image"}
    )
    with pytest.raises(BackendError, match="upgrade"):
        run(backend, newer, ActionKind.INSTALL)


def test_running_member_is_not_recreated(engine, manifest):
    backend = DockerBackend(STUB, engine)
    run(backend, manifest, *UP)
    changed = make(fleet=manifest.fleet.model_dump(), resources={"oplog_size_mb": 2048})
    assert not backend.discover(changed, timeout=20).members["a"].configured
    with pytest.raises(BackendError, match="stop the fleet"):
        run(backend, changed, ActionKind.CONFIGURE)
    assert run(backend, changed, ActionKind.STOP, ActionKind.CONFIGURE) == [True, True]


def test_foreign_container_is_left_alone(engine, manifest):
    name = f"mongofleet_{manifest.fleet.name}_a"
    other = engine.containers.create(STUB, ["mongod"], name=name)
    try:
        with pytest.raises(BackendError, match="not created by this fleet"):
            run(DockerBackend(STUB, engine), manifest, ActionKind.REMOVE)
        assert engine.containers.get(name)
    finally:
        other.remove(force=True)


def test_unsupported_manifest_is_refused(engine):
    secured = make(security={})
    with pytest.raises(BackendError, match="authorization"):
        run(DockerBackend(STUB, engine), secured, ActionKind.INSTALL)
