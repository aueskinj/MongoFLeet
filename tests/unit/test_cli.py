import json
from pathlib import Path

import pytest
from fleet_core.__main__ import main

EXAMPLES = Path(__file__).parents[2] / "examples"
BASE = str(EXAMPLES / "fleet.yaml")


@pytest.mark.parametrize("overlay", [None, "development.yaml", "production.yaml"])
def test_examples_are_valid_without_findings_in_production(overlay, capsys):
    args = ["inspect", BASE, "--json"]
    if overlay:
        args += ["--overlay", str(EXAMPLES / overlay)]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["valid"]
    assert result["backend_implemented"] is (overlay == "development.yaml")
    if overlay == "production.yaml":
        assert result["issues"] == []


def test_exit_codes(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("fleet: {}\n")
    assert main(["validate", str(bad)]) == 1
    assert "invalid" in capsys.readouterr().out
    assert main(["validate", str(tmp_path / "none.yaml"), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["valid"] is False
