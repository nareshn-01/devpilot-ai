
from pathlib import Path

from git import Repo, InvalidGitRepositoryError, GitCommandError


BASE_DIR = Path(__file__).resolve().parent.parent

REPOSITORIES_DIR = (
    BASE_DIR.parent / "cloned_repositories"
).resolve()

WORKTREES_DIR = Path(r"C:\dpw").resolve()


# ==================================================
# INTERNAL REPOSITORY VALIDATION
# ==================================================

def _get_repository(repository_name: str):

    repo_path = (
        REPOSITORIES_DIR / repository_name
    ).resolve()

    repo_path.relative_to(REPOSITORIES_DIR)

    if not repo_path.is_dir():
        raise ValueError("Repository not found")

    repo = Repo(
        repo_path,
        search_parent_directories=True
    )

    repository_root = Path(
        repo.working_tree_dir
    ).resolve()

    repository_root.relative_to(REPOSITORIES_DIR)

    return repo, repo_path


# ==================================================
# GET REPOSITORY STATUS
# ==================================================

def get_repository_status(repository_name: str):

    try:
        repo, repo_path = _get_repository(
            repository_name
        )

        try:
            current_branch = repo.active_branch.name
        except TypeError:
            current_branch = "DETACHED_HEAD"

        modified_files = [
            item.a_path
            for item in repo.index.diff(None)
        ]

        staged_files = [
            item.a_path
            for item in repo.index.diff("HEAD")
        ]

        untracked_files = list(repo.untracked_files)

        is_clean = not repo.is_dirty(
            untracked_files=True
        )

        return {
            "status": "SUCCESS",
            "repository": repository_name,
            "branch": current_branch,
            "is_clean": is_clean,
            "modified_files": modified_files,
            "staged_files": staged_files,
            "untracked_files": untracked_files,
            "message": (
                "Working tree is clean"
                if is_clean
                else "Repository contains uncommitted changes"
            )
        }

    except (ValueError, InvalidGitRepositoryError):
        return {
            "status": "FAILED",
            "error": "Invalid Git repository or repository path"
        }

    except GitCommandError as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }

    except Exception as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }


# ==================================================
# CREATE GIT BRANCH
# ==================================================

def create_git_branch(
    repository_name: str,
    branch_name: str
):

    try:
        repo, repo_path = _get_repository(
            repository_name
        )

        repo.git.check_ref_format(
            "--branch",
            branch_name
        )

        if branch_name in [
            branch.name for branch in repo.branches
        ]:
            return {
                "status": "FAILED",
                "error": "Branch already exists"
            }

        new_branch = repo.create_head(branch_name)

        try:
            base_branch = repo.active_branch.name
        except TypeError:
            base_branch = "DETACHED_HEAD"

        return {
            "status": "SUCCESS",
            "repository": repository_name,
            "branch": new_branch.name,
            "base_branch": base_branch,
            "checked_out": False,
            "message": "Git branch created successfully"
        }

    except ValueError as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }

    except (InvalidGitRepositoryError, GitCommandError) as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }

    except Exception as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }


# ==================================================
# CREATE BRANCH WITH ISOLATED WORKTREE
# ==================================================

def create_branch_with_worktree(
    repository_name: str,
    branch_name: str
):

    repo = None
    branch_created = False

    try:
        repo, repo_path = _get_repository(
            repository_name
        )

        repo.git.check_ref_format(
            "--branch",
            branch_name
        )

        if branch_name in [
            branch.name for branch in repo.branches
        ]:
            return {
                "status": "FAILED",
                "error": "Branch already exists"
            }

        worktree_name = branch_name.replace(
            "/", "__"
        )

        worktree_path = (
            WORKTREES_DIR
            / repository_name
            / worktree_name
        ).resolve()

        worktree_path.relative_to(WORKTREES_DIR)

        if worktree_path.exists():
            return {
                "status": "FAILED",
                "error": "Worktree directory already exists"
            }

        worktree_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        new_branch = repo.create_head(
            branch_name
        )

        branch_created = True

        repo.git.worktree(
            "add",
            str(worktree_path),
            new_branch.name
        )

        return {
            "status": "SUCCESS",
            "repository": repository_name,
            "branch": new_branch.name,
            "worktree_path": str(worktree_path),
            "base_commit": new_branch.commit.hexsha,
            "checked_out": True,
            "message": (
                "Git branch and isolated worktree "
                "created successfully"
            )
        }

    except ValueError as e:
        return {
            "status": "FAILED",
            "error": str(e)
        }

    except (InvalidGitRepositoryError, GitCommandError) as e:

        if repo is not None and branch_created:
            try:
                repo.delete_head(
                    branch_name,
                    force=False
                )
            except Exception:
                pass

        return {
            "status": "FAILED",
            "error": str(e)
        }

    except Exception as e:

        if repo is not None and branch_created:
            try:
                repo.delete_head(
                    branch_name,
                    force=False
                )
            except Exception:
                pass

        return {
            "status": "FAILED",
            "error": str(e)
        }


# ==================================================
# MERGE APPROVED BRANCH INTO ISOLATED INTEGRATION BRANCH
# ==================================================

def merge_git_branch(
    repository_name: str,
    source_branch: str,
    target_branch: str,
    change_id: str
):

    repo = None
    integration_branch_created = False

    try:

        # --------------------------------------------------
        # 1. Validate repository
        # --------------------------------------------------

        repo, repo_path = _get_repository(
            repository_name
        )

        # --------------------------------------------------
        # 2. Validate branch names
        # --------------------------------------------------

        repo.git.check_ref_format(
            "--branch",
            source_branch
        )

        repo.git.check_ref_format(
            "--branch",
            target_branch
        )

        integration_branch = (
            f"devpilot/integration/{change_id}"
        )

        repo.git.check_ref_format(
            "--branch",
            integration_branch
        )

        # --------------------------------------------------
        # 3. Verify source branch
        # --------------------------------------------------

        if source_branch not in [
            branch.name for branch in repo.branches
        ]:
            return {
                "status": "FAILED",
                "error": "Source branch not found"
            }

        source_commit = repo.commit(
            source_branch
        )

        # --------------------------------------------------
        # 4. Verify target branch
        # --------------------------------------------------

        if target_branch not in [
            branch.name for branch in repo.branches
        ]:
            return {
                "status": "FAILED",
                "error": "Target branch not found"
            }

        target_commit = repo.commit(
            target_branch
        )

        # --------------------------------------------------
        # 5. Prevent duplicate integration branch
        # --------------------------------------------------

        if integration_branch in [
            branch.name for branch in repo.branches
        ]:
            return {
                "status": "FAILED",
                "error": (
                    "Integration branch already exists. "
                    "Existing branch was preserved."
                ),
                "integration_branch": integration_branch
            }

        # --------------------------------------------------
        # 6. Create isolated integration worktree
        # --------------------------------------------------

        worktree_name = integration_branch.replace(
            "/", "__"
        )

        integration_worktree = (
            WORKTREES_DIR
            / repository_name
            / worktree_name
        ).resolve()

        integration_worktree.relative_to(
            WORKTREES_DIR
        )

        if integration_worktree.exists():
            return {
                "status": "FAILED",
                "error": (
                    "Integration worktree path already exists. "
                    "Existing files were preserved."
                )
            }

        integration_worktree.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        # Create integration branch from target commit
        new_branch = repo.create_head(
            integration_branch,
            target_commit
        )

        integration_branch_created = True

        # Create isolated worktree
        repo.git.worktree(
            "add",
            str(integration_worktree),
            new_branch.name
        )

        # --------------------------------------------------
        # 7. Open integration worktree
        # --------------------------------------------------

        integration_repo = Repo(
            integration_worktree
        )

        if integration_repo.is_dirty(
            untracked_files=True
        ):
            return {
                "status": "FAILED",
                "error": (
                    "Integration worktree is not clean. "
                    "No merge was attempted."
                ),
                "integration_branch": integration_branch,
                "worktree_path": str(integration_worktree)
            }

        # --------------------------------------------------
        # 8. Merge source branch
        # --------------------------------------------------

        try:

            integration_repo.git.merge(
                "--no-ff",
                "--no-edit",
                source_branch
            )

        except GitCommandError as merge_error:

            conflict_files = [
                item.a_path
                for item in integration_repo.index.unmerged_blobs()
            ]

            return {
                "status": "CONFLICT",
                "repository": repository_name,
                "source_branch": source_branch,
                "target_branch": target_branch,
                "integration_branch": integration_branch,
                "worktree_path": str(integration_worktree),
                "conflict_files": conflict_files,
                "error": str(merge_error),
                "message": (
                    "Merge conflicts detected. "
                    "The isolated integration worktree "
                    "has been preserved for inspection."
                )
            }

        # --------------------------------------------------
        # 9. Verify merge commit
        # --------------------------------------------------

        merge_commit = integration_repo.head.commit

        if len(merge_commit.parents) < 2:
            return {
                "status": "FAILED",
                "error": (
                    "Merge completed without an expected "
                    "two-parent merge commit."
                ),
                "integration_branch": integration_branch,
                "worktree_path": str(integration_worktree)
            }

        # --------------------------------------------------
        # 10. Return merge result
        # --------------------------------------------------

        return {
            "status": "MERGED",
            "repository": repository_name,
            "source_branch": source_branch,
            "target_branch": target_branch,
            "integration_branch": integration_branch,
            "source_commit": source_commit.hexsha,
            "target_commit": target_commit.hexsha,
            "merge_commit": merge_commit.hexsha,
            "worktree_path": str(integration_worktree),
            "message": (
                "Source branch successfully merged into "
                "the isolated integration branch."
            )
        }

    except ValueError as e:

        return {
            "status": "FAILED",
            "error": str(e)
        }

    except (InvalidGitRepositoryError, GitCommandError) as e:

        return {
            "status": "FAILED",
            "error": str(e)
        }

    except Exception as e:

        return {
            "status": "FAILED",
            "error": str(e)
        }
