
import os
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPOSITORIES_DIR = (BASE_DIR.parent / "cloned_repositories").resolve()
WORKTREES_DIR = Path(r"C:\dpw").resolve()

H2_DEPENDENCY = """
        <!-- Temporary H2 dependency for isolated DevPilot validation -->
        <dependency>
            <groupId>com.h2database</groupId>
            <artifactId>h2</artifactId>
            <scope>test</scope>
        </dependency>
"""

TEST_CONFIG = """spring:
  datasource:
    url: jdbc:h2:mem:stocktest;MODE=PostgreSQL;DB_CLOSE_DELAY=-1
    username: sa
    password:
    driver-class-name: org.h2.Driver

  jpa:
    hibernate:
      ddl-auto: create-drop
    show-sql: false

  flyway:
    enabled: false

  data:
    redis:
      repositories:
        enabled: false
"""


def extract_maven_test_summary(output: str):
    """Extract the last Maven Surefire aggregate test summary from output."""
    matches = re.findall(
        r"Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+),\s*Skipped:\s*(\d+)",
        output
    )

    if not matches:
        return {
            "total_tests": None,
            "failures": None,
            "errors": None,
            "skipped": None
        }

    total, failures, errors, skipped = map(int, matches[-1])
    return {
        "total_tests": total,
        "failures": failures,
        "errors": errors,
        "skipped": skipped
    }



def validate_python_change(worktree: Path, target_file: Path):
    """Validate Python syntax and run discovered unittest tests."""
    try:
        source = target_file.read_text(encoding="utf-8")
        compile(source, str(target_file), "exec")
    except (SyntaxError, UnicodeError) as exc:
        return {
            "status": "FAILED",
            "message": f"Python syntax validation failed: {exc}",
            "worktree_path": str(worktree),
            "validation_report": {
                "syntax_status": "FAILED",
                "tests_status": "NOT_RUN"
            }
        }

    excluded = {".git", ".venv", "venv", "__pycache__"}
    test_files = [
        item for item in worktree.rglob("test*.py")
        if not any(part in excluded for part in item.parts)
    ]

    if not test_files:
        return {
            "status": "PASSED",
            "message": "Python syntax validation passed. No unittest files found; tests were not run.",
            "exit_code": 0,
            "worktree_path": str(worktree),
            "validation_report": {
                "syntax_status": "PASSED",
                "tests_status": "NOT_RUN",
                "tests_discovered": 0
            }
        }

    try:
        result = subprocess.run(
            [
                sys.executable, "-m", "unittest", "discover",
                "-s", str(worktree), "-p", "test*.py"
            ],
            cwd=str(worktree),
            capture_output=True,
            text=True,
            timeout=300
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "FAILED",
            "message": "Python unittest validation timed out after 300 seconds.",
            "worktree_path": str(worktree),
            "validation_report": {
                "syntax_status": "PASSED",
                "tests_status": "FAILED"
            }
        }

    output = (result.stdout or "") + "\n" + (result.stderr or "")
    passed = result.returncode == 0

    return {
        "status": "PASSED" if passed else "FAILED",
        "message": "Python validation completed." if passed else "Python unittest validation failed.",
        "exit_code": result.returncode,
        "worktree_path": str(worktree),
        "validation_report": {
            "syntax_status": "PASSED",
            "tests_status": "PASSED" if passed else "FAILED",
            "tests_discovered": len(test_files)
        },
        "output": output[-12000:]
    }


def validate_proposed_change(
        repository_name: str,
        file_path: str,
        original_code: str,
        modified_code: str,
        worktree_path: str
):
    temporary_pom = None
    temporary_config = None
    config_created = False

    try:
        # Validate repository path
        repository = (REPOSITORIES_DIR / repository_name).resolve()

        if not repository.is_relative_to(REPOSITORIES_DIR):
            raise ValueError("Invalid repository path.")

        if not repository.exists():
            raise ValueError("Repository does not exist.")

        # Validate worktree path
        worktree = Path(worktree_path).resolve()

        if not worktree.is_relative_to(WORKTREES_DIR):
            raise ValueError("Invalid worktree path.")

        if not worktree.exists():
            raise ValueError("Worktree does not exist.")

        # Validate target file
        target_file = (worktree / file_path).resolve()

        if not target_file.is_relative_to(worktree):
            raise ValueError("Invalid target file path.")

        if not target_file.is_file():
            raise ValueError("Target file does not exist.")

        current_code = target_file.read_text(encoding="utf-8")

        if current_code == original_code:
            target_file.write_text(modified_code, encoding="utf-8")
        elif current_code != modified_code:
            return {
                "status": "FAILED",
                "message": "File content changed unexpectedly. Validation stopped."
            }

        # Route Python files to Python validation; keep Maven validation unchanged.
        if target_file.suffix.lower() == ".py":
            return validate_python_change(worktree, target_file)

        # Detect the Maven module containing the changed file
        project_dir, wrapper = find_maven_module(worktree, target_file)

        pom_file = project_dir / "pom.xml"
        config_file = project_dir / "application-test.yml"

        if not pom_file.exists():
            raise FileNotFoundError("pom.xml not found.")

        # Temporarily add H2 to pom.xml if missing
        pom_text = pom_file.read_text(encoding="utf-8")

        if "com.h2database" not in pom_text:
            if "</dependencies>" not in pom_text:
                raise ValueError("Could not locate dependencies section in pom.xml.")

            temporary_pom = pom_text
            updated_pom = pom_text.replace(
                "</dependencies>",
                H2_DEPENDENCY + "\n    </dependencies>",
                1
            )
            pom_file.write_text(updated_pom, encoding="utf-8")

        # Create temporary isolated test configuration
        if not config_file.exists():
            config_file.write_text(TEST_CONFIG, encoding="utf-8")
            temporary_config = config_file
            config_created = True

        # Activate the test profile for Maven and its test process
        env = os.environ.copy()
        env["SPRING_PROFILES_ACTIVE"] = "test"

        # Discover tests affected by the changed class and its direct dependents.
        impacted_test_info = find_impacted_tests(project_dir, target_file)
        matching_tests = impacted_test_info["tests"]
        selection_reasons = impacted_test_info["reasons"]

        targeted_test_status = "NOT_RUN"
        targeted_test_summary = {
            "total_tests": None,
            "failures": None,
            "errors": None,
            "skipped": None
        }

        # Run impacted tests first. If they fail, stop before the full suite.
        if matching_tests:
            targeted_result = subprocess.run(
                [
                    "cmd",
                    "/c",
                    str(wrapper),
                    "test",
                    f"-Dtest={','.join(matching_tests)}"
                ],
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                timeout=300,
                env=env
            )

            targeted_output = (
                (targeted_result.stdout or "")
                + "\n"
                + (targeted_result.stderr or "")
            )
            targeted_test_summary = extract_maven_test_summary(targeted_output)

            if targeted_result.returncode != 0:
                targeted_test_status = "FAILED"
                return {
                    "status": "FAILED",
                    "message": f"Targeted tests failed: {', '.join(matching_tests)}",
                    "exit_code": targeted_result.returncode,
                    "worktree_path": str(worktree),
                    "validation_report": {
                        "selected_tests": matching_tests,
                        "test_selection_reasons": selection_reasons,
                        "targeted_test_status": targeted_test_status,
                        "targeted_test_summary": targeted_test_summary,
                        "full_suite_status": "NOT_RUN",
                        "total_tests": targeted_test_summary["total_tests"],
                        "failures": targeted_test_summary["failures"],
                        "errors": targeted_test_summary["errors"],
                        "skipped": targeted_test_summary["skipped"]
                    },
                    "output": targeted_output[-12000:]
                }

            targeted_test_status = "PASSED"

        # Run the complete test suite as the final safety gate.
        result = subprocess.run(
            ["cmd", "/c", str(wrapper), "test"],
            cwd=str(project_dir),
            capture_output=True,
            text=True,
            timeout=300,
            env=env
        )

        output = (result.stdout or "") + "\n" + (result.stderr or "")
        full_suite_summary = extract_maven_test_summary(output)
        full_suite_status = "PASSED" if result.returncode == 0 else "FAILED"

        validation_report = {
            "selected_tests": matching_tests,
            "test_selection_reasons": selection_reasons,
            "targeted_test_status": targeted_test_status,
            "targeted_test_summary": targeted_test_summary,
            "full_suite_status": full_suite_status,
            "total_tests": full_suite_summary["total_tests"],
            "failures": full_suite_summary["failures"],
            "errors": full_suite_summary["errors"],
            "skipped": full_suite_summary["skipped"]
        }

        if result.returncode == 0:
            return {
                "status": "PASSED",
                "message": "Compilation and tests passed successfully.",
                "exit_code": 0,
                "worktree_path": str(worktree),
                "validation_report": validation_report,
                "output": output[-12000:]
            }

        return {
            "status": "FAILED",
            "message": "Compilation or tests failed.",
            "exit_code": result.returncode,
            "worktree_path": str(worktree),
            "validation_report": validation_report,
            "output": output[-12000:]
        }

    except subprocess.TimeoutExpired as exc:
        output = str(exc.stdout or "") + "\n" + str(exc.stderr or "")
        return {
            "status": "FAILED",
            "message": "Maven validation timed out after 300 seconds.",
            "output": output[-12000:]
        }

    except Exception as exc:
        return {
            "status": "FAILED",
            "message": str(exc)
        }

    finally:
        # Always restore the original POM
        if temporary_pom is not None:
            try:
                pom_file.write_text(temporary_pom, encoding="utf-8")
            except Exception:
                pass

        # Remove only the temporary configuration created here
        if config_created and temporary_config is not None:
            try:
                temporary_config.unlink(missing_ok=True)
            except Exception:
                pass

def find_maven_module(worktree: Path, changed_file: Path):
    """
    Find the nearest Maven module containing the changed file.
    """
    worktree = worktree.resolve()
    changed_file = changed_file.resolve()

    if not changed_file.is_relative_to(worktree):
        raise ValueError("Changed file is outside the worktree.")

    current_dir = changed_file.parent

    while current_dir == worktree or worktree in current_dir.parents:
        pom_file = current_dir / "pom.xml"
        wrapper_file = current_dir / "mvnw.cmd"

        if pom_file.is_file() and wrapper_file.is_file():
            return current_dir, wrapper_file

        if current_dir == worktree:
            break

        current_dir = current_dir.parent

    raise FileNotFoundError(
        f"No Maven module with pom.xml and mvnw.cmd found for {changed_file}"
    )



def find_matching_test(project_dir: Path, source_file: Path):
    """
    Find the conventional test class corresponding to a Java source file.
    Returns the test class name when found, otherwise None.
    """
    project_dir = project_dir.resolve()
    source_file = source_file.resolve()

    if not source_file.is_relative_to(project_dir):
        raise ValueError("Source file is outside the Maven module.")

    relative_path = source_file.relative_to(project_dir)

    if relative_path.suffix != ".java":
        return None

    parts = list(relative_path.parts)

    try:
        main_index = parts.index("main")
    except ValueError:
        return None

    if main_index == 0 or parts[main_index - 1] != "src":
        return None

    parts[main_index] = "test"
    test_filename = source_file.stem + "Test.java"
    parts[-1] = test_filename

    test_file = project_dir.joinpath(*parts)

    if test_file.is_file():
        return test_file.stem

    return None

def find_dependent_java_classes(project_dir: Path, source_file: Path):
    """
    Find Java source files that directly reference the changed class.
    """
    project_dir = project_dir.resolve()
    source_file = source_file.resolve()

    if not source_file.is_relative_to(project_dir):
        raise ValueError("Source file is outside the Maven module.")

    if source_file.suffix != ".java":
        return []

    class_name = source_file.stem
    package_name = None

    source_text = source_file.read_text(encoding="utf-8")

    for line in source_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("package ") and stripped.endswith(";"):
            package_name = stripped[8:-1].strip()
            break

    source_dirs = [
        project_dir / "src" / "main" / "java",
        project_dir / "src" / "test" / "java"
    ]

    dependent_files = []

    for source_dir in source_dirs:
        if not source_dir.is_dir():
            continue

        for java_file in source_dir.rglob("*.java"):
            if java_file.resolve() == source_file:
                continue

            try:
                content = java_file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue

            references_class = (
                f"{class_name}.class" in content
                or f"new {class_name}(" in content
                or f"{class_name}." in content
                or f"{class_name} " in content
                or f"import {package_name}.{class_name};" in content
                if package_name
                else (
                    f"{class_name}.class" in content
                    or f"new {class_name}(" in content
                    or f"{class_name}." in content
                    or f"{class_name} " in content
                )
            )

            if references_class:
                dependent_files.append(java_file)

    return dependent_files

def find_impacted_tests(project_dir: Path, source_file: Path):
    """
    Discover tests for the changed Java class and its direct dependents.
    """
    project_dir = project_dir.resolve()
    source_file = source_file.resolve()

    selected_tests = set()
    selection_reasons = {}

    # Include the test corresponding to the changed source file.
    direct_test = find_matching_test(project_dir, source_file)

    if direct_test:
        selected_tests.add(direct_test)
        selection_reasons[direct_test] = "Direct test for changed class"

    # Discover classes that directly depend on the changed class.
    dependent_files = find_dependent_java_classes(
        project_dir,
        source_file
    )

    for dependent_file in dependent_files:
        if "src" not in dependent_file.parts:
            continue

        if "test" in dependent_file.parts:
            continue

        dependent_test = find_matching_test(
            project_dir,
            dependent_file
        )

        if dependent_test:
            selected_tests.add(dependent_test)
            selection_reasons[dependent_test] = (
                f"Test for dependent class: {dependent_file.stem}"
            )

    return {
        "tests": sorted(selected_tests),
        "reasons": selection_reasons
    }