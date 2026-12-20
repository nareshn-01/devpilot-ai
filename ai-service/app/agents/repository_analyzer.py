
import os
from git import Repo, InvalidGitRepositoryError


def analyze_repository(repo_url: str):

    repo_name = repo_url.rstrip("/").split("/")[-1].replace(".git", "")

    base_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "cloned_repositories")
    )

    os.makedirs(base_dir, exist_ok=True)

    repo_path = os.path.join(base_dir, repo_name)

    try:
        if os.path.exists(os.path.join(repo_path, ".git")):
            repo = Repo(repo_path)
            repo.remotes.origin.pull()
        else:
            repo = Repo.clone_from(repo_url, repo_path)

        files = []

        for root, dirs, filenames in os.walk(repo_path):
            dirs[:] = [
                d for d in dirs
                if d not in [".git", "venv", "node_modules", "__pycache__", "target", "build"]
            ]

            for filename in filenames:
                relative_path = os.path.relpath(
                    os.path.join(root, filename), repo_path
                )

                files.append(relative_path.replace("\\", "/"))

                if len(files) >= 200:
                    break

            if len(files) >= 200:
                break


        technologies = []

        if any(file.endswith("pom.xml") for file in files):
            technologies.append("Java / Spring Boot / Maven")

        if any(file.endswith("build.gradle") or file.endswith("build.gradle.kts") for file in files):
            technologies.append("Gradle")

        if any(file.endswith("package.json") for file in files):
            technologies.append("Node.js / JavaScript")

        if any(file.endswith("requirements.txt") or file.endswith("pyproject.toml") for file in files):
            technologies.append("Python")

        if any(file.endswith("Dockerfile") for file in files):
            technologies.append("Docker")

        if any(file.endswith(("docker-compose.yml", "compose.yml")) for file in files):
            technologies.append("Docker Compose")

        if any("application.yml" in file or "application.yaml" in file or "application.properties" in file for file in files):
            technologies.append("Spring Boot Configuration")

        if any("/db/migration/" in file.replace("\\", "/") for file in files):
            technologies.append("Flyway Database Migrations")

        return {
            "repository_name": repo_name,
            "repository_path": repo_path,
            "default_branch": repo.active_branch.name,
            "total_files_scanned": len(files),
            "technologies": technologies,
            "files": files,
            "status": "ANALYZED"
        }

    except Exception as error:
        return {
            "repository_name": repo_name,
            "status": "FAILED",
            "error": str(error)
        }
