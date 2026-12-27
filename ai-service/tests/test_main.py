
from app import main


def setup_worktree(monkeypatch, tmp_path, generated_result):
    """Prepare a temporary repository worktree for endpoint tests."""
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    target_file = worktree / "calculator.py"
    target_file.write_text(
        "def add(a, b):\n    return a + b\n",
        encoding="utf-8"
    )

    monkeypatch.setattr(
        main,
        "create_branch_with_worktree",
        lambda repository_name, branch_name: {
            "status": "SUCCESS",
            "worktree_path": str(worktree)
        }
    )

    monkeypatch.setattr(
        main,
        "generate_code_changes",
        lambda file_path, task: generated_result
    )

    request = main.CodeModificationRequest(
        repository_name="test-repo",
        file_path="calculator.py",
        task="Update the add function"
    )

    return request, target_file


def make_generated_result(
    modified_code="def add(a, b):\n    return a + b + 1\n",
    safety_passed=True
):
    return {
        "status": "PROPOSED",
        "file_name": "calculator.py",
        "modified_code": modified_code,
        "change_summary": "Update calculator",
        "safety_check": {"passed": safety_passed},
        "semantic_review": {"status": "PASSED"},
        "requirement_verification": {"status": "PASSED"}
    }


def make_approval_result(status="PENDING_APPROVAL"):
    return {
        "status": status,
        "change_id": "test-change-id",
        "change_summary": "Update calculator",
        "safety_status": "PASSED",
        "semantic_review_status": "PASSED",
        "human_review_status": "NOT_REQUIRED",
        "requirement_verification_status": "PASSED"
    }


def test_successful_proposal_writes_code_to_worktree(
    monkeypatch, tmp_path
):
    generated = make_generated_result()
    request, target_file = setup_worktree(
        monkeypatch, tmp_path, generated
    )

    monkeypatch.setattr(
        main,
        "save_proposed_change",
        lambda **kwargs: make_approval_result()
    )

    result = main.modify_repository_code(request)

    assert result["status"] == "PENDING_APPROVAL"
    assert target_file.read_text(encoding="utf-8") == (
        generated["modified_code"]
    )


def test_failed_safety_check_does_not_modify_worktree(
    monkeypatch, tmp_path
):
    original_code = "def add(a, b):\n    return a + b\n"

    generated = make_generated_result(safety_passed=False)
    request, target_file = setup_worktree(
        monkeypatch, tmp_path, generated
    )

    monkeypatch.setattr(
        main,
        "save_proposed_change",
        lambda **kwargs: {
            **make_approval_result("REJECTED"),
            "safety_status": "FAILED"
        }
    )

    result = main.modify_repository_code(request)

    assert result["status"] == "REJECTED"
    assert target_file.read_text(encoding="utf-8") == original_code


def test_original_file_restored_when_proposal_save_fails(
    monkeypatch, tmp_path
):
    original_code = "def add(a, b):\n    return a + b\n"

    generated = make_generated_result()
    request, target_file = setup_worktree(
        monkeypatch, tmp_path, generated
    )

    def fail_to_save(**kwargs):
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(
        main,
        "save_proposed_change",
        fail_to_save
    )

    result = main.modify_repository_code(request)

    assert result["status"] == "FAILED"
    assert "Simulated persistence failure" in result["error"]
    assert target_file.read_text(encoding="utf-8") == original_code


def test_unexpected_worktree_change_prevents_proposal_write(
    monkeypatch, tmp_path
):
    generated = make_generated_result()
    request, target_file = setup_worktree(
        monkeypatch, tmp_path, generated
    )

    unexpected_code = "# Unexpected concurrent modification\n"

    def modify_during_generation(file_path, task):
        target_file.write_text(
            unexpected_code,
            encoding="utf-8"
        )
        return generated

    monkeypatch.setattr(
        main,
        "generate_code_changes",
        modify_during_generation
    )

    save_called = False

    def track_save(**kwargs):
        nonlocal save_called
        save_called = True
        return make_approval_result()

    monkeypatch.setattr(
        main,
        "save_proposed_change",
        track_save
    )

    result = main.modify_repository_code(request)

    assert result["status"] == "FAILED"
    assert "changed unexpectedly" in result["error"]
    assert target_file.read_text(encoding="utf-8") == unexpected_code
    assert save_called is False
