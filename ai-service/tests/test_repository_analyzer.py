
import pytest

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
    assert "Mock clone" in result["error"]