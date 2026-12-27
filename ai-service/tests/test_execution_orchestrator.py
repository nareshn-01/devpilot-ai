from app.services.execution_orchestrator import execute_autonomous_task


def successful_task_analysis(title, description):
    return {
        "task_title": title,
        "category": "BACKEND",
        "implementation_steps": ["Inspect code", "Implement change"],
        "likely_files": ["calculator.py"],
        "status": "ANALYZED"
    }


def successful_code_analysis(file_path):
    return {
        "file_name": "calculator.py",
        "purpose": "Calculator operations",
        "code_quality": "GOOD",
        "potential_issues": [],
        "suggestions": [],
        "status": "ANALYZED"
    }


def successful_proposal(repository_name, file_path, task):
    return {
        "status": "PENDING_APPROVAL",
        "change_id": "test-change-id"
    }


def execute_with(
    task_analyzer=successful_task_analysis,
    file_resolver=lambda repository, file: "/repo/calculator.py",
    code_analyzer=successful_code_analysis,
    code_modifier=successful_proposal
):
    return execute_autonomous_task(
        repository_name="test-repo",
        file_path="calculator.py",
        title="Improve calculator",
        description="Improve the add function",
        task_analyzer=task_analyzer,
        file_resolver=file_resolver,
        code_analyzer=code_analyzer,
        code_modifier=code_modifier
    )


def test_successful_execution_creates_proposal():
    result = execute_with()

    assert result["status"] == "PENDING_APPROVAL"
    assert result["stage"] == "CODE_MODIFICATION"
    assert result["task_analysis"]["status"] == "ANALYZED"
    assert result["code_analysis"]["status"] == "ANALYZED"
    assert result["proposal"]["change_id"] == "test-change-id"


def test_task_analysis_failure_stops_execution():
    modifier_called = False

    def failed_task(title, description):
        return {"status": "FAILED", "error": "Ollama unavailable"}

    def modifier(*args):
        nonlocal modifier_called
        modifier_called = True
        return {"status": "PENDING_APPROVAL"}

    result = execute_with(
        task_analyzer=failed_task,
        code_modifier=modifier
    )

    assert result["status"] == "FAILED"
    assert result["stage"] == "TASK_ANALYSIS"
    assert modifier_called is False


def test_missing_repository_file_stops_execution():
    analyzer_called = False

    def analyzer(file_path):
        nonlocal analyzer_called
        analyzer_called = True
        return {"status": "ANALYZED"}

    result = execute_with(
        file_resolver=lambda repository, file: None,
        code_analyzer=analyzer
    )

    assert result["status"] == "FAILED"
    assert result["stage"] == "FILE_RESOLUTION"
    assert analyzer_called is False


def test_code_analysis_failure_stops_proposal_creation():
    modifier_called = False

    def failed_analysis(file_path):
        return {"status": "FAILED", "error": "Unsupported file type"}

    def modifier(*args):
        nonlocal modifier_called
        modifier_called = True
        return {"status": "PENDING_APPROVAL"}

    result = execute_with(
        code_analyzer=failed_analysis,
        code_modifier=modifier
    )

    assert result["status"] == "FAILED"
    assert result["stage"] == "CODE_ANALYSIS"
    assert modifier_called is False


def test_proposal_failure_is_returned():
    result = execute_with(
        code_modifier=lambda *args: {
            "status": "FAILED",
            "error": "Worktree creation failed"
        }
    )

    assert result["status"] == "FAILED"
    assert result["stage"] == "CODE_MODIFICATION"
    assert result["proposal"]["error"] == "Worktree creation failed"

def test_api_endpoint_connects_existing_agents(monkeypatch):
    from app import main

    calls = {}

    monkeypatch.setattr(
        main,
        "analyze_task",
        lambda title, description: {
            "status": "ANALYZED",
            "task_title": title
        }
    )

    monkeypatch.setattr(
        main,
        "get_repository_file",
        lambda repository, file: "/repo/calculator.py"
    )

    monkeypatch.setattr(
        main,
        "analyze_code_file",
        lambda file_path: {
            "status": "ANALYZED",
            "file_name": "calculator.py"
        }
    )

    def fake_modify(request):
        calls["request"] = request
        return {
            "status": "PENDING_APPROVAL",
            "change_id": "api-test-change"
        }

    monkeypatch.setattr(main, "modify_repository_code", fake_modify)

    request = main.AutonomousTaskRequest(
        repository_name="test-repo",
        file_path="calculator.py",
        title="Improve calculator",
        description="Improve the add function"
    )

    result = main.execute_autonomous_task_endpoint(request)

    assert result["status"] == "PENDING_APPROVAL"
    assert result["proposal"]["change_id"] == "api-test-change"
    assert calls["request"].repository_name == "test-repo"
    assert calls["request"].file_path == "calculator.py"
    assert calls["request"].task == "Improve the add function"


def test_api_endpoint_does_not_modify_when_code_analysis_fails(monkeypatch):
    from app import main

    modification_called = False

    monkeypatch.setattr(
        main,
        "analyze_task",
        lambda title, description: {"status": "ANALYZED"}
    )

    monkeypatch.setattr(
        main,
        "get_repository_file",
        lambda repository, file: "/repo/calculator.py"
    )

    monkeypatch.setattr(
        main,
        "analyze_code_file",
        lambda file_path: {
            "status": "FAILED",
            "error": "Analysis service unavailable"
        }
    )

    def fake_modify(request):
        nonlocal modification_called
        modification_called = True
        return {"status": "PENDING_APPROVAL"}

    monkeypatch.setattr(main, "modify_repository_code", fake_modify)

    request = main.AutonomousTaskRequest(
        repository_name="test-repo",
        file_path="calculator.py",
        title="Improve calculator",
        description="Improve the add function"
    )

    result = main.execute_autonomous_task_endpoint(request)

    assert result["status"] == "FAILED"
    assert result["stage"] == "CODE_ANALYSIS"
    assert modification_called is False


def test_invalid_proposal_response_is_handled_safely():
    result = execute_with(
        code_modifier=lambda *args: None
    )

    assert result["status"] == "FAILED"
    assert result["stage"] == "CODE_MODIFICATION"
    assert result["error"] == "Code modification did not return a valid proposal."
    assert result["proposal"] is None
