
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
# -------------------------------------------------
# Isolated Git approval tests
# -------------------------------------------------

def _create_approval_test_fixture(
        monkeypatch,
        tmp_path,
        file_path="calculator.py",
        include_git_metadata=True
):
    pending_dir = tmp_path / "pending"
    backup_dir = tmp_path / "backups"
    repositories_dir = tmp_path / "repositories"
    worktrees_dir = tmp_path / "worktrees"

    repository_name = "test-repo"
    repo_dir = repositories_dir / repository_name
    worktree_dir = worktrees_dir / repository_name / "feature-test"

    for directory in (
        pending_dir,
        backup_dir,
        repo_dir,
        worktree_dir
    ):
        directory.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)
    monkeypatch.setattr(change_manager, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(
        change_manager, "REPOSITORIES_DIR", repositories_dir
    )
    monkeypatch.setattr(
        change_manager, "WORKTREES_DIR", worktrees_dir
    )

    original_code = "def calculate():\n    return 10\n"
    modified_code = "def calculate():\n    return 20\n"

    repo = change_manager.Repo.init(
        worktree_dir,
        initial_branch="feature/test"
    )

    with repo.config_writer() as config:
        config.set_value("user", "name", "DevPilot Test")
        config.set_value("user", "email", "devpilot-test@example.com")

    target_file = worktree_dir / "calculator.py"
    target_file.write_text(original_code, encoding="utf-8")

    repo.index.add(["calculator.py"])
    repo.index.commit("Initial test commit")

    target_file.write_text(modified_code, encoding="utf-8")

    proposal = change_manager.save_proposed_change(
        repository_name=repository_name,
        file_path=file_path,
        original_code=original_code,
        modified_code=modified_code,
        change_summary="Test approved change",
        branch_name=(
            "feature/test" if include_git_metadata else None
        ),
        worktree_path=(
            str(worktree_dir) if include_git_metadata else None
        ),
        safety_check={"passed": True},
        semantic_review={"status": "PASSED"},
        requirement_verification={"status": "PASSED"}
    )

    change_id = proposal["change_id"]

    proposal_file = pending_dir / f"{change_id}.json"
    change_data = change_manager.json.loads(
        proposal_file.read_text(encoding="utf-8")
    )
    change_data["validation_status"] = "PASSED"
    proposal_file.write_text(
        change_manager.json.dumps(change_data, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "repo": repo,
        "worktree_dir": worktree_dir,
        "target_file": target_file,
        "original_code": original_code,
        "modified_code": modified_code,
        "backup_dir": backup_dir
    }


def test_approval_rejects_missing_git_metadata(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(
        monkeypatch,
        tmp_path,
        include_git_metadata=False
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Proposal is missing Git worktree information"
    )


def test_approval_rejects_invalid_file_path(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(
        monkeypatch,
        tmp_path,
        file_path="../outside.py"
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Invalid repository, worktree or file path"
    )


def test_approval_rejects_wrong_git_branch(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    fixture["repo"].create_head("other-branch").checkout()

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Worktree is checked out on the wrong branch"
    )
    assert result["expected_branch"] == "feature/test"
    assert result["actual_branch"] == "other-branch"


def test_approval_rejects_modified_file_mismatch(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    fixture["target_file"].write_text(
        "tampered content\n",
        encoding="utf-8"
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert "does not match the validated proposal" in result["error"]


def test_approval_rejects_unrelated_staged_changes(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    unrelated_file = fixture["worktree_dir"] / "unrelated.txt"
    unrelated_file.write_text("unrelated change\n", encoding="utf-8")
    fixture["repo"].index.add(["unrelated.txt"])

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert "Unrelated staged changes exist" in result["error"]
    assert "unrelated.txt" in result["staged_files"]


def test_approval_commits_change_and_creates_backup(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "APPROVED"
    assert result["branch_name"] == "feature/test"
    assert result["commit_hash"]

    backup_file = fixture["backup_dir"] / (
        f"{fixture['change_id']}_calculator.py.bak"
    )

    assert backup_file.is_file()
    assert backup_file.read_text(encoding="utf-8") == (
        fixture["original_code"]
    )

    assert fixture["repo"].head.commit.message == (
        "DevPilot: Test approved change"
    )

    assert fixture["repo"].head.commit.hexsha == result["commit_hash"]

    approved_change = change_manager.get_proposed_change(
        fixture["change_id"]
    )

    assert approved_change["status"] == "APPROVED"
    assert approved_change["backup_file"] == str(backup_file)
    assert approved_change["reviewed_at"] is not None



def _integration_validation_fixture(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()

    worktree_dir = tmp_path / "integration-worktree"
    worktree_dir.mkdir()

    change = {
        "status": "APPROVED",
        "merge_status": "MERGED",
        "merge_result": {
            "worktree_path": str(worktree_dir)
        }
    }

    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)
    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: change
    )

    return {
        "change_id": "integration-test-123",
        "change": change,
        "pending_dir": pending_dir,
        "worktree_dir": worktree_dir
    }


def test_integration_validation_rejects_missing_change():
    result = change_manager.record_integration_validation_result(
        "missing-change",
        {"status": "PASSED", "worktree_path": "C:/integration"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_integration_validation_requires_approved_change(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)
    fixture["change"]["status"] = "PENDING_APPROVAL"

    result = change_manager.record_integration_validation_result(
        fixture["change_id"],
        {"status": "PASSED", "worktree_path": str(fixture["worktree_dir"])}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Only approved changes can have integration validation recorded"
    )


def test_integration_validation_requires_merged_change(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)
    fixture["change"]["merge_status"] = "PENDING"

    result = change_manager.record_integration_validation_result(
        fixture["change_id"],
        {"status": "PASSED", "worktree_path": str(fixture["worktree_dir"])}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Change must be successfully merged before integration validation"
    )


def test_integration_validation_rejects_invalid_result_type(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)

    result = change_manager.record_integration_validation_result(
        fixture["change_id"], None
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Invalid integration validation result"


def test_integration_validation_rejects_invalid_status(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)

    result = change_manager.record_integration_validation_result(
        fixture["change_id"],
        {
            "status": "UNKNOWN",
            "worktree_path": str(fixture["worktree_dir"])
        }
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Integration validation status must be PASSED or FAILED"
    )


def test_integration_validation_rejects_missing_worktree_path(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)

    result = change_manager.record_integration_validation_result(
        fixture["change_id"],
        {"status": "PASSED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Integration worktree path is missing from merge or validation result"
    )


def test_integration_validation_rejects_worktree_mismatch(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)
    wrong_worktree = tmp_path / "wrong-worktree"
    wrong_worktree.mkdir()

    result = change_manager.record_integration_validation_result(
        fixture["change_id"],
        {
            "status": "PASSED",
            "worktree_path": str(wrong_worktree)
        }
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Validation result does not belong to the recorded integration worktree"
    )


def test_integration_validation_records_successful_result(
    monkeypatch, tmp_path
):
    fixture = _integration_validation_fixture(monkeypatch, tmp_path)

    validation_result = {
        "status": "PASSED",
        "worktree_path": str(fixture["worktree_dir"]),
        "tests_run": 15
    }

    result = change_manager.record_integration_validation_result(
        fixture["change_id"],
        validation_result
    )

    assert result["change_id"] == fixture["change_id"]
    assert result["merge_status"] == "MERGED"
    assert result["integration_validation_status"] == "PASSED"
    assert result["message"] == (
        "Integration validation result recorded successfully"
    )

    saved_change = change_manager.get_proposed_change(
        fixture["change_id"]
    )

    assert saved_change["integration_validation_status"] == "PASSED"
    assert saved_change["integration_validation_result"] == validation_result
    assert saved_change["integration_validated_at"] is not None



def test_human_review_rejects_missing_change(monkeypatch):
    monkeypatch.setattr(
        change_manager, "get_proposed_change", lambda change_id: None
    )

    result = change_manager.record_human_review("missing-id", "ACCEPTED")

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_human_review_rejects_non_pending_change(monkeypatch):
    change = {
        "status": "APPROVED",
        "safety_status": "PASSED",
        "human_review_status": "PENDING"
    }
    monkeypatch.setattr(
        change_manager, "get_proposed_change", lambda change_id: change
    )

    result = change_manager.record_human_review("test-id", "ACCEPTED")

    assert result["status"] == "FAILED"
    assert result["error"] == "Change is not pending approval"


def test_human_review_rejects_failed_safety(monkeypatch):
    change = {
        "status": "PENDING_APPROVAL",
        "safety_status": "FAILED",
        "human_review_status": "PENDING"
    }
    monkeypatch.setattr(
        change_manager, "get_proposed_change", lambda change_id: change
    )

    result = change_manager.record_human_review("test-id", "ACCEPTED")

    assert result["status"] == "FAILED"
    assert result["error"] == "Safety checks must pass before human review"


def test_human_review_rejects_when_review_not_pending(monkeypatch):
    change = {
        "status": "PENDING_APPROVAL",
        "safety_status": "PASSED",
        "human_review_status": "COMPLETED"
    }
    monkeypatch.setattr(
        change_manager, "get_proposed_change", lambda change_id: change
    )

    result = change_manager.record_human_review("test-id", "ACCEPTED")

    assert result["status"] == "FAILED"
    assert result["error"] == "This proposal does not require a pending human review"


def _update_approval_proposal(fixture, **updates):
    proposal_file = (
        change_manager.PENDING_DIR / f"{fixture['change_id']}.json"
    )
    data = change_manager.json.loads(
        proposal_file.read_text(encoding="utf-8")
    )
    data.update(updates)
    proposal_file.write_text(
        change_manager.json.dumps(data, indent=4),
        encoding="utf-8"
    )


def test_approval_rejects_missing_change():
    result = change_manager.approve_change(
        "00000000-0000-0000-0000-000000000000"
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_approval_rejects_non_pending_change(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)
    _update_approval_proposal(fixture, status="APPROVED")

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Change is not pending approval"


def test_approval_rejects_failed_safety(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)
    _update_approval_proposal(fixture, safety_status="FAILED")

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Safety checks must pass before approval"


def test_approval_rejects_failed_requirement_verification(
    monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)
    _update_approval_proposal(
        fixture, requirement_verification_status="FAILED"
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Requirement verification failed. Approval is blocked."
    )


def test_approval_requires_completed_human_review(
    monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)
    _update_approval_proposal(
        fixture,
        semantic_review_status="NEEDS_REVIEW",
        human_review_status="PENDING"
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Human review is required before approval"
    )


def test_approval_rejects_unaccepted_human_review(
    monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)
    _update_approval_proposal(
        fixture,
        semantic_review_status="NEEDS_REVIEW",
        human_review_status="COMPLETED",
        human_review_decision="REJECTED"
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Human review must be accepted before approval"
    )

def test_save_validation_result_rejects_non_pending_change(
        monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    _update_approval_proposal(
        fixture,
        status="APPROVED"
    )

    result = change_manager.save_validation_result(
        fixture["change_id"],
        {"status": "PASSED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change is not pending approval"


def test_save_validation_result_rejects_failed_requirement(
        monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    _update_approval_proposal(
        fixture,
        requirement_verification_status="FAILED"
    )

    result = change_manager.save_validation_result(
        fixture["change_id"],
        {"status": "PASSED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Requirement verification failed. This proposal cannot be validated."
    )

def test_human_review_rejection_updates_proposal(
        monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    _update_approval_proposal(
        fixture,
        human_review_status="PENDING",
        human_review_decision=None
    )

    result = change_manager.record_human_review(
        fixture["change_id"],
        "REJECTED",
        comments="The proposed change needs corrections."
    )

    assert result["status"] == "REJECTED"

    rejected = change_manager.get_proposed_change(
        fixture["change_id"]
    )

    assert rejected["status"] == "REJECTED"
    assert rejected["human_review_status"] == "COMPLETED"
    assert rejected["human_review_decision"] == "REJECTED"
    assert rejected["human_review_comments"] == (
        "The proposed change needs corrections."
    )
    assert rejected["reviewed_at"] is not None

def test_get_change_diff_rejects_missing_change():
    result = change_manager.get_change_diff(
        "nonexistent-change-id"
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"

def test_approval_rejects_missing_repository(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    repo_dir = tmp_path / "repositories" / "test-repo"
    repo_dir.rmdir()

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Repository not found"


def test_approval_rejects_missing_worktree(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    _update_approval_proposal(
        fixture,
        worktree_path=str(
            fixture["worktree_dir"] / "missing-worktree"
        )
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Proposal worktree not found"

def test_approval_rejects_missing_target_file(monkeypatch, tmp_path):
    fixture = _create_approval_test_fixture(
        monkeypatch,
        tmp_path,
        file_path="missing.py"
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Target file not found in worktree"

def test_approval_rejects_git_worktree_path_mismatch(
        monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    class MismatchedRepo:
        def __init__(self, *args, **kwargs):
            self.working_tree_dir = str(
                tmp_path / "different-worktree"
            )

    monkeypatch.setattr(change_manager, "Repo", MismatchedRepo)

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Git worktree does not match proposal path"

def test_approval_handles_invalid_git_repository(
        monkeypatch, tmp_path
):
    fixture = _create_approval_test_fixture(monkeypatch, tmp_path)

    def raise_invalid_repository(*args, **kwargs):
        raise change_manager.InvalidGitRepositoryError(
            "Simulated invalid Git repository"
        )

    monkeypatch.setattr(
        change_manager,
        "Repo",
        raise_invalid_repository
    )

    result = change_manager.approve_change(fixture["change_id"])

    assert result["status"] == "FAILED"
    assert result["error"] == "Unable to verify the Git worktree for approval."


# --------------------------------------------------
# Promotion result recording tests
# --------------------------------------------------

def _promotion_fixture(monkeypatch, tmp_path):
    pending_dir = tmp_path / "pending"
    pending_dir.mkdir()

    merge_commit = "a" * 40
    integration_branch = "devpilot/integration/test-change"

    change = {
        "status": "APPROVED",
        "merge_status": "MERGED",
        "integration_validation_status": "PASSED",
        "integration_validated_merge_commit": merge_commit,
        "merge_result": {
            "merge_commit": merge_commit,
            "integration_branch": integration_branch,
            "target_branch": "main"
        }
    }

    monkeypatch.setattr(change_manager, "PENDING_DIR", pending_dir)
    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: change
    )

    return {
        "change_id": "promotion-test-123",
        "change": change,
        "pending_dir": pending_dir,
        "merge_commit": merge_commit,
        "integration_branch": integration_branch
    }


def _successful_promotion_result(fixture):
    return {
        "status": "PROMOTED",
        "promoted_commit": fixture["merge_commit"],
        "integration_branch": fixture["integration_branch"],
        "target_branch": "main"
    }


def test_promotion_recording_rejects_missing_change(monkeypatch):
    monkeypatch.setattr(
        change_manager,
        "get_proposed_change",
        lambda change_id: None
    )

    result = change_manager.record_promotion_result(
        "missing-change",
        {"status": "PROMOTED"}
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Change not found"


def test_promotion_recording_requires_approved_change(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)
    fixture["change"]["status"] = "PENDING_APPROVAL"

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        _successful_promotion_result(fixture)
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Only approved changes can be promoted"
    )


def test_promotion_recording_requires_merged_change(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)
    fixture["change"]["merge_status"] = "PENDING"

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        _successful_promotion_result(fixture)
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Change must be merged before promotion"
    )


def test_promotion_recording_requires_passed_integration_validation(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)
    fixture["change"]["integration_validation_status"] = "FAILED"

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        _successful_promotion_result(fixture)
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Integration validation has not passed"
    )


def test_promotion_recording_rejects_invalid_result(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        None
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Invalid promotion result"


def test_promotion_recording_rejects_mismatched_commit(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)

    promotion_result = _successful_promotion_result(fixture)
    promotion_result["promoted_commit"] = "b" * 40

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        promotion_result
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Promoted commit does not match the validated commit"
    )


def test_promotion_recording_rejects_mismatched_integration_branch(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)

    promotion_result = _successful_promotion_result(fixture)
    promotion_result["integration_branch"] = "devpilot/unexpected"

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        promotion_result
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Promoted integration branch does not match"
    )


def test_promotion_recording_saves_successful_result(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)
    promotion_result = _successful_promotion_result(fixture)

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        promotion_result
    )

    assert result["change_id"] == fixture["change_id"]
    assert result["promotion_status"] == "PROMOTED"
    assert result["promoted_commit"] == fixture["merge_commit"]

    saved_file = (
            fixture["pending_dir"] /
            f"{fixture['change_id']}.json"
    )

    assert saved_file.exists()

    import json

    saved_change = json.loads(
        saved_file.read_text(encoding="utf-8")
    )

    assert saved_change["promotion_status"] == "PROMOTED"
    assert saved_change["promoted_commit_hash"] == fixture["merge_commit"]
    assert saved_change["promotion_result"] == promotion_result
    assert saved_change["promoted_at"] is not None


def test_promotion_recording_rejects_duplicate_promotion(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)
    promotion_result = _successful_promotion_result(fixture)

    first_result = change_manager.record_promotion_result(
        fixture["change_id"],
        promotion_result
    )

    assert first_result["promotion_status"] == "PROMOTED"

    second_result = change_manager.record_promotion_result(
        fixture["change_id"],
        promotion_result
    )

    assert second_result["status"] == "FAILED"
    assert second_result["error"] == (
        "This change has already been promoted"
    )


def test_promotion_recording_rejects_mismatched_target_branch(
        monkeypatch, tmp_path
):
    fixture = _promotion_fixture(monkeypatch, tmp_path)

    promotion_result = _successful_promotion_result(fixture)
    promotion_result["target_branch"] = "develop"

    result = change_manager.record_promotion_result(
        fixture["change_id"],
        promotion_result
    )

    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Promoted target branch does not match"
    )
