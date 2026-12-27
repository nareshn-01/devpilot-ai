
import subprocess
import sys

from app.agents import validation_agent


def test_python_validation_passes_when_pytest_passes(tmp_path, monkeypatch):
    target_file = tmp_path / "example.py"
    target_file.write_text("value = 10\n", encoding="utf-8")

    def mock_run(command, **kwargs):
        assert command == [sys.executable, "-m", "pytest", "-q"]
        assert kwargs["cwd"] == str(tmp_path)

        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout="5 passed in 0.10s",
            stderr=""
        )

    monkeypatch.setattr(validation_agent.subprocess, "run", mock_run)

    result = validation_agent.validate_python_change(
        tmp_path, target_file
    )

    assert result["status"] == "PASSED"
    assert result["validation_report"]["syntax_status"] == "PASSED"
    assert result["validation_report"]["tests_status"] == "PASSED"


def test_python_validation_fails_when_pytest_fails(tmp_path, monkeypatch):
    target_file = tmp_path / "example.py"
    target_file.write_text("value = 10\n", encoding="utf-8")

    monkeypatch.setattr(
        validation_agent.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args,
            returncode=1,
            stdout="1 failed",
            stderr=""
        )
    )

    result = validation_agent.validate_python_change(
        tmp_path, target_file
    )

    assert result["status"] == "FAILED"
    assert result["validation_report"]["tests_status"] == "FAILED"


def test_python_validation_fails_when_no_tests_are_collected(
        tmp_path, monkeypatch
):
    target_file = tmp_path / "example.py"
    target_file.write_text("value = 10\n", encoding="utf-8")

    monkeypatch.setattr(
        validation_agent.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args=args,
            returncode=5,
            stdout="no tests ran",
            stderr=""
        )
    )

    result = validation_agent.validate_python_change(
        tmp_path, target_file
    )

    assert result["status"] == "FAILED"
    assert result["validation_report"]["tests_status"] == "FAILED"
    assert result["validation_report"]["tests_discovered"] == 0
    assert "collected no tests" in result["message"]


def test_python_validation_fails_on_syntax_error(tmp_path, monkeypatch):
    target_file = tmp_path / "example.py"
    target_file.write_text("def broken(\n", encoding="utf-8")

    def unexpected_run(*args, **kwargs):
        raise AssertionError("pytest must not run for invalid Python syntax")

    monkeypatch.setattr(validation_agent.subprocess, "run", unexpected_run)

    result = validation_agent.validate_python_change(
        tmp_path, target_file
    )

    assert result["status"] == "FAILED"
    assert result["validation_report"]["syntax_status"] == "FAILED"
    assert result["validation_report"]["tests_status"] == "NOT_RUN"


def test_python_validation_fails_on_timeout(tmp_path, monkeypatch):
    target_file = tmp_path / "example.py"
    target_file.write_text("value = 10\n", encoding="utf-8")

    def mock_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(
            cmd=args[0],
            timeout=300
        )

    monkeypatch.setattr(validation_agent.subprocess, "run", mock_run)

    result = validation_agent.validate_python_change(
        tmp_path, target_file
    )

    assert result["status"] == "FAILED"
    assert result["validation_report"]["tests_status"] == "FAILED"
    assert "timed out" in result["message"]
