"""Reject ambiguous backend switches before opening a task or creating a policy.

在打开任务或创建策略前拒绝相互冲突的后端选项。
"""

import pytest

from pivotbench.cli.main import main
from pivotbench.eval.interfaces import _interface_overrides


@pytest.mark.parametrize("interface", ["closed_action", "open_tool"])
def test_cli_rejects_combined_backends(interface, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--interface", interface, "--dry-run", "--docker-backend"])
    assert exit_info.value.code == 2
    message = capsys.readouterr().err
    assert "--docker-backend" in message and "--dry-run" in message


def test_blank_baseline_is_rejected_before_task_selection(capsys):
    with pytest.raises(SystemExit) as error:
        main(["--baseline-id", "  "])
    assert error.value.code == 2 and "--baseline-id" in capsys.readouterr().err


@pytest.mark.parametrize("timeout", ["0", "-1", "inf", "nan"])
def test_cli_rejects_invalid_policy_deadlines(timeout, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--policy-timeout", timeout])
    assert exit_info.value.code == 2 and "--policy-timeout" in capsys.readouterr().err


@pytest.mark.parametrize("action", [
    "null", "false", "[]", "{}", "42", "not JSON", '{"v":1,"v":2}',
    '{"data":{"x":0,"x":1}}', '{"v":NaN}', '{"v":1e999}',
])
def test_bad_static_input_fails_before_task_selection(action, capsys):
    with pytest.raises(SystemExit) as error:
        main(["--dry-run", "--static-action", action])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert "--static-action" in message.split("error:")[-1]
    assert "Traceback" not in message


def test_conflicting_policy_arguments_are_never_silently_ignored(capsys):
    with pytest.raises(SystemExit) as error:
        main(["--static-action", '{"type":"wait"}', "--policy-command", "unused"])
    assert error.value.code == 2
    message = capsys.readouterr().err.split("error:")[-1]
    assert "--static-action" in message and "--policy-command" in message


@pytest.mark.parametrize("mode", ["--dry-run", "--freeze-instances"])
@pytest.mark.parametrize("content", [
    "suite_id: example\nscenarios: [none]\nseeds: []",
    "suite_id: [unterminated",
])
def test_cli_reports_bad_suite_input_without_writing(mode, content, tmp_path, capsys):
    path = tmp_path / "suite.yaml"
    path.write_text(content, encoding="utf-8")
    output = tmp_path / "reports"
    with pytest.raises(SystemExit) as error:
        main([mode, "--suite", str(path), "--output-dir", str(output)])
    assert error.value.code == 2 and not output.exists()
    message = capsys.readouterr().err
    assert "error:" in message and "Traceback" not in message


def test_optional_python_flags_must_agree_with_selected_backend():
    for name in ("docker", "symbolic"):
        options = _interface_overrides({"dry_run": None}, default_backend=name)
        assert options["execution_backend"] == name
        assert options["start_containers"] is (name == "docker")
        for flag, value in (("dry_run", name == "docker"), ("start_containers", name == "symbolic")):
            with pytest.raises(ValueError, match=flag):
                _interface_overrides({"execution_backend": name, flag: value}, default_backend=name)
