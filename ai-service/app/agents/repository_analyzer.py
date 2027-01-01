
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from git import Repo
logger = logging.getLogger(__name__)

def analyze_repository(repo_url: str):

    repo_name = "unknown"

    try:
        # Validate the repository URL
        parsed_url = urlparse(repo_url)

        if (
                parsed_url.scheme != "https"
                or parsed_url.netloc.lower() != "github.com"
                or parsed_url.query
                or parsed_url.fragment
        ):
            raise ValueError("Only valid HTTPS GitHub repository URLs are allowed")

        parts = unquote(parsed_url.path).strip("/").split("/")

        if len(parts) != 2:
            raise ValueError("Invalid GitHub repository URL")

        owner, repository = parts
        repo_name = repository.removesuffix(".git")

        # Validate owner and repository names
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner):
            raise ValueError("Invalid repository owner")

        if (
                not re.fullmatch(r"[A-Za-z0-9_.-]+", repo_name)
                or repo_name in {".", ".."}
        ):
            raise ValueError("Invalid repository name")

        # Create the repository storage directory
        base_dir = (
                Path(__file__).resolve().parent.parent.parent
                / "cloned_repositories"
        ).resolve()

        base_dir.mkdir(parents=True, exist_ok=True)

        # Generate a filesystem path independently of user input
        repo_path = Path(
            tempfile.mkdtemp(
                prefix="repository_",
                dir=str(base_dir)
            )
        )

        try:
            repo = Repo.clone_from(repo_url, str(repo_path))

        except Exception as error:
            raise RuntimeError(
                f"Repository cloning failed: {error}"
            ) from error

        files = []

        for root, dirs, filenames in os.walk(repo_path):
            dirs[:] = [
                d for d in dirs
                if d not in [
                    ".git",
                    "venv",
                    "node_modules",
                    "__pycache__",
                    "target",
                    "build"
                ]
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

        if any(
                file.endswith("build.gradle") or file.endswith("build.gradle.kts")
                for file in files
        ):
            technologies.append("Gradle")

        if any(file.endswith("package.json") for file in files):
            technologies.append("Node.js / JavaScript")

        if any(
                file.endswith("requirements.txt") or file.endswith("pyproject.toml")
                for file in files
        ):
            technologies.append("Python")

        if any(file.endswith("Dockerfile") for file in files):
            technologies.append("Docker")

        if any(
                file.endswith(("docker-compose.yml", "compose.yml"))
                for file in files
        ):
            technologies.append("Docker Compose")

        if any(
                "application.yml" in file
                or "application.yaml" in file
                or "application.properties" in file
                for file in files
        ):
            technologies.append("Spring Boot Configuration")

        if any("/db/migration/" in f"/{file}" for file in files):
            technologies.append("Flyway Database Migrations")

        return {
            "repository_name": repo_name,
            "repository_path": str(repo_path),
            "default_branch": repo.active_branch.name,
            "total_files_scanned": len(files),
            "technologies": technologies,
            "files": files,
            "status": "ANALYZED"
        }

    except Exception:
        logger.exception("Repository analysis failed")

        return {
            "repository_name": repo_name,
            "status": "FAILED",
            "error": "Repository analysis failed. Please check the repository URL and try again."
        }
