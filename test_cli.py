import json
import subprocess
import sys
from pathlib import Path

from deskpet import Project, save_project


ROOT = Path(__file__).parent


def invoke(*args):
    return subprocess.run([sys.executable, str(ROOT / "deskpet.py"), *map(str, args)],
                          cwd=ROOT, text=True, encoding="utf-8", capture_output=True)


def test_help_and_version():
    assert invoke("--help").returncode == 0
    result = invoke("--language", "en", "--version")
    assert result.returncode == 0
    assert "Kantan Deskpet" in result.stdout


def test_validate_and_info_json(tmp_path):
    pet = tmp_path / "測試.deskpet"
    save_project(Project("2D"), pet)
    valid = invoke("validate", pet, "--json")
    assert valid.returncode == 0
    assert json.loads(valid.stdout)["ok"] is True
    details = json.loads(invoke("info", pet, "--json").stdout)
    assert details["mode"] == "2D"
    assert Path(details["file"]).name == "測試.deskpet"


def test_validation_failure_has_stable_json(tmp_path):
    result = invoke("validate", tmp_path / "absent.deskpet", "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 2
    assert payload["ok"] is False
    assert payload["error"]["code"] == "file_not_found"


def test_language_flag_and_invalid_project(tmp_path):
    pet = tmp_path / "bad.deskpet"
    pet.write_text("{}", encoding="utf-8")
    result = invoke("--language", "ja", "validate", pet, "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 3
    assert payload["error"]["code"] == "invalid_project"
    assert payload["error"]["message"]


def test_reject_unsupported_project_versions(tmp_path):
    pet = tmp_path / "unsupported.deskpet"
    for mode, version in (("Skeletal", 1), ("Skeletal", 2), ("2D", 2)):
        save_project(Project(mode), pet)
        data = json.loads(pet.read_bytes())
        data["version"] = version
        pet.write_text(json.dumps(data), encoding="utf-8")
        result = invoke("validate", pet, "--json")
        assert result.returncode == 3
        assert json.loads(result.stdout)["error"]["code"] == "invalid_project"


def test_reject_incomplete_saves_without_rewriting(tmp_path):
    pet = tmp_path / "incomplete.deskpet"
    for mode, key in (("2D", "holds"), ("Skeletal", "lengths")):
        save_project(Project(mode), pet)
        data = json.loads(pet.read_bytes())
        del data["animation"][key]["Idle"]
        original = json.dumps(data).encode()
        pet.write_bytes(original)
        result = invoke("info", pet, "--json")
        assert result.returncode == 3
        assert json.loads(result.stdout)["error"]["code"] == "invalid_project"
        assert pet.read_bytes() == original


def test_launch_grammar():
    from cli import parse
    for target in ("2D", "Skeletal", "питомец 1.deskpet"):
        args = parse(["--language", "ja", "--edit", target])
        assert args.target == target and args.edit and args.command is None
    assert parse([]).target is None


def test_invalid_arguments_and_schema_version():
    for args in (("validate",), ("--language", "invalid", "info", "x"), ("--edit", "info", "x")):
        result = invoke(*args, "--json")
        assert result.returncode == 1 and json.loads(result.stdout)["error"]["code"] == "usage"
    pet = ROOT / "production/fixtures/skeletal.deskpet"
    before = pet.read_bytes()
    result = invoke("info", pet, "--language", "zh_TW", "--json")
    assert json.loads(result.stdout)["version"] == 3
    assert pet.read_bytes() == before


def test_product_names():
    for code, name in (("ru", "Kantan Deskpet"), ("zh_CN", "简单桌宠"),
                       ("zh_TW", "簡單桌寵"), ("ja", "簡単デスクペット")):
        assert invoke("--language", code, "--version").stdout.strip() == f"{name} 0.2"


def test_chat_launch_options():
    from cli import parse
    args = parse(["pet.deskpet", "--position", "-500,150", "--stay", "--chat"])
    assert args.chat and args.position == (-500, 150) and args.stay
    assert parse(["--chat-expanded", "pet.deskpet"]).chat_expanded
    assert not parse(["pet.deskpet"]).chat
    for options in (["--chat"], ["--edit", "--chat", "a"], ["--chat", "validate", "a"],
                    ["--chat", "--chat-expanded", "a"], ["a", "--position", "4,2,3"],
                    ["a", "--position", "no"], ["--stay", "2D"]):
        try:
            parse(options)
        except ValueError:
            continue
        raise AssertionError(options)
