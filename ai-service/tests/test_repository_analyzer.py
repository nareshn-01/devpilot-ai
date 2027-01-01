
import pytest
from pathlib import Path

from app.agents.repository_analyzer import analyze_repository


@pytest.mark.parametrize(
    "repo_url",
    [
        "https://evil.com/user/repo",
        "http://github.com/user/repo",
        "https://github.com/../repo",
        "https://github.com/user/..",
        "https://github.com/%2e%2e/repo",
        "https://github.com/user/repo/extra",
        "https://github.com/user/repo?token=123",
    ],
)
def test_rejects_invalid_repository_urls(repo_url):
    result = analyze_repository(repo_url)

    assert result["status"] == "FAILED"


def test_rejects_invalid_repository_name():
    result = analyze_repository("https://github.com/user/%2Fetc")

    assert result["status"] == "FAILED"


def test_accepts_valid_github_url_format(monkeypatch):
    def fake_clone_from(url, path):
        raise RuntimeError("Mock clone")

    monkeypatch.setattr(
        "app.agents.repository_analyzer.Repo.clone_from",
        fake_clone_from
    )

    result = analyze_repository("https://github.com/example/project.git")

    assert result["repository_name"] == "project"
    assert result["status"] == "FAILED"
    assert result["error"] == (
        "Repository analysis failed. Please check the repository URL and try again."
    )
    assert "Mock clone" not in result["error"]



def test_clone_path_is_generated_independently_of_repository_name(
        monkeypatch,
        tmp_path
):
    captured = {}

    class FakeRepo:
        active_branch = type("Branch", (), {"name": "main"})()

    def fake_clone_from(url, path):
        captured["url"] = url
        captured["path"] = Path(path)
        return FakeRepo()

    import app.agents.repository_analyzer as analyzer

    # Redirect only the storage base directory.
    monkeypatch.setattr(
        analyzer,
        "__file__",
        str(tmp_path / "app" / "agents" / "repository_analyzer.py")
    )

    monkeypatch.setattr(
        analyzer.Repo,
        "clone_from",
        fake_clone_from
    )

    result = analyze_repository(
        "https://github.com/example/project.git"
    )

    assert result["status"] == "ANALYZED"
    assert captured["url"] == "https://github.com/example/project.git"
    assert captured["path"].parent == tmp_path / "cloned_repositories"
    assert captured["path"].name.startswith("repository_")
    assert "example" not in captured["path"].name
    assert "project" not in captured["path"].name
