def execute_autonomous_task(
    repository_name: str,
    file_path: str,
    title: str,
    description: str,
    task_analyzer,
    file_resolver,
    code_analyzer,
    code_modifier
):
    """Coordinate task analysis, code analysis and proposal creation."""

    task_analysis = task_analyzer(title, description)

    if not isinstance(task_analysis, dict) or task_analysis.get("status") != "ANALYZED":
        return {
            "status": "FAILED",
            "stage": "TASK_ANALYSIS",
            "error": "Task analysis failed.",
            "task_analysis": task_analysis
        }

    target_file = file_resolver(repository_name, file_path)

    if target_file is None:
        return {
            "status": "FAILED",
            "stage": "FILE_RESOLUTION",
            "error": "Requested file was not found in the repository.",
            "task_analysis": task_analysis
        }

    code_analysis = code_analyzer(str(target_file))

    if not isinstance(code_analysis, dict) or code_analysis.get("status") != "ANALYZED":
        return {
            "status": "FAILED",
            "stage": "CODE_ANALYSIS",
            "error": "Code analysis failed.",
            "task_analysis": task_analysis,
            "code_analysis": code_analysis
        }

    proposal = code_modifier(
        repository_name,
        file_path,
        description
    )

    if not isinstance(proposal, dict):
        return {
            "status": "FAILED",
            "stage": "CODE_MODIFICATION",
            "error": "Code modification did not return a valid proposal.",
            "task_analysis": task_analysis,
            "code_analysis": code_analysis,
            "proposal": proposal
        }

    return {
        "status": proposal.get("status", "FAILED"),
        "stage": "CODE_MODIFICATION",
        "task_analysis": task_analysis,
        "code_analysis": code_analysis,
        "proposal": proposal
    }
