
import pytest
from pathlib import Path
from git import Repo

from app.agents import git_agent


def create_test_repository(path):
    """Create a temporary Git repository with one initial commit."""
    repo = Repo.init(path)

    repo.git.config("user.name", "DevPilot Test")
    repo.git.config("user.email", "test@devpilot.local")

    readme = path / "README.md"
    readme.write_text("DevPilot test repository\n", encoding="utf-8")

    repo.index.add(["README.md"])
    repo.index.commit("Initial commit")

    return repo


@pytest.fixture
def git_environment(tmp_path, monkeypatch):
    """Set up isolated repository and worktree directories."""
    repositories_dir = tmp_path / "repositories"
    worktrees_dir = tmp_path / "worktrees"

    repositories_dir.mkdir()
    worktrees_dir.mkdir()

    repository_path = repositories_dir / "test-repo"
    repo = create_test_repository(repository_path)

    monkeypatch.setattr(
        git_agent,
        "REPOSITORIES_DIR",
        repositories_dir
    )

    monkeypatch.setattr(
        git_agent,
        "WORKTREES_DIR",
        worktrees_dir
    )

    return {
        "repo": repo,
        "repository_path": repository_path,
        "repositories_dir": repositories_dir,
        "worktrees_dir": worktrees_dir
    }


# --------------------------------------------------
# Repository status tests
# --------------------------------------------------

def test_repository_status_reports_clean_working_tree(
        git_environment
):
    result = git_agent.get_repository_status("test-repo")

    assert result["status"] == "SUCCESS"
    assert result["branch"] in ("master", "main")
    assert result["is_clean"] is True
    assert result["modified_files"] == []
    assert result["staged_files"] == []
    assert result["untracked_files"] == []


def test_repository_status_reports_untracked_files(
        git_environment
):
    repository_path = git_environment["repository_path"]

    new_file = repository_path / "notes.txt"
    new_file.write_text("Untracked test file\n", encoding="utf-8")

    result = git_agent.get_repository_status("test-repo")

    assert result["status"] == "SUCCESS"
    assert result["is_clean"] is False
    assert "notes.txt" in result["untracked_files"]


def test_repository_status_reports_modified_files(
        git_environment
):
    repository_path = git_environment["repository_path"]

    readme = repository_path / "README.md"
    readme.write_text("Modified content\n", encoding="utf-8")

    result = git_agent.get_repository_status("test-repo")

    assert result["status"] == "SUCCESS"
    assert result["is_clean"] is False
    assert "README.md" in result["modified_files"]


# --------------------------------------------------
# Git branch creation tests
# --------------------------------------------------

def test_create_git_branch_successfully(
        git_environment
):
    result = git_agent.create_git_branch(
        "test-repo",
        "feature/test-branch"
    )

    assert result["status"] == "SUCCESS"
    assert result["branch"] == "feature/test-branch"
    assert result["checked_out"] is False

    assert "feature/test-branch" in [
        branch.name
        for branch in git_environment["repo"].branches
    ]


def test_create_git_branch_rejects_duplicate_branch(
        git_environment
):
    git_environment["repo"].create_head("feature/existing")

    result = git_agent.create_git_branch(
        "test-repo",
        "feature/existing"
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Branch already exists"


def test_create_git_branch_rejects_invalid_branch_name(
        git_environment
):
    result = git_agent.create_git_branch(
        "test-repo",
        "invalid..branch"
    )

    assert result["status"] == "FAILED"


# --------------------------------------------------
# Branch with isolated worktree tests
# --------------------------------------------------

def test_create_branch_with_worktree_successfully(
        git_environment
):
    result = git_agent.create_branch_with_worktree(
        "test-repo",
        "feature/worktree-test"
    )

    assert result["status"] == "SUCCESS"
    assert result["branch"] == "feature/worktree-test"
    assert result["checked_out"] is True

    worktree_path = result["worktree_path"]

    assert Path(worktree_path).parent == git_environment["worktrees_dir"]
    assert Path(worktree_path).is_dir()
    assert len(Path(worktree_path).name) == 32
    assert Repo(worktree_path).active_branch.name == (
        "feature/worktree-test"
    )


def test_create_branch_with_worktree_rejects_duplicate_branch(
        git_environment
):
    git_environment["repo"].create_head("feature/existing")

    result = git_agent.create_branch_with_worktree(
        "test-repo",
        "feature/existing"
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Branch already exists"


def test_create_branch_with_worktree_rejects_existing_directory(
        git_environment, monkeypatch
):
    worktree_name = "a" * 32

    existing_path = (
            git_environment["worktrees_dir"] / worktree_name
    )
    existing_path.mkdir()

    monkeypatch.setattr(
        git_agent.uuid,
        "uuid4",
        lambda: type("FakeUUID", (), {"hex": worktree_name})()
    )

    result = git_agent.create_branch_with_worktree(
        "test-repo",
        "feature/existing"
    )

    assert result["status"] == "FAILED"
    assert result["error"] == "Worktree directory already exists"

    assert "feature/existing" not in [
        branch.name
        for branch in git_environment["repo"].branches
    ]


# --------------------------------------------------
# Git merge tests
# --------------------------------------------------

def test_merge_git_branch_successfully(
        git_environment
):
    repo = git_environment["repo"]

    target_branch = repo.active_branch.name
    initial_commit = repo.head.commit.hexsha

    # Create a feature branch and commit a new file.
    source_branch = "feature/merge-test"
    feature = repo.create_head(source_branch)
    feature.checkout()

    new_file = git_environment["repository_path"] / "feature.txt"
    new_file.write_text(
        "Feature implementation\n",
        encoding="utf-8"
    )

    repo.index.add(["feature.txt"])
    repo.index.commit("Add feature implementation")

    source_commit = repo.head.commit.hexsha

    # Return to the original target branch.
    repo.git.checkout(target_branch)

    result = git_agent.merge_git_branch(
        "test-repo",
        source_branch,
        target_branch,
        "success-change"
    )

    assert result["status"] == "MERGED"
    assert result["source_commit"] == source_commit
    assert result["target_commit"] == initial_commit

    # Verify the merge commit has two parents.
    merge_repo = Repo(result["worktree_path"])

    assert len(merge_repo.head.commit.parents) == 2

    # Original target branch must remain unchanged.
    assert repo.heads[target_branch].commit.hexsha == initial_commit


def test_merge_git_branch_detects_conflict(
        git_environment
):
    repo = git_environment["repo"]

    target_branch = repo.active_branch.name

    # Create source branch.
    source_branch = "feature/conflict-test"
    repo.create_head(source_branch)
    repo.git.checkout(source_branch)

    readme = git_environment["repository_path"] / "README.md"

    readme.write_text(
        "Source branch content\n",
        encoding="utf-8"
    )

    repo.index.add(["README.md"])
    repo.index.commit("Update README from source")

    # Update target branch with conflicting content.
    repo.git.checkout(target_branch)

    readme.write_text(
        "Target branch content\n",
        encoding="utf-8"
    )

    repo.index.add(["README.md"])
    repo.index.commit("Update README from target")

    target_commit = repo.head.commit.hexsha

    result = git_agent.merge_git_branch(
        "test-repo",
        source_branch,
        target_branch,
        "conflict-change"
    )

    assert result["status"] == "CONFLICT"
    assert "README.md" in result["conflict_files"]

    # Original target branch must remain unchanged.
    assert repo.heads[target_branch].commit.hexsha == target_commit


# --------------------------------------------------
# Integration branch promotion tests
# --------------------------------------------------

def create_promotion_fixture(git_environment):
    repo = git_environment["repo"]

    target_branch = repo.active_branch.name
    source_branch = "feature/promotion-test"

    # Create a feature branch and add a commit.
    repo.create_head(source_branch)
    repo.git.checkout(source_branch)

    feature_file = (
            git_environment["repository_path"] / "promotion.txt"
    )
    feature_file.write_text(
        "Validated feature implementation\n",
        encoding="utf-8"
    )

    repo.index.add(["promotion.txt"])
    repo.index.commit("Add validated feature")

    # Return to the original target branch.
    repo.git.checkout(target_branch)

    # Create an isolated integration merge.
    merge_result = git_agent.merge_git_branch(
        "test-repo",
        source_branch,
        target_branch,
        "promotion-test"
    )

    assert merge_result["status"] == "MERGED"

    return {
        "repo": repo,
        "target_branch": target_branch,
        "integration_branch": merge_result["integration_branch"],
        "source_commit": merge_result["source_commit"],
        "target_commit": merge_result["target_commit"],
        "merge_commit": merge_result["merge_commit"],
    }


def promote_fixture(fixture, validated_merge_commit=None):
    merge_commit = fixture["merge_commit"]

    if validated_merge_commit is None:
        validated_merge_commit = merge_commit

    return git_agent.promote_integration_branch(
        repository_name="test-repo",
        target_branch=fixture["target_branch"],
        integration_branch=fixture["integration_branch"],
        expected_target_commit=fixture["target_commit"],
        expected_source_commit=fixture["source_commit"],
        expected_merge_commit=merge_commit,
        validated_merge_commit=validated_merge_commit
    )


def test_promote_integration_branch_successfully(
        git_environment
):
    fixture = create_promotion_fixture(git_environment)
    repo = fixture["repo"]

    result = promote_fixture(fixture)

    assert result["status"] == "PROMOTED"
    assert result["promoted_commit"] == fixture["merge_commit"]

    # Original target branch now points to the merge commit.
    assert repo.head.commit.hexsha == fixture["merge_commit"]


def test_promotion_blocked_when_repository_is_dirty(
        git_environment
):
    fixture = create_promotion_fixture(git_environment)

    dirty_file = (
            git_environment["repository_path"] / "uncommitted.txt"
    )
    dirty_file.write_text(
        "Uncommitted change\n",
        encoding="utf-8"
    )

    result = promote_fixture(fixture)

    assert result["status"] == "FAILED"
    assert "uncommitted" in result["error"].lower()


def test_promotion_blocked_when_target_branch_changes(
        git_environment
):
    fixture = create_promotion_fixture(git_environment)
    repo = fixture["repo"]

    changed_file = (
            git_environment["repository_path"] / "target-update.txt"
    )
    changed_file.write_text(
        "Unexpected target update\n",
        encoding="utf-8"
    )

    repo.index.add(["target-update.txt"])
    repo.index.commit("Unexpected target update")

    result = promote_fixture(fixture)

    assert result["status"] == "FAILED"
    assert "target branch has changed" in result["error"].lower()


def test_promotion_blocked_when_validated_commit_mismatches(
        git_environment
):
    fixture = create_promotion_fixture(git_environment)

    result = promote_fixture(
        fixture,
        validated_merge_commit="invalid-validated-commit"
    )

    assert result["status"] == "FAILED"
    assert "does not match" in result["error"].lower()


def test_promotion_blocked_when_integration_branch_changes(
        git_environment
):
    fixture = create_promotion_fixture(git_environment)
    repo = fixture["repo"]

    # Move the integration branch to a different existing commit.
    repo.heads[fixture["integration_branch"]].set_commit(
        fixture["source_commit"]
    )

    result = promote_fixture(fixture)

    assert result["status"] == "FAILED"
    assert "does not point to" in result["error"].lower()
