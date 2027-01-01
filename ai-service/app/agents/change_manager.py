import json
import uuid
import difflib
import re
import logging

from pathlib import Path
from datetime import datetime, timezone

from git import Repo, InvalidGitRepositoryError, GitCommandError

logger = logging.getLogger(__name__)

# -------------------------
# Directory Configuration
# -------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

PENDING_DIR = BASE_DIR / "pending_changes"
BACKUP_DIR = BASE_DIR / "backups"

REPOSITORIES_DIR = (
        BASE_DIR.parent / "cloned_repositories"
).resolve()

WORKTREES_DIR = Path(r"C:\dpw").resolve()

PENDING_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


# -------------------------
# Save Proposed Change
# -------------------------

def save_proposed_change(
        repository_name,
        file_path,
        original_code,
        modified_code,
        change_summary,
        branch_name=None,
        change_id=None,
        worktree_path=None,
        safety_check=None,
        semantic_review=None,
        requirement_verification=None
):

    if change_id is None:
        change_id = str(uuid.uuid4())

    # Fail closed if safety checks are missing or unsuccessful.
    safety_passed = (
            isinstance(safety_check, dict)
            and safety_check.get("passed") is True
    )

    semantic_status = (
        semantic_review.get("status")
        if isinstance(semantic_review, dict)
        else "NEEDS_REVIEW"
    )

    requirement_status = (
        requirement_verification.get("status")
        if isinstance(requirement_verification, dict)
        else "NEEDS_REVIEW"
    )

    if requirement_status not in ("PASSED", "FAILED", "NEEDS_REVIEW"):
        requirement_status = "NEEDS_REVIEW"

    initial_status = (
        "PENDING_APPROVAL"
        if safety_passed and requirement_status != "FAILED"
        else "REJECTED"
    )

    change_data = {
        "change_id": change_id,
        "repository_name": repository_name,
        "file_path": file_path,
        "original_code": original_code,
        "modified_code": modified_code,
        "change_summary": change_summary,
        "branch_name": branch_name,
        "worktree_path": worktree_path,

        "status": initial_status,

        "safety_check": safety_check,
        "safety_status": (
            "PASSED" if safety_passed else "FAILED"
        ),

        "semantic_review": semantic_review,
        "semantic_review_status": semantic_status,

        "requirement_verification": requirement_verification,
        "requirement_verification_status": requirement_status,

        "human_review_status": (
            "PENDING"
            if (
                    semantic_status == "NEEDS_REVIEW"
                    or requirement_status == "NEEDS_REVIEW"
            )
            else "NOT_REQUIRED"
        ),

        "human_review_decision": None,
        "human_review_comments": None,

        "validation_status": "NOT_RUN",
        "validation_result": None,

        "created_at": datetime.now(timezone.utc).isoformat()
    }

    if not safety_passed or requirement_status == "FAILED":
        change_data["reviewed_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change_data, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "change_summary": change_summary,
        "branch_name": branch_name,
        "worktree_path": worktree_path,
        "status": initial_status,
        "safety_status": change_data["safety_status"],
        "semantic_review_status": semantic_status,
        "requirement_verification_status": requirement_status,
        "human_review_status": change_data["human_review_status"]
    }


# -------------------------
# Get Proposed Change
# -------------------------

def get_proposed_change(change_id):

    try:
        change_id = str(uuid.UUID(change_id))
    except (ValueError, TypeError, AttributeError):
        return None

    change_file = PENDING_DIR / f"{change_id}.json"

    if not change_file.is_file():
        return None

    return json.loads(
        change_file.read_text(encoding="utf-8")
    )


# -------------------------
# Save Validation Result
# -------------------------

def save_validation_result(change_id, validation_result):

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change["status"] != "PENDING_APPROVAL":
        return {
            "status": "FAILED",
            "error": "Change is not pending approval"
        }

    requirement_status = change.get(
        "requirement_verification_status",
        "NEEDS_REVIEW"
    )

    if requirement_status == "FAILED":
        return {
            "status": "FAILED",
            "error": "Requirement verification failed. This proposal cannot be validated."
        }

    if requirement_status == "NEEDS_REVIEW":
        if (
                change.get("human_review_status") != "COMPLETED"
                or change.get("human_review_decision") != "ACCEPTED"
        ):
            return {
                "status": "FAILED",
                "error": "Human review must accept the requirement verification before validation."
            }

    validation_status = validation_result.get(
        "status", "FAILED"
    )

    change["validation_status"] = validation_status
    change["validation_result"] = validation_result

    change["validated_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "validation_status": validation_status,
        "message": "Validation result saved"
    }


# -------------------------
# Record Human Review
# -------------------------

def record_human_review(change_id, decision, comments=None):

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change.get("status") != "PENDING_APPROVAL":
        return {
            "status": "FAILED",
            "error": "Change is not pending approval"
        }

    if change.get("safety_status") != "PASSED":
        return {
            "status": "FAILED",
            "error": "Safety checks must pass before human review"
        }

    if change.get("human_review_status") != "PENDING":
        return {
            "status": "FAILED",
            "error": "This proposal does not require a pending human review"
        }

    if decision not in ("ACCEPTED", "REJECTED"):
        return {
            "status": "FAILED",
            "error": "Decision must be ACCEPTED or REJECTED"
        }

    change["human_review_decision"] = decision
    change["human_review_comments"] = comments
    change["human_review_status"] = "COMPLETED"

    change["human_reviewed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    if decision == "REJECTED":
        change["status"] = "REJECTED"
        change["reviewed_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "status": change["status"],
        "human_review_status": change["human_review_status"],
        "human_review_decision": decision,
        "message": "Human review decision recorded"
    }


# -------------------------
# Get Proposed Change Diff
# -------------------------

def get_change_diff(change_id):

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    original_code = change.get("original_code", "")
    modified_code = change.get("modified_code", "")

    diff_lines = list(difflib.unified_diff(
        original_code.splitlines(),
        modified_code.splitlines(),
        fromfile="Original Code",
        tofile="Proposed Code",
        lineterm=""
    ))

    additions = sum(
        1 for line in diff_lines
        if line.startswith("+") and not line.startswith("+++")
    )

    deletions = sum(
        1 for line in diff_lines
        if line.startswith("-") and not line.startswith("---")
    )

    risk_patterns = {
        "Dynamic code execution": r"\beval\s*\(|\bexec\s*\(",
        "Shell command execution": r"os\.system\s*\(|shell\s*=\s*True",
        "Destructive file operations": r"shutil\.rmtree\s*\(|\.unlink\s*\(",
        "Database destructive operations": r"\b(DROP\s+TABLE|TRUNCATE\s+TABLE)\b",
        "Hardcoded credentials": r"(password|secret|api_key|access_token)\s*=\s*['\"]",
        "Authentication changes": r"(permitAll\s*\(|csrf\s*\(\s*disable)"
    }

    detected_risks = []

    for risk_name, pattern in risk_patterns.items():

        if re.search(
                pattern,
                modified_code,
                flags=re.IGNORECASE
        ):
            detected_risks.append(risk_name)

    return {
        "status": "SUCCESS",
        "change_id": change_id,
        "file_path": change.get("file_path"),
        "change_summary": change.get("change_summary"),
        "proposal_status": change.get("status"),
        "validation_status": change.get("validation_status"),
        "safety_status": change.get("safety_status"),
        "semantic_review_status": change.get("semantic_review_status"),
        "requirement_verification_status": change.get(
            "requirement_verification_status",
            "NEEDS_REVIEW"
        ),
        "human_review_status": change.get("human_review_status"),
        "statistics": {
            "additions": additions,
            "deletions": deletions,
            "total_changes": additions + deletions
        },
        "diff": "\n".join(diff_lines),
        "risk_analysis": {
            "risk_detected": len(detected_risks) > 0,
            "warnings": detected_risks
        }
    }


# -------------------------
# Reject Proposed Change
# -------------------------

def reject_change(change_id):

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change["status"] != "PENDING_APPROVAL":
        return {
            "status": "FAILED",
            "error": "Change is not pending approval"
        }

    change["status"] = "REJECTED"

    change["reviewed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "status": "REJECTED",
        "message": "Proposed changes rejected"
    }


# -------------------------
# Approve Proposed Change
# -------------------------

def approve_change(change_id):

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change["status"] != "PENDING_APPROVAL":
        return {
            "status": "FAILED",
            "error": "Change is not pending approval"
        }

    # Require successful deterministic safety checks
    if change.get("safety_status") != "PASSED":
        return {
            "status": "FAILED",
            "error": "Safety checks must pass before approval",
            "safety_status": change.get("safety_status", "NOT_RUN")
        }

    # Requirement verification is an independent approval gate.
    requirement_status = change.get(
        "requirement_verification_status",
        "NEEDS_REVIEW"
    )

    if requirement_status == "FAILED":
        return {
            "status": "FAILED",
            "error": "Requirement verification failed. Approval is blocked.",
            "requirement_verification_status": requirement_status
        }

    # Require explicit human review when either reviewer flags uncertainty.
    requires_human_review = (
            change.get("semantic_review_status") == "NEEDS_REVIEW"
            or requirement_status == "NEEDS_REVIEW"
    )

    if requires_human_review:
        if change.get("human_review_status") != "COMPLETED":
            return {
                "status": "FAILED",
                "error": "Human review is required before approval"
            }

        if change.get("human_review_decision") != "ACCEPTED":
            return {
                "status": "FAILED",
                "error": "Human review must be accepted before approval"
            }

    # Require successful validation
    if change.get("validation_status") != "PASSED":
        return {
            "status": "FAILED",
            "error": "Automated validation must pass before approval",
            "validation_status": change.get(
                "validation_status", "NOT_RUN"
            )
        }

    repository_name = change.get("repository_name")
    branch_name = change.get("branch_name")
    worktree_path = change.get("worktree_path")
    file_path = change.get("file_path")

    if not all([
        repository_name,
        branch_name,
        worktree_path,
        file_path
    ]):
        return {
            "status": "FAILED",
            "error": "Proposal is missing Git worktree information"
        }

    # Validate repository and worktree paths
    try:
        repo_dir = (
                REPOSITORIES_DIR / repository_name
        ).resolve()

        repo_dir.relative_to(REPOSITORIES_DIR)

        if not repo_dir.is_dir():
            return {
                "status": "FAILED",
                "error": "Repository not found"
            }

        worktree_dir = Path(worktree_path).resolve()

        worktree_dir.relative_to(WORKTREES_DIR)

        expected_parent = (
                WORKTREES_DIR / repository_name
        ).resolve()

        worktree_dir.relative_to(expected_parent)

        if not worktree_dir.is_dir():
            return {
                "status": "FAILED",
                "error": "Proposal worktree not found"
            }

        target_file = (
                worktree_dir / file_path
        ).resolve()

        target_file.relative_to(worktree_dir)

    except (ValueError, OSError):
        return {
            "status": "FAILED",
            "error": "Invalid repository, worktree or file path"
        }

    if not target_file.is_file():
        return {
            "status": "FAILED",
            "error": "Target file not found in worktree"
        }

    # Open isolated Git worktree
    try:
        repo = Repo(
            worktree_dir,
            search_parent_directories=False
        )

        actual_worktree = Path(
            repo.working_tree_dir
        ).resolve()

        if actual_worktree != worktree_dir:
            return {
                "status": "FAILED",
                "error": "Git worktree does not match proposal path"
            }

        if repo.active_branch.name != branch_name:
            return {
                "status": "FAILED",
                "error": "Worktree is checked out on the wrong branch",
                "expected_branch": branch_name,
                "actual_branch": repo.active_branch.name
            }

    except (InvalidGitRepositoryError, GitCommandError):
        logger.exception("Failed to open Git worktree during change approval")
        return {
            "status": "FAILED",
            "error": "Unable to verify the Git worktree for approval."
        }

    # Verify exact proposed contents
    original_code = change["original_code"]
    modified_code = change["modified_code"]

    current_code = target_file.read_text(
        encoding="utf-8"
    )

    if current_code != modified_code:
        return {
            "status": "FAILED",
            "error": (
                "Worktree file does not match the validated proposal. "
                "Run validation again before approval."
            )
        }

    # Create backup
    backup_file = BACKUP_DIR / (
        f"{change_id}_{target_file.name}.bak"
    )

    backup_file.write_text(
        original_code,
        encoding="utf-8"
    )

    try:
        # Stage only the approved file
        # Reject pre-existing staged changes to prevent unrelated commits.
        staged_before = [
            item.a_path
            for item in repo.index.diff("HEAD")
        ]

        if staged_before:
            return {
                "status": "FAILED",
                "error": "Unrelated staged changes exist. Unstage or commit them before approval.",
                "staged_files": staged_before
            }

        # Stage only the approved file.
        relative_file_path = target_file.relative_to(
            worktree_dir
        ).as_posix()

        repo.git.add("--", relative_file_path)

        staged_files = [
            item.a_path
            for item in repo.index.diff("HEAD")
        ]

        if set(staged_files) != {relative_file_path}:
            return {
                "status": "FAILED",
                "error": "Staged files do not match the approved file.",
                "staged_files": staged_files
            }

        # Commit approved change
        repo.index.commit(
            f"DevPilot: {change.get('change_summary', 'Approved code change')}"
        )

    except GitCommandError:
        logger.exception("Git operation failed during change approval")
        return {
            "status": "FAILED",
            "error": "Git operation failed while approving the change."
        }

    except Exception:
        logger.exception("Unexpected error during change approval")
        return {
            "status": "FAILED",
            "error": "An unexpected error occurred while approving the change."
        }

    # Update proposal status
    change["status"] = "APPROVED"

    change["reviewed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    change["backup_file"] = str(backup_file)

    change["commit_hash"] = repo.head.commit.hexsha

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "status": "APPROVED",
        "branch_name": branch_name,
        "commit_hash": repo.head.commit.hexsha,
        "message": "Approved changes committed to isolated Git branch",
        "backup_file": str(backup_file)
    }


# -------------------------
# Record Merge Result
# -------------------------

def record_merge_result(change_id, merge_result):

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    # Only approved proposals can be merged.
    if change.get("status") != "APPROVED":
        return {
            "status": "FAILED",
            "error": "Only approved changes can be merged"
        }

    # Recheck the safety and validation gates.
    if change.get("safety_status") != "PASSED":
        return {
            "status": "FAILED",
            "error": "Safety checks have not passed"
        }

    if change.get("validation_status") != "PASSED":
        return {
            "status": "FAILED",
            "error": "Automated validation has not passed"
        }

    # Do not record a second successful merge.
    if change.get("merge_status") == "MERGED":
        return {
            "status": "FAILED",
            "error": "This change has already been merged",
            "merge_commit": change.get("merge_commit_hash")
        }

    if not isinstance(merge_result, dict):
        return {
            "status": "FAILED",
            "error": "Invalid merge result"
        }

    if merge_result.get("status") != "MERGED":
        return {
            "status": "FAILED",
            "error": "Merge operation was not successful"
        }

    required_fields = ["integration_branch", "merge_commit"]

    if not all(merge_result.get(field) for field in required_fields):
        return {
            "status": "FAILED",
            "error": "Merge result is missing required information"
        }

    if merge_result.get("source_branch") != change.get("branch_name"):
        return {
            "status": "FAILED",
            "error": (
                "Merged source branch does not match "
                "the approved proposal"
            )
        }

    # Record the merge without changing the original approval status.
    change["merge_status"] = "MERGED"
    change["integration_branch"] = merge_result["integration_branch"]
    change["merge_commit_hash"] = merge_result["merge_commit"]
    change["merge_result"] = merge_result
    change["merged_at"] = datetime.now(timezone.utc).isoformat()

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "status": "MERGED",
        "integration_branch": change["integration_branch"],
        "merge_commit": change["merge_commit_hash"],
        "message": "Merge result recorded successfully"
    }

# -------------------------
# Record Integration Validation Result
# -------------------------

def record_integration_validation_result(change_id, validation_result):
    """
    Record validation performed against the isolated integration worktree.
    Store the exact merge commit when available.
    """

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change.get("status") != "APPROVED":
        return {
            "status": "FAILED",
            "error": (
                "Only approved changes can have "
                "integration validation recorded"
            )
        }

    if change.get("merge_status") != "MERGED":
        return {
            "status": "FAILED",
            "error": (
                "Change must be successfully merged before "
                "integration validation"
            )
        }

    if not isinstance(validation_result, dict):
        return {
            "status": "FAILED",
            "error": "Invalid integration validation result"
        }

    validation_status = validation_result.get("status")

    if validation_status not in ("PASSED", "FAILED"):
        return {
            "status": "FAILED",
            "error": (
                "Integration validation status must be PASSED or FAILED"
            )
        }

    merge_result = change.get("merge_result") or {}

    expected_worktree = merge_result.get("worktree_path")
    actual_worktree = validation_result.get("worktree_path")

    if not expected_worktree or not actual_worktree:
        return {
            "status": "FAILED",
            "error": (
                "Integration worktree path is missing from merge "
                "or validation result"
            )
        }

    try:
        expected_path = Path(expected_worktree).resolve()
        actual_path = Path(actual_worktree).resolve()

    except (OSError, TypeError, ValueError) as exc:
        return {
            "status": "FAILED",
            "error": f"Invalid integration worktree path: {str(exc)}"
        }

    if expected_path != actual_path:
        return {
            "status": "FAILED",
            "error": (
                "Validation result does not belong to "
                "the recorded integration worktree"
            ),
            "expected_worktree_path": str(expected_path),
            "actual_worktree_path": str(actual_path)
        }

    # Store the merge commit that was validated, if available.
    change["integration_validated_merge_commit"] = (
        merge_result.get("merge_commit")
    )

    change["integration_validation_status"] = validation_status
    change["integration_validation_result"] = validation_result
    change["integration_validated_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "merge_status": change.get("merge_status"),
        "integration_validation_status": validation_status,
        "message": "Integration validation result recorded successfully"
    }

# -------------------------
# Record Promotion Result
# -------------------------

def record_promotion_result(change_id, promotion_result):
    """
    Record successful promotion of a validated integration commit
    into the original target branch.
    """

    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change.get("status") != "APPROVED":
        return {
            "status": "FAILED",
            "error": "Only approved changes can be promoted"
        }

    if change.get("merge_status") != "MERGED":
        return {
            "status": "FAILED",
            "error": "Change must be merged before promotion"
        }

    if change.get("integration_validation_status") != "PASSED":
        return {
            "status": "FAILED",
            "error": "Integration validation has not passed"
        }

    if not isinstance(promotion_result, dict):
        return {
            "status": "FAILED",
            "error": "Invalid promotion result"
        }

    if promotion_result.get("status") != "PROMOTED":
        return {
            "status": "FAILED",
            "error": "Promotion operation was not successful"
        }

    merge_result = change.get("merge_result") or {}

    expected_commit = merge_result.get("merge_commit")
    validated_commit = change.get(
        "integration_validated_merge_commit"
    )
    promoted_commit = promotion_result.get("promoted_commit")

    if not expected_commit or not validated_commit:
        return {
            "status": "FAILED",
            "error": "Validated merge commit information is missing"
        }

    if expected_commit != validated_commit:
        return {
            "status": "FAILED",
            "error": "Recorded validation does not match the merge commit"
        }

    if promoted_commit != validated_commit:
        return {
            "status": "FAILED",
            "error": "Promoted commit does not match the validated commit"
        }

    if (
            promotion_result.get("integration_branch")
            != merge_result.get("integration_branch")
    ):
        return {
            "status": "FAILED",
            "error": "Promoted integration branch does not match"
        }

    if (
            promotion_result.get("target_branch")
            != merge_result.get("target_branch")
    ):
        return {
            "status": "FAILED",
            "error": "Promoted target branch does not match"
        }

    if change.get("promotion_status") == "PROMOTED":
        return {
            "status": "FAILED",
            "error": "This change has already been promoted"
        }

    change["promotion_status"] = "PROMOTED"
    change["promotion_result"] = promotion_result
    change["promoted_commit_hash"] = promoted_commit
    change["promoted_at"] = datetime.now(timezone.utc).isoformat()

    change_file = PENDING_DIR / f"{change_id}.json"

    change_file.write_text(
        json.dumps(change, indent=4),
        encoding="utf-8"
    )

    return {
        "change_id": change_id,
        "promotion_status": "PROMOTED",
        "promoted_commit": promoted_commit,
        "message": "Promotion result recorded successfully"
    }
