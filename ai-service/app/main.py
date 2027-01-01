from pathlib import Path
import uuid
import logging

from fastapi import FastAPI
from pydantic import BaseModel
from git import Repo, InvalidGitRepositoryError, GitCommandError

from app.agents.task_analyzer import analyze_task
from app.agents.repository_analyzer import analyze_repository
from app.agents.code_analyzer import analyze_code_file
from app.agents.code_modifier import generate_code_changes
from app.agents.validation_agent import validate_proposed_change

from app.agents.git_agent import (
    get_repository_status,
    create_git_branch,
    create_branch_with_worktree,
    merge_git_branch,
    promote_integration_branch
)

from app.services.execution_orchestrator import execute_autonomous_task

from app.agents.change_manager import (
    save_proposed_change,
    get_proposed_change,
    save_validation_result,
    record_human_review,
    get_change_diff,
    approve_change,
    reject_change,
    record_merge_result,
    record_integration_validation_result,
    record_promotion_result
)

logger = logging.getLogger(__name__)
app = FastAPI(
    title="DevPilot AI Service",
    description="Autonomous AI Software Engineering Agent",
    version="1.0.0"
)


# ==================================================
# REQUEST MODELS
# ==================================================

class TaskRequest(BaseModel):
    title: str
    description: str


class RepositoryRequest(BaseModel):
    repo_url: str


class CodeAnalysisRequest(BaseModel):
    repository_name: str
    file_path: str


class CodeModificationRequest(BaseModel):
    repository_name: str
    file_path: str
    task: str


class AutonomousTaskRequest(BaseModel):
    repository_name: str
    file_path: str
    title: str
    description: str


class GitBranchRequest(BaseModel):
    repository_name: str
    branch_name: str


class HumanReviewRequest(BaseModel):
    decision: str
    comments: str | None = None


class MergeRequest(BaseModel):
    target_branch: str = "main"


# ==================================================
# HELPER: VALIDATE REPOSITORY FILE
# ==================================================

def get_repository_file(repository_name: str, file_path: str):
    try:
        base_dir = (
                Path(__file__).resolve().parent.parent
                / "cloned_repositories"
        ).resolve()

        # Validate repository name.
        if not isinstance(repository_name, str) or not repository_name.strip():
            return None

        # Validate file path.
        if not isinstance(file_path, str) or not file_path.strip():
            return None

        requested_path = Path(file_path)

        # Reject absolute paths and directory traversal.
        if requested_path.is_absolute() or ".." in requested_path.parts:
            return None

        # Find the repository by matching its name inside the trusted directory.
        # Do not directly join the user-provided repository name to base_dir.
        repo_dir = None

        for candidate in base_dir.iterdir():
            if candidate.name != repository_name:
                continue

            resolved_candidate = candidate.resolve()

            # Ensure the repository remains inside the trusted directory.
            resolved_candidate.relative_to(base_dir)

            if resolved_candidate.is_dir():
                repo_dir = resolved_candidate
                break

        if repo_dir is None:
            return None

        # Resolve the requested file and verify containment.
        target_file = (repo_dir / requested_path).resolve()
        target_file.relative_to(repo_dir)

        if not target_file.is_file():
            return None

        return target_file

    except (ValueError, OSError, RuntimeError, TypeError):
        return None


# ==================================================
# HELPER: VALIDATE WORKTREE FILE
# ==================================================

def get_worktree_file(worktree_path: str, file_path: str):
    try:
        worktree_dir = Path(worktree_path).resolve()
        requested_path = Path(file_path)

        # Reject absolute paths and directory traversal.
        if requested_path.is_absolute() or ".." in requested_path.parts:
            return None

        requested_relative = requested_path.as_posix()

        # Search only within the trusted worktree.
        for candidate in worktree_dir.rglob("*"):
            if not candidate.is_file():
                continue

            resolved_candidate = candidate.resolve()

            try:
                resolved_candidate.relative_to(worktree_dir)
            except ValueError:
                continue

            if candidate.relative_to(worktree_dir).as_posix() == requested_relative:
                return resolved_candidate

    except (OSError, ValueError, RuntimeError):
        return None

    return None


# ==================================================
# HOME AND HEALTH
# ==================================================

@app.get("/")
def home():

    return {
        "message": "Welcome to DevPilot AI Service",
        "status": "running"
    }


@app.get("/health")
def health_check():

    return {
        "status": "healthy",
        "service": "DevPilot AI"
    }


# ==================================================
# 1. TASK ANALYZER
# ==================================================

@app.post("/api/v1/analyze")
def analyze_coding_task(task: TaskRequest):

    return analyze_task(
        task.title,
        task.description
    )


# ==================================================
# 2. REPOSITORY ANALYZER
# ==================================================

@app.post("/api/v1/repository/analyze")
def analyze_github_repository(request: RepositoryRequest):

    return analyze_repository(request.repo_url)


# ==================================================
# 3. GIT STATUS DETECTION
# ==================================================

@app.get("/api/v1/repository/{repository_name}/git-status")
def get_git_status(repository_name: str):

    return get_repository_status(repository_name)


# ==================================================
# 4. MANUAL GIT BRANCH CREATION
# ==================================================

@app.post("/api/v1/repository/create-branch")
def create_repository_branch(request: GitBranchRequest):

    return create_git_branch(
        request.repository_name,
        request.branch_name
    )


# ==================================================
# 5. CODE ANALYZER
# ==================================================

@app.post("/api/v1/code/analyze")
def analyze_repository_code(request: CodeAnalysisRequest):

    target_file = get_repository_file(
        request.repository_name,
        request.file_path
    )

    if target_file is None:
        return {
            "status": "FAILED",
            "error": "Invalid repository or file path"
        }

    return analyze_code_file(str(target_file))


# ==================================================
# 6. CODE MODIFICATION AGENT
# ==================================================

@app.post("/api/v1/code/modify")
def modify_repository_code(request: CodeModificationRequest):

    # Generate unique proposal ID
    change_id = str(uuid.uuid4())

    branch_name = f"devpilot/change-{change_id}"

    # Create isolated branch and worktree
    worktree_result = create_branch_with_worktree(
        request.repository_name,
        branch_name
    )

    if worktree_result.get("status") != "SUCCESS":

        return {
            "status": "FAILED",
            "error": "Could not create isolated Git worktree. Please try again."
        }

    worktree_path = worktree_result["worktree_path"]

    # Resolve source file inside worktree
    target_file = get_worktree_file(
        worktree_path,
        request.file_path
    )

    if target_file is None:

        return {
            "status": "FAILED",
            "error": "File not found in committed repository snapshot",
            "change_id": change_id,
            "branch_name": branch_name,
            "worktree_path": worktree_path
        }

    # Read original source code
    original_code = target_file.read_text(
        encoding="utf-8"
    )

    # Generate modified code
    result = generate_code_changes(
        str(target_file),
        request.task
    )

    if result.get("status") != "PROPOSED":

        return {
            **result,
            "change_id": change_id,
            "branch_name": branch_name,
            "worktree_path": worktree_path
        }

    modified_code = result.get(
        "modified_code", ""
    )

    # Remove Markdown code fences
    if modified_code.startswith("```"):

        lines = modified_code.splitlines()

        if lines and lines[-1].strip() == "```":
            lines = lines[1:-1]

        modified_code = "\n".join(lines)

    if not modified_code.strip():

        return {
            "status": "FAILED",
            "error": "AI returned empty modified code",
            "change_id": change_id
        }

    # Check whether the proposal is safe to apply.
    safety_check = result.get("safety_check")
    requirement_verification = result.get(
        "requirement_verification"
    )

    safety_passed = (
            isinstance(safety_check, dict)
            and safety_check.get("passed") is True
    )

    requirement_status = (
        requirement_verification.get("status")
        if isinstance(requirement_verification, dict)
        else "NEEDS_REVIEW"
    )

    if requirement_status not in (
            "PASSED", "FAILED", "NEEDS_REVIEW"
    ):
        requirement_status = "NEEDS_REVIEW"

    # Apply changes only when deterministic safety and requirement
    # checks allow the proposal to proceed.
    if safety_passed and requirement_status != "FAILED":

        # Ensure the worktree file has not changed since it was read.
        current_code = target_file.read_text(encoding="utf-8")

        if current_code != original_code:
            return {
                "status": "FAILED",
                "error": (
                    "Worktree file changed unexpectedly. "
                    "Proposal was not applied."
                ),
                "change_id": change_id,
                "branch_name": branch_name,
                "worktree_path": worktree_path
            }

        # Write the proposed content atomically within the isolated worktree.
        temporary_file = target_file.with_name(
            f".{target_file.name}.{change_id}.tmp"
        )

        try:
            temporary_file.write_text(
                modified_code,
                encoding="utf-8"
            )
            temporary_file.replace(target_file)

        except OSError:
            logger.exception("Failed to apply proposed code to worktree")

            if temporary_file.exists():
                temporary_file.unlink()

            return {
                "status": "FAILED",
                "error": "Could not apply proposed code. Please try again.",
                "change_id": change_id,
                "branch_name": branch_name,
                "worktree_path": worktree_path
            }

    # Save proposal with safety and semantic review results.
    try:
        approval = save_proposed_change(
            repository_name=request.repository_name,
            file_path=request.file_path,
            original_code=original_code,
            modified_code=modified_code,
            change_summary=result.get("change_summary", ""),
            branch_name=branch_name,
            change_id=change_id,
            worktree_path=worktree_path,
            safety_check=safety_check,
            semantic_review=result.get("semantic_review"),
            requirement_verification=requirement_verification
        )

    except Exception:
        logger.exception("Failed to save proposed change")

        # Restore the original worktree file if proposal persistence fails.
        if safety_passed and requirement_status != "FAILED":
            try:
                rollback_file = target_file.with_name(
                    f".{target_file.name}.{change_id}.rollback"
                )
                rollback_file.write_text(
                    original_code,
                    encoding="utf-8"
                )
                rollback_file.replace(target_file)

            except OSError:
                logger.exception(
                    "Failed to restore original worktree file after proposal save failure"
                )
                return {
                    "status": "FAILED",
                    "error": "Could not save the proposal or restore the original file.",
                    "change_id": change_id,
                    "branch_name": branch_name,
                    "worktree_path": worktree_path
                }

        return {
            "status": "FAILED",
            "error": "Could not save the proposal. Please try again.",
            "change_id": change_id,
            "branch_name": branch_name,
            "worktree_path": worktree_path
        }

    # Defensive rollback if the change manager rejects the proposal.
    if (
            approval.get("status") != "PENDING_APPROVAL"
            and safety_passed
            and requirement_status != "FAILED"
    ):
        try:
            rollback_file = target_file.with_name(
                f".{target_file.name}.{change_id}.rollback"
            )
            rollback_file.write_text(
                original_code,
                encoding="utf-8"
            )
            rollback_file.replace(target_file)
        except OSError:
            logger.exception(
                "Failed to restore original worktree file after proposal rejection"
            )
            return {
                "status": "FAILED",
                "error": "Proposal was rejected, but restoring the original file failed.",
                "change_id": change_id,
                "branch_name": branch_name,
                "worktree_path": worktree_path
            }

    # Return immediately if safety checks or requirement verification failed.
    if approval["status"] == "REJECTED":

        requirement_status = approval.get(
            "requirement_verification_status", "NEEDS_REVIEW"
        )

        if requirement_status == "FAILED":
            rejection_message = (
                "Proposal rejected because one or more explicit "
                "requirements were not satisfied."
            )
        else:
            rejection_message = (
                "Proposal rejected because deterministic "
                "safety checks failed."
            )

        return {
            "change_id": approval["change_id"],
            "status": "REJECTED",
            "safety_status": approval["safety_status"],
            "requirement_verification_status": requirement_status,
            "safety_check": result.get("safety_check"),
            "requirement_verification": result.get("requirement_verification"),
            "message": rejection_message
        }

    return {
        "file_name": result.get("file_name"),
        "change_id": approval["change_id"],
        "change_summary": approval["change_summary"],
        "branch_name": branch_name,
        "worktree_path": worktree_path,
        "status": approval["status"],
        "safety_status": approval["safety_status"],
        "semantic_review_status": approval["semantic_review_status"],
        "human_review_status": approval["human_review_status"],
        "requirement_verification_status": approval.get(
            "requirement_verification_status", "NEEDS_REVIEW"
        ),
        "safety_check": result.get("safety_check"),
        "semantic_review": result.get("semantic_review"),
        "requirement_verification": result.get("requirement_verification"),
        "message": (
            "Proposal created. Complete human review if required, "
            "then run automated validation."
        )
    }


@app.post("/api/v1/tasks/execute")
def execute_autonomous_task_endpoint(request: AutonomousTaskRequest):
    return execute_autonomous_task(
        repository_name=request.repository_name,
        file_path=request.file_path,
        title=request.title,
        description=request.description,
        task_analyzer=analyze_task,
        file_resolver=get_repository_file,
        code_analyzer=analyze_code_file,
        code_modifier=lambda repository_name, file_path, task: (
            modify_repository_code(
                CodeModificationRequest(
                    repository_name=repository_name,
                    file_path=file_path,
                    task=task
                )
            )
        )
    )


# ==================================================
# 7. HUMAN APPROVAL SYSTEM
# ==================================================

@app.get("/api/v1/changes/{change_id}")
def get_change_details(change_id: str):

    change = get_proposed_change(change_id)

    if change is None:

        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    return change


# ==================================================
# 8. HUMAN REVIEW
# ==================================================

@app.post("/api/v1/changes/{change_id}/review")
def review_code_change(
        change_id: str,
        request: HumanReviewRequest
):

    return record_human_review(
        change_id=change_id,
        decision=request.decision.upper(),
        comments=request.comments
    )


# ==================================================
# 9. VIEW CODE DIFF
# ==================================================

@app.get("/api/v1/changes/{change_id}/diff")
def view_code_diff(change_id: str):

    return get_change_diff(change_id)


# ==================================================
# 10. AUTOMATED CODE VALIDATION AGENT
# ==================================================

@app.post("/api/v1/changes/{change_id}/validate")
def validate_code_change(change_id: str):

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

    # Safety check gate
    if change.get("safety_status") != "PASSED":

        return {
            "status": "FAILED",
            "error": "Safety checks must pass before automated validation"
        }

    # Requirement verification gate
    requirement_status = change.get(
        "requirement_verification_status", "NEEDS_REVIEW"
    )

    if requirement_status == "FAILED":
        return {
            "status": "BLOCKED",
            "error": "Requirement verification failed. Automated validation is blocked.",
            "requirement_verification": change.get("requirement_verification")
        }

    # Human review is required if either review system reports uncertainty.
    requires_human_review = (
            change.get("semantic_review_status") == "NEEDS_REVIEW"
            or requirement_status == "NEEDS_REVIEW"
    )

    if requires_human_review:

        if change.get("human_review_status") != "COMPLETED":

            return {
                "status": "BLOCKED",
                "error": "Human review must be completed before validation"
            }

        if change.get("human_review_decision") != "ACCEPTED":

            return {
                "status": "BLOCKED",
                "error": "Human review must be accepted before validation"
            }

    # Run automated validation
    result = validate_proposed_change(
        repository_name=change["repository_name"],
        file_path=change["file_path"],
        original_code=change["original_code"],
        modified_code=change["modified_code"],
        worktree_path=change["worktree_path"]
    )

    saved_result = save_validation_result(
        change_id,
        result
    )

    if saved_result.get("error"):
        return saved_result

    return result


# ==================================================
# 11. APPROVE CODE CHANGES
# ==================================================

@app.post("/api/v1/changes/{change_id}/approve")
def approve_code_change(change_id: str):

    return approve_change(change_id)


# ==================================================
# 12. REJECT CODE CHANGES
# ==================================================

@app.post("/api/v1/changes/{change_id}/reject")
def reject_code_change(change_id: str):

    return reject_change(change_id)


# ==================================================
# 13. MERGE APPROVED CODE CHANGES
# ==================================================

@app.post("/api/v1/changes/{change_id}/merge")
def merge_approved_code_change(
        change_id: str,
        request: MergeRequest
):

    # 1. Retrieve proposal
    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    # 2. Only approved proposals can be merged
    if change.get("status") != "APPROVED":
        return {
            "status": "BLOCKED",
            "error": "Only approved changes can be merged"
        }

    # 3. Verify safety and validation gates
    if change.get("safety_status") != "PASSED":
        return {
            "status": "BLOCKED",
            "error": "Safety checks must pass before merging"
        }

    if change.get("validation_status") != "PASSED":
        return {
            "status": "BLOCKED",
            "error": "Automated validation must pass before merging"
        }

    # 4. Verify required proposal metadata
    repository_name = change.get("repository_name")
    source_branch = change.get("branch_name")
    approved_commit = change.get("commit_hash")

    if not all([repository_name, source_branch, approved_commit]):
        return {
            "status": "FAILED",
            "error": "Approved proposal is missing repository, branch, or commit information"
        }

    # 5. Verify source branch still points to the approved commit.
    # This prevents merging branch changes made after approval.
    repositories_dir = (
            Path(__file__).resolve().parent.parent
            / "cloned_repositories"
    ).resolve()

    try:
        repository_path = (
                repositories_dir / repository_name
        ).resolve()

        repository_path.relative_to(repositories_dir)

        if not repository_path.is_dir():
            return {
                "status": "FAILED",
                "error": "Repository not found"
            }

        source_repo = Repo(
            repository_path,
            search_parent_directories=True
        )

        actual_repository_root = Path(
            source_repo.working_tree_dir
        ).resolve()

        actual_repository_root.relative_to(repositories_dir)

        if source_branch not in [
            branch.name for branch in source_repo.branches
        ]:
            return {
                "status": "FAILED",
                "error": "Approved source branch no longer exists"
            }

        actual_source_commit = source_repo.commit(
            source_branch
        ).hexsha

        if actual_source_commit != approved_commit:
            return {
                "status": "BLOCKED",
                "error": (
                    "Source branch has changed since approval. "
                    "The current branch commit does not match "
                    "the approved commit."
                ),
                "approved_commit": approved_commit,
                "actual_source_commit": actual_source_commit
            }

    except (ValueError, InvalidGitRepositoryError, GitCommandError):
        logger.exception("Could not verify approved source branch")
        return {
            "status": "FAILED",
            "error": "Could not verify the approved source branch."
        }

    except Exception:
        logger.exception("Unexpected error during source branch verification")
        return {
            "status": "FAILED",
            "error": "An unexpected error occurred during source branch verification."
        }

    # 6. Execute merge in an isolated integration worktree
    merge_result = merge_git_branch(
        repository_name=repository_name,
        source_branch=source_branch,
        target_branch=request.target_branch,
        change_id=change_id
    )

    # 7. Stop if merge failed or conflicts occurred
    if merge_result.get("status") != "MERGED":
        return merge_result

    # 8. Confirm the merge used the approved source commit
    if merge_result.get("source_commit") != approved_commit:
        return {
            "status": "FAILED",
            "error": (
                "Merge source commit does not match the approved commit. "
                "The integration worktree has been preserved for inspection."
            ),
            "approved_commit": approved_commit,
            "merged_source_commit": merge_result.get("source_commit"),
            "merge_result": merge_result
        }

    # 9. Record successful merge
    recorded_result = record_merge_result(
        change_id=change_id,
        merge_result=merge_result
    )

    if recorded_result.get("status") != "MERGED":
        return {
            "status": "FAILED",
            "error": (
                "Merge completed, but recording the merge result failed. "
                "The integration branch and worktree have been preserved."
            ),
            "merge_result": merge_result,
            "recording_result": recorded_result
        }

    return {
        "status": "MERGED",
        "change_id": change_id,
        "source_branch": source_branch,
        "target_branch": request.target_branch,
        "integration_branch": merge_result["integration_branch"],
        "source_commit": merge_result["source_commit"],
        "merge_commit": merge_result["merge_commit"],
        "worktree_path": merge_result["worktree_path"],
        "message": (
            "Approved change successfully merged into "
            "the isolated integration branch. The original "
            "target branch was not modified."
        )
    }


# ==================================================
# 14. POST-MERGE INTEGRATION VALIDATION
# ==================================================

@app.post("/api/v1/changes/{change_id}/validate-integration")
def validate_integration_change(change_id: str):

    # 1. Retrieve the approved proposal and recorded merge result.
    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    if change.get("status") != "APPROVED":
        return {
            "status": "BLOCKED",
            "error": "Only approved changes can undergo integration validation"
        }

    if change.get("merge_status") != "MERGED":
        return {
            "status": "BLOCKED",
            "error": "The change must be successfully merged before integration validation"
        }

    merge_result = change.get("merge_result") or {}
    integration_worktree = merge_result.get("worktree_path")
    integration_branch = merge_result.get("integration_branch")
    expected_merge_commit = merge_result.get("merge_commit")

    if not all([integration_worktree, integration_branch, expected_merge_commit]):
        return {
            "status": "FAILED",
            "error": "Recorded merge result is missing integration worktree or commit information"
        }

    # 2. Confirm the recorded worktree is still on the expected integration
    # branch and at the exact merge commit before running any tests.
    try:
        integration_repo = Repo(
            integration_worktree,
            search_parent_directories=False
        )

        actual_worktree = Path(
            integration_repo.working_tree_dir
        ).resolve()
        expected_worktree = Path(integration_worktree).resolve()

        if actual_worktree != expected_worktree:
            return {
                "status": "BLOCKED",
                "error": "Integration worktree path does not match the recorded path"
            }

        if integration_repo.head.is_detached:
            return {
                "status": "BLOCKED",
                "error": "Integration worktree is in detached HEAD state"
            }

        actual_branch = integration_repo.active_branch.name
        if actual_branch != integration_branch:
            return {
                "status": "BLOCKED",
                "error": "Integration worktree is not on the recorded integration branch",
                "expected_branch": integration_branch,
                "actual_branch": actual_branch
            }

        actual_commit = integration_repo.head.commit.hexsha
        if actual_commit != expected_merge_commit:
            return {
                "status": "BLOCKED",
                "error": "Integration branch HEAD differs from the recorded merge commit",
                "expected_merge_commit": expected_merge_commit,
                "actual_commit": actual_commit
            }

    except (InvalidGitRepositoryError, GitCommandError, ValueError) as e:
        return {
            "status": "FAILED",
            "error": f"Could not verify integration worktree: {str(e)}"
        }
    except Exception as e:
        return {
            "status": "FAILED",
            "error": f"Integration worktree verification failed: {str(e)}"
        }

    # 3. Run the existing validator against the isolated integration worktree.
    validation_result = validate_proposed_change(
        repository_name=change["repository_name"],
        file_path=change["file_path"],
        original_code=change["original_code"],
        modified_code=change["modified_code"],
        worktree_path=str(expected_worktree)
    )

    # 4. Persist the integration validation result against this proposal.
    recording_result = record_integration_validation_result(
        change_id=change_id,
        validation_result=validation_result
    )

    if recording_result.get("status") != validation_result.get("status"):
        return {
            "status": "FAILED",
            "error": (
                "Integration validation ran, but recording its result failed. "
                "The integration branch and worktree have been preserved."
            ),
            "validation_result": validation_result,
            "recording_result": recording_result
        }

    return {
        "status": validation_result.get("status"),
        "change_id": change_id,
        "integration_branch": integration_branch,
        "merge_commit": expected_merge_commit,
        "validation_result": validation_result,
        "recording_result": recording_result
    }

# ==================================================
# 15. PROMOTE VALIDATED INTEGRATION CHANGES
# ==================================================

@app.post("/api/v1/changes/{change_id}/promote")
def promote_validated_change(change_id: str):

    # 1. Retrieve the proposal.
    change = get_proposed_change(change_id)

    if change is None:
        return {
            "status": "FAILED",
            "error": "Change not found"
        }

    # 2. Verify approval.
    if change.get("status") != "APPROVED":
        return {
            "status": "BLOCKED",
            "error": "Only approved changes can be promoted"
        }

    # 3. Verify original safety and validation gates.
    if change.get("safety_status") != "PASSED":
        return {
            "status": "BLOCKED",
            "error": "Safety checks must pass before promotion"
        }

    if change.get("validation_status") != "PASSED":
        return {
            "status": "BLOCKED",
            "error": "Automated validation must pass before promotion"
        }

    # 4. Require a successful merge and integration validation.
    if change.get("merge_status") != "MERGED":
        return {
            "status": "BLOCKED",
            "error": "Change must be merged before promotion"
        }

    if change.get("integration_validation_status") != "PASSED":
        return {
            "status": "BLOCKED",
            "error": "Integration validation must pass before promotion"
        }

    # 5. Verify recorded merge metadata.
    merge_result = change.get("merge_result") or {}

    repository_name = change.get("repository_name")
    target_branch = merge_result.get("target_branch")
    integration_branch = merge_result.get("integration_branch")
    target_commit = merge_result.get("target_commit")
    source_commit = merge_result.get("source_commit")
    merge_commit = merge_result.get("merge_commit")

    validated_merge_commit = change.get(
        "integration_validated_merge_commit"
    )

    if not all([
        repository_name,
        target_branch,
        integration_branch,
        target_commit,
        source_commit,
        merge_commit,
        validated_merge_commit
    ]):
        return {
            "status": "FAILED",
            "error": "Required promotion metadata is missing"
        }

    # 6. Ensure the exact validated commit is being promoted.
    if validated_merge_commit != merge_commit:
        return {
            "status": "BLOCKED",
            "error": "Validated commit does not match the recorded merge commit"
        }

    # 7. Promote using the Git agent's safety checks.
    promotion_result = promote_integration_branch(
        repository_name=repository_name,
        target_branch=target_branch,
        integration_branch=integration_branch,
        expected_target_commit=target_commit,
        expected_source_commit=source_commit,
        expected_merge_commit=merge_commit,
        validated_merge_commit=validated_merge_commit
    )

    if promotion_result.get("status") != "PROMOTED":
        return promotion_result

    # 8. Persist the successful promotion.
    recording_result = record_promotion_result(
        change_id=change_id,
        promotion_result=promotion_result
    )

    if recording_result.get("promotion_status") != "PROMOTED":
        return {
            "status": "PROMOTED_RECORDING_FAILED",
            "error": (
                "Git promotion succeeded, but recording the result failed. "
                "The promoted commit is already on the target branch."
            ),
            "promotion_result": promotion_result,
            "recording_result": recording_result
        }

    # 9. Return the final result.
    return {
        "status": "PROMOTED",
        "change_id": change_id,
        "target_branch": target_branch,
        "integration_branch": integration_branch,
        "promoted_commit": promotion_result.get("promoted_commit"),
        "promotion_result": promotion_result,
        "recording_result": recording_result,
        "message": "Validated integration changes successfully promoted."
    }
