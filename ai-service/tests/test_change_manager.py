
from app.agents import change_manager


def test_save_and_get_proposed_change(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    backup_dir = tmp_path / "backups"
    pending_dir.mkdir()
    backup_dir.mkdir()

    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)
    monkeypatch.setattr(change_manager, "BACKUP_DIR", backup_dir)

    result = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="def add(a, b):\n    return a + b\n",
        modified_code="def add(a, b):\n    return a + b + 1\n",
        change_summary="Update calculator",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    retrieved = change_manager.get_proposed_change(result["change_id"])

    assert retrieved is not None
    assert retrieved["repository_name"] == "test-repo"
    assert retrieved["status"] == "PENDING_APPROVAL"


def test_reject_proposal_when_safety_fails(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    result = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Unsafe change",
        safety_check={"passed": False},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    assert result["status"] == "REJECTED"
    assert result["safety_status"] == "FAILED"


def test_human_review_required_for_uncertain_proposal(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    result = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Review required",
        safety_check={"passed": True},
        semantic_review={"status": "NEEDS_REVIEW"},
        requirement_verification={"status": "PASSED"}
    )

    assert result["status"] == "PENDING_APPROVAL"
    assert result["human_review_status"] == "PENDING"


def test_invalid_human_review_decision(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Review test",
        safety_check={"passed": True},
        semantic_review={"status": "NEEDS_REVIEW"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.record_human_review(
        proposal["change_id"], "MAYBE"
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Decision must be ACCEPTED or REJECTED"


def test_accept_human_review(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Review test",
        safety_check={"passed": True},
        semantic_review={"status": "NEEDS_REVIEW"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.record_human_review(
        proposal["change_id"],
        "ACCEPTED",
        comments="Reviewed and accepted"
    )

    assert result["status"] == "PENDING_APPROVAL"
    assert result["human_review_status"] == "COMPLETED"
    assert result["human_review_decision"] == "ACCEPTED"


def test_change_diff_statistics_and_risk_detection(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="def calculate():\n    return 10\n",
        modified_code=(
            "def calculate():\n"
            "    password = 'secret123'\n"
            "    eval('print(10)')\n"
            "    return 20\n"
        ),
        change_summary="Update calculation",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.get_change_diff(proposal["change_id"])

    assert result["status"] == "SUCCESS"
    assert result["statistics"]["additions"] == 3
    assert result["statistics"]["deletions"] == 1
    assert result["statistics"]["total_changes"] == 4
    assert result["risk_analysis"]["risk_detected"] is True
    assert "Dynamic code execution" in result["risk_analysis"]["warnings"]
    assert "Hardcoded credentials" in result["risk_analysis"]["warnings"]

def test_approval_blocked_when_validation_not_run(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()

    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Approval gate test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.approve_change(proposal["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Automated validation must pass before approval"
    assert result["validation_status"] == "NOT_RUN"

def test_save_validation_result_for_missing_change():
    result = change_manager.save_validation_result(
        "invalid-change-id",
        {"status": "PASSED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_save_validation_result_requires_accepted_human_review(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Validation review test",
        safety_check={"passed": True},
        semantic_review={"status": "NEEDS_REVIEW"},
        requirement_verification={"status": "NEEDS_REVIEW"}
    )

    result = change_manager.save_validation_result(
        proposal["change_id"],
        {"status": "PASSED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Human review must accept the requirement verification before validation."
    )

def test_save_successful_validation_result(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Successful validation test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.save_validation_result(
        proposal["change_id"],
        {"status": "PASSED", "tests_run": 5}
    )

    assert result["validation_status"] == "PASSED"
    assert result["message"] == "Validation result saved"

    retrieved = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    assert retrieved["validation_status"] == "PASSED"
    assert retrieved["validation_result"]["tests_run"] == 5

def test_reject_change_successfully(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Reject test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.reject_change(proposal["change_id"])

    assert result["status"] == "REJECTED"
    assert result["message"] == "Proposed changes rejected"

    retrieved = change_manager.get_proposed_change(proposal["change_id"])
    assert retrieved["status"] == "REJECTED"
    assert retrieved["reviewed_at"] is not None


def test_reject_missing_change():
    result = change_manager.reject_change("invalid-change-id")

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_reject_change_not_pending(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Already rejected",
        safety_check={"passed": False},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.reject_change(proposal["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Change is not pending approval"

def test_record_merge_result_for_missing_change():
    result = change_manager.record_merge_result(
        "invalid-change-id",
        {"status": "MERGED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_record_merge_result_requires_approved_change(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Merge approval test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {
            "status": "MERGED",
            "integration_branch": "main",
            "merge_commit": "abc123",
            "source_branch": "feature/test"
        }
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Only approved changes can be merged"

def test_record_merge_result_successfully(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Successful merge test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "PASSED"
    approved_change["branch_name"] = "feature/test"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {
            "status": "MERGED",
            "integration_branch": "devpilot/integration",
            "merge_commit": "abc123",
            "source_branch": "feature/test"
        }
    )

    assert result["status"] == "MERGED"
    assert result["integration_branch"] == "devpilot/integration"
    assert result["merge_commit"] == "abc123"
    assert result["message"] == "Merge result recorded successfully"

def test_record_merge_result_blocks_failed_safety(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Safety gate test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "FAILED"
    approved_change["validation_status"] = "PASSED"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {"status": "MERGED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Safety checks have not passed"

def test_record_merge_result_blocks_failed_validation(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Validation gate test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "FAILED"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {"status": "MERGED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Automated validation has not passed"

def test_record_merge_result_prevents_duplicate_merge(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Duplicate merge test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "PASSED"
    approved_change["merge_status"] = "MERGED"
    approved_change["merge_commit_hash"] = "prior123"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {"status": "MERGED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "This change has already been merged"
    assert result["merge_commit"] == "prior123"

def test_record_merge_result_rejects_invalid_result(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Invalid merge result test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "PASSED"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        None
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Invalid merge result"

def test_record_merge_result_rejects_failed_merge_operation(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Failed merge operation test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "PASSED"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {"status": "FAILED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Merge operation was not successful"

def test_record_merge_result_rejects_missing_required_information(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Missing merge information test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "PASSED"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {"status": "MERGED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Merge result is missing required information"

def test_record_merge_result_rejects_source_branch_mismatch(
        monkeypatch, tmp_path
):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()
    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)

    proposal = change_manager.save_proposed_change(
        repository_name="test-repo",
        file_path="calculator.py",
        original_code="original",
        modified_code="modified",
        change_summary="Source branch mismatch test",
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    approved_change = change_manager.get_proposed_change(
        proposal["change_id"]
    )

    approved_change["status"] = "APPROVED"
    approved_change["safety_status"] = "PASSED"
    approved_change["validation_status"] = "PASSED"
    approved_change["branch_name"] = "feature/approved"

    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: approved_change
    )

    result = change_manager.record_merge_result(
        proposal["change_id"],
        {
            "status": "MERGED",
            "integration_branch": "devpilot/integration",
            "merge_commit": "abc123",
            "source_branch": "feature/unapproved"
        }
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Merged source branch does not match the approved proposal"
    )