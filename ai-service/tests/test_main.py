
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
    assert result["error"] == "Could not save the proposal. Please try again."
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


def setup_integration_validation(monkeypatch, tmp_path):
    """Create a real temporary Git repository for integration tests."""
    worktree = tmp_path / "integration-worktree"
    repo = main.Repo.init(worktree)

    repo.git.config("user.name", "DevPilot Test")
    repo.git.config("user.email", "test@devpilot.local")

    test_file = worktree / "README.md"
    test_file.write_text("Integration test\n", encoding="utf-8")

    repo.index.add(["README.md"])
    repo.index.commit("Initial integration commit")

    branch = repo.create_head("devpilot/integration")
    branch.checkout()

    change_id = "integration-test-change"

    change = {
        "status": "APPROVED",
        "merge_status": "MERGED",
        "repository_name": "test-repo",
        "file_path": "calculator.py",
        "original_code": "def add(a, b): return a + b",
        "modified_code": "def add(a, b): return a + b + 1",
        "merge_result": {
            "worktree_path": str(worktree),
            "integration_branch": "devpilot/integration",
            "merge_commit": repo.head.commit.hexsha
        }
    }

    monkeypatch.setattr(
        main,
        "get_proposed_change",
        lambda requested_id: change if requested_id == change_id else None
    )

    return repo, change, change_id


def test_integration_validation_successfully_validates_and_records(
    monkeypatch, tmp_path
):
    repo, change, change_id = setup_integration_validation(
        monkeypatch, tmp_path
    )

    validation_result = {
        "status": "PASSED",
        "tests_status": "PASSED"
    }

    validator_called = {}

    def fake_validator(**kwargs):
        validator_called.update(kwargs)
        return validation_result

    monkeypatch.setattr(
        main,
        "validate_proposed_change",
        fake_validator
    )

    monkeypatch.setattr(
        main,
        "record_integration_validation_result",
        lambda change_id, validation_result: {
            "status": validation_result["status"]
        }
    )

    result = main.validate_integration_change(change_id)

    assert result["status"] == "PASSED"
    assert result["integration_branch"] == "devpilot/integration"
    assert result["merge_commit"] == repo.head.commit.hexsha
    assert validator_called["worktree_path"] == str(repo.working_tree_dir)
    assert validator_called["repository_name"] == "test-repo"


def test_integration_validation_blocks_unexpected_merge_commit(
    monkeypatch, tmp_path
):
    repo, change, change_id = setup_integration_validation(
        monkeypatch, tmp_path
    )

    change["merge_result"]["merge_commit"] = "0" * 40

    validator_called = False

    def fake_validator(**kwargs):
        nonlocal validator_called
        validator_called = True
        return {"status": "PASSED"}

    monkeypatch.setattr(
        main,
        "validate_proposed_change",
        fake_validator
    )

    result = main.validate_integration_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "HEAD differs" in result["error"]
    assert validator_called is False


def test_integration_validation_blocks_unexpected_branch(
    monkeypatch, tmp_path
):
    repo, change, change_id = setup_integration_validation(
        monkeypatch, tmp_path
    )

    change["merge_result"]["integration_branch"] = "devpilot/unexpected"

    validator_called = False

    def fake_validator(**kwargs):
        nonlocal validator_called
        validator_called = True
        return {"status": "PASSED"}

    monkeypatch.setattr(
        main,
        "validate_proposed_change",
        fake_validator
    )

    result = main.validate_integration_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "not on the recorded integration branch" in result["error"]
    assert validator_called is False


def test_integration_validation_rejects_unapproved_change(
    monkeypatch, tmp_path
):
    repo, change, change_id = setup_integration_validation(
        monkeypatch, tmp_path
    )

    change["status"] = "PENDING_APPROVAL"

    validator_called = False

    def fake_validator(**kwargs):
        nonlocal validator_called
        validator_called = True
        return {"status": "PASSED"}

    monkeypatch.setattr(
        main,
        "validate_proposed_change",
        fake_validator
    )

    result = main.validate_integration_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "Only approved changes" in result["error"]
    assert validator_called is False


def setup_promotion_endpoint(monkeypatch):
    """Prepare an approved, merged and validated change for promotion tests."""

    change_id = "promotion-test-change"

    change = {
        "status": "APPROVED",
        "safety_status": "PASSED",
        "validation_status": "PASSED",
        "merge_status": "MERGED",
        "integration_validation_status": "PASSED",
        "integration_validated_merge_commit": "c" * 40,
        "repository_name": "test-repo",
        "merge_result": {
            "target_branch": "main",
            "integration_branch": "devpilot/integration",
            "target_commit": "a" * 40,
            "source_commit": "b" * 40,
            "merge_commit": "c" * 40
        }
    }

    monkeypatch.setattr(
        main,
        "get_proposed_change",
        lambda requested_id: change if requested_id == change_id else None
    )

    promotion_result = {
        "status": "PROMOTED",
        "promoted_commit": "c" * 40,
        "integration_branch": "devpilot/integration",
        "target_branch": "main"
    }

    return change, change_id, promotion_result


def test_promotion_successfully_promotes_and_records(
        monkeypatch
):
    change, change_id, promotion_result = setup_promotion_endpoint(
        monkeypatch
    )

    promotion_arguments = {}

    def fake_promote(**kwargs):
        promotion_arguments.update(kwargs)
        return promotion_result

    monkeypatch.setattr(
        main,
        "promote_integration_branch",
        fake_promote
    )

    monkeypatch.setattr(
        main,
        "record_promotion_result",
        lambda change_id, promotion_result: {
            "promotion_status": "PROMOTED",
            "promoted_commit": promotion_result["promoted_commit"]
        }
    )

    result = main.promote_validated_change(change_id)

    assert result["status"] == "PROMOTED"
    assert result["promoted_commit"] == "c" * 40
    assert promotion_arguments["repository_name"] == "test-repo"
    assert promotion_arguments["target_branch"] == "main"
    assert promotion_arguments["expected_merge_commit"] == "c" * 40


def test_promotion_rejects_missing_change(monkeypatch):
    monkeypatch.setattr(
        main,
        "get_proposed_change",
        lambda change_id: None
    )

    result = main.promote_validated_change("missing-change")

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_promotion_blocks_unapproved_change(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["status"] = "PENDING_APPROVAL"

    result = main.promote_validated_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "approved" in result["error"]


def test_promotion_blocks_failed_safety_check(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["safety_status"] = "FAILED"

    result = main.promote_validated_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "Safety checks" in result["error"]


def test_promotion_blocks_failed_automated_validation(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["validation_status"] = "FAILED"

    result = main.promote_validated_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "Automated validation" in result["error"]


def test_promotion_blocks_unmerged_change(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["merge_status"] = "PENDING"

    result = main.promote_validated_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "merged" in result["error"]


def test_promotion_blocks_failed_integration_validation(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["integration_validation_status"] = "FAILED"

    result = main.promote_validated_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "Integration validation" in result["error"]


def test_promotion_rejects_mismatched_validated_commit(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["integration_validated_merge_commit"] = "d" * 40

    result = main.promote_validated_change(change_id)

    assert result["status"] == "BLOCKED"
    assert "does not match" in result["error"]


def test_promotion_rejects_missing_merge_metadata(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)
    change["merge_result"].pop("target_commit")

    result = main.promote_validated_change(change_id)

    assert result["status"] == "FAILED"
    assert "metadata is missing" in result["error"]


def test_promotion_returns_git_failure_without_recording(monkeypatch):
    change, change_id, _ = setup_promotion_endpoint(monkeypatch)

    monkeypatch.setattr(
        main,
        "promote_integration_branch",
        lambda **kwargs: {
            "status": "FAILED",
            "error": "Target branch has changed"
        }
    )

    recording_called = False

    def fake_record(**kwargs):
        nonlocal recording_called
        recording_called = True
        return {"status": "PROMOTED"}

    monkeypatch.setattr(
        main,
        "record_promotion_result",
        fake_record
    )

    result = main.promote_validated_change(change_id)

    assert result["status"] == "FAILED"
    assert recording_called is False


def test_promotion_reports_recording_failure_after_git_promotion(
        monkeypatch
):
    change, change_id, promotion_result = setup_promotion_endpoint(
        monkeypatch
    )

    monkeypatch.setattr(
        main,
        "promote_integration_branch",
        lambda **kwargs: promotion_result
    )

    monkeypatch.setattr(
        main,
        "record_promotion_result",
        lambda **kwargs: {
            "status": "FAILED",
            "error": "Could not persist promotion"
        }
    )

    result = main.promote_validated_change(change_id)

    assert result["status"] == "PROMOTED_RECORDING_FAILED"
    assert result["promotion_result"]["promoted_commit"] == "c" * 40

def test_get_worktree_file_returns_valid_file(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    target = worktree / "calculator.py"
    target.write_text("print('hello')", encoding="utf-8")

    result = main.get_worktree_file(str(worktree), "calculator.py")

    assert result == target.resolve()


def test_get_worktree_file_returns_nested_file(tmp_path):
    worktree = tmp_path / "worktree"
    nested_dir = worktree / "src"
    nested_dir.mkdir(parents=True)

    target = nested_dir / "calculator.py"
    target.write_text("print('hello')", encoding="utf-8")

    result = main.get_worktree_file(str(worktree), "src/calculator.py")

    assert result == target.resolve()


def test_get_worktree_file_rejects_directory_traversal(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    outside_file = tmp_path / "outside.py"
    outside_file.write_text("print('outside')", encoding="utf-8")

    result = main.get_worktree_file(str(worktree), "../outside.py")

    assert result is None


def test_get_worktree_file_rejects_absolute_path(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    outside_file = tmp_path / "outside.py"
    outside_file.write_text("print('outside')", encoding="utf-8")

    result = main.get_worktree_file(str(worktree), str(outside_file))

    assert result is None


def test_get_worktree_file_rejects_symlink_outside_worktree(tmp_path):
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    outside_file = tmp_path / "outside.py"
    outside_file.write_text("print('outside')", encoding="utf-8")

    symlink = worktree / "outside_link.py"

    try:
        symlink.symlink_to(outside_file)
    except OSError:
        import pytest
        pytest.skip("Symlink creation is not permitted on this system")

    result = main.get_worktree_file(str(worktree), "outside_link.py")

    assert result is None