import pytest
from fleet_core.config import load_manifest, merge
from fleet_core.exceptions import ConfigError
from fleet_core.security import redact, redact_text


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return path


def test_overlay_merges_members_by_name_without_mutating_inputs():
    base = {"m": [{"name": "a", "port": 1, "zone": "z"}, {"name": "b"}], "l": [1, 2]}
    overlay = {"m": [{"name": "a", "port": 2}, {"name": "c"}], "l": [3]}
    result = merge(base, overlay)
    assert result == {
        "m": [{"name": "a", "port": 2, "zone": "z"}, {"name": "b"}, {"name": "c"}],
        "l": [3],
    }
    assert base["m"][0]["port"] == 1


def test_overlay_never_collapses_duplicate_names():
    with pytest.raises(ConfigError, match="duplicate names"):
        merge([{"name": "a"}, {"name": "a"}], [{"name": "a"}])


def test_yaml_and_toml_with_overlay(tmp_path):
    base = write(tmp_path, "f.yaml", "fleet:\n  name: a\n  environment: development\n")
    over = write(tmp_path, "o.toml", '[fleet]\nenvironment = "production"\n')
    assert load_manifest(base, [over]) == {"fleet": {"name": "a", "environment": "production"}}


@pytest.mark.parametrize(
    ("name", "text", "match"),
    [
        ("a.yaml", "a: 1\na: 2\n", "duplicate key at line 2"),
        ("a.yaml", "password: 's3cret-value\n", "invalid YAML"),
        ("a.toml", "x = s3cret-value", "could not be parsed"),
        ("a.yaml", "- 1\n", "mapping"),
        ("a.json", "{}", "expected"),
        ("a.yaml", "x: !!python/object/apply:os.system ['id']\n", "invalid YAML"),
    ],
)
def test_bad_files(tmp_path, name, text, match):
    with pytest.raises(ConfigError, match=match) as excinfo:
        load_manifest(write(tmp_path, name, text))
    assert "s3cret" not in str(excinfo.value)


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError):
        load_manifest(tmp_path / "absent.yaml")


def test_redaction():
    reference = {"provider": "vault", "key": "kv/keyfile"}
    cleaned = redact(
        {
            "password": "p4ss",
            "keyfile": reference,
            "nested": [{"access_key": "AKIA"}],
            "uri": "mongodb://admin:p@ss@db-1:27017/admin",
        }
    )
    assert cleaned == {
        "password": "***",
        "keyfile": reference,
        "nested": [{"access_key": "***"}],
        "uri": "mongodb://***@db-1:27017/admin",
    }


def test_redacts_private_key_blocks():
    pem = "x -----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY----- y"
    assert redact_text(pem) == "x *** y"
