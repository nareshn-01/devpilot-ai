import os
import json
import ast
import re
import difflib
import httpx

from app.agents.requirement_verifier import verify_requirements


OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:1.5b"
REQUEST_TIMEOUT = 180.0


# ==================================================
# 1. OLLAMA COMMUNICATION
# ==================================================

def call_ollama(prompt: str):

    response = httpx.post(
        OLLAMA_URL,
        json={
            "model": MODEL_NAME,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "options": {
                "temperature": 0.1,
                "num_predict": 2000
            }
        },
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    result = response.json()

    if "response" not in result:
        raise ValueError("Ollama returned an invalid response.")

    raw_response = result["response"].strip()

    # Handle accidental Markdown JSON fences
    if raw_response.startswith("```"):

        raw_response = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            raw_response.strip(),
            flags=re.IGNORECASE
        )

    try:
        return json.loads(raw_response)

    except json.JSONDecodeError as error:
        raise ValueError(
            f"Ollama returned invalid JSON: {error}"
        ) from error

def generate_source_code(prompt: str):

    response = httpx.post(
        OLLAMA_URL,
        json={
            "model": MODEL_NAME,
            "prompt": prompt,
            "stream": False,
            "keep_alive": "10m",
            "options": {
                "temperature": 0.1,
                "num_predict": 1200
            }
        },
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    result = response.json()

    if "response" not in result:
        raise ValueError("Ollama returned an invalid code response.")

    modified_code = result["response"].strip()

    # Remove accidental Markdown fences
    if modified_code.startswith("```"):

        lines = modified_code.splitlines()

        if lines and lines[-1].strip() == "```":
            lines = lines[1:-1]
        elif lines:
            lines = lines[1:]

        modified_code = "\n".join(lines).strip()

    if not modified_code:
        raise ValueError("Ollama returned empty source code.")

    return modified_code
# ==================================================
# 2. PYTHON SAFETY CHECKS
# ==================================================

def run_python_safety_checks(original_code: str, modified_code: str):

    checks = {
        "syntax_valid": True,
        "existing_functions_preserved": True,
        "existing_classes_preserved": True,
        "existing_imports_preserved": True,
        "function_signatures_preserved": True
    }

    warnings = []

    try:
        original_tree = ast.parse(original_code)
    except SyntaxError as error:
        return {
            "passed": False,
            "checks": checks,
            "warnings": [
                f"Original Python file has invalid syntax: {error}"
            ]
        }

    try:
        modified_tree = ast.parse(modified_code)
        compile(modified_tree, "<generated_code>", "exec")

    except SyntaxError as error:
        checks["syntax_valid"] = False
        warnings.append(
            f"Generated Python code has invalid syntax: {error}"
        )

        return {
            "passed": False,
            "checks": checks,
            "warnings": warnings
        }

    # Collect function and class declarations
    def get_declarations(tree, node_type):

        return {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, node_type)
        }

    original_functions = get_declarations(
        original_tree,
        (ast.FunctionDef, ast.AsyncFunctionDef)
    )

    modified_functions = get_declarations(
        modified_tree,
        (ast.FunctionDef, ast.AsyncFunctionDef)
    )

    original_classes = get_declarations(
        original_tree,
        ast.ClassDef
    )

    modified_classes = get_declarations(
        modified_tree,
        ast.ClassDef
    )

    # Check existing functions
    removed_functions = (
            set(original_functions) - set(modified_functions)
    )

    if removed_functions:
        checks["existing_functions_preserved"] = False
        warnings.append(
            f"Existing functions removed: {sorted(removed_functions)}"
        )

    # Check existing classes
    removed_classes = (
            set(original_classes) - set(modified_classes)
    )

    if removed_classes:
        checks["existing_classes_preserved"] = False
        warnings.append(
            f"Existing classes removed: {sorted(removed_classes)}"
        )

    # Check existing function signatures
    for name in set(original_functions) & set(modified_functions):

        original_signature = ast.dump(
            original_functions[name].args,
            include_attributes=False
        )

        modified_signature = ast.dump(
            modified_functions[name].args,
            include_attributes=False
        )

        if original_signature != modified_signature:
            checks["function_signatures_preserved"] = False
            warnings.append(
                f"Function signature changed: {name}"
            )

    # Check existing imports
    def get_imports(tree):

        imports = set()

        for node in ast.walk(tree):

            if isinstance(node, ast.Import):

                for alias in node.names:
                    imports.add(
                        ("import", alias.name, alias.asname)
                    )

            elif isinstance(node, ast.ImportFrom):

                for alias in node.names:
                    imports.add((
                        "from",
                        node.module,
                        alias.name,
                        alias.asname,
                        node.level
                    ))

        return imports

    original_imports = get_imports(original_tree)
    modified_imports = get_imports(modified_tree)

    removed_imports = original_imports - modified_imports

    if removed_imports:
        checks["existing_imports_preserved"] = False
        warnings.append(
            f"Existing imports removed: {sorted(map(str, removed_imports))}"
        )

    passed = all(checks.values())

    return {
        "passed": passed,
        "checks": checks,
        "warnings": warnings
    }


# ==================================================
# 3. GENERIC SOURCE STRUCTURE CHECKS
# ==================================================

def remove_comments_and_strings(code: str, extension: str):

    """
    Remove comments and string contents before checking
    structural delimiters.

    This is a structural check, not a full language parser.
    """

    result = []
    i = 0
    length = len(code)

    while i < length:

        char = code[i]
        next_char = code[i + 1] if i + 1 < length else ""

        # Line comments
        if char == "/" and next_char == "/":

            result.extend([" ", " "])
            i += 2

            while i < length and code[i] != "\n":
                result.append(" ")
                i += 1

            continue

        # Block comments
        if char == "/" and next_char == "*":

            result.extend([" ", " "])
            i += 2

            while i < length:

                if code[i:i + 2] == "*/":
                    result.extend([" ", " "])
                    i += 2
                    break

                result.append("\n" if code[i] == "\n" else " ")
                i += 1

            continue

        # JavaScript / TypeScript template strings
        # and ordinary quoted strings
        if char in ("'", '"', "`"):

            quote = char
            result.append(" ")
            i += 1

            while i < length:

                if code[i] == "\\":
                    result.append(" ")
                    i += 1

                    if i < length:
                        result.append(
                            "\n" if code[i] == "\n" else " "
                        )
                        i += 1

                    continue

                if code[i] == quote:
                    result.append(" ")
                    i += 1
                    break

                result.append(
                    "\n" if code[i] == "\n" else " "
                )
                i += 1

            continue

        result.append(char)
        i += 1

    return "".join(result)


def check_balanced_delimiters(code: str, extension: str):

    cleaned_code = remove_comments_and_strings(
        code,
        extension
    )

    opening = {
        "(": ")",
        "{": "}",
        "[": "]"
    }

    closing = {
        ")": "(",
        "}": "{",
        "]": "["
    }

    stack = []

    for char in cleaned_code:

        if char in opening:
            stack.append(char)

        elif char in closing:

            if not stack:
                return False

            if stack[-1] != closing[char]:
                return False

            stack.pop()

    return len(stack) == 0


def run_generic_safety_checks(
        original_code: str,
        modified_code: str,
        extension: str
):

    checks = {
        "structural_syntax_valid": True,
        "existing_imports_preserved": True,
        "existing_classes_preserved": True
    }

    warnings = []

    # Check delimiter structure
    if not check_balanced_delimiters(
            modified_code,
            extension
    ):

        checks["structural_syntax_valid"] = False

        warnings.append(
            "Generated code contains unbalanced delimiters."
        )

    # Check existing imports
    if extension == ".java":

        original_imports = set(
            re.findall(
                r"(?m)^\s*import\s+(?:static\s+)?[\w.*]+\s*;",
                original_code
            )
        )

        modified_imports = set(
            re.findall(
                r"(?m)^\s*import\s+(?:static\s+)?[\w.*]+\s*;",
                modified_code
            )
        )

    else:

        original_imports = set(
            re.findall(
                r"""(?m)^\s*import\s+[^;\n]+;?""",
                original_code
            )
        )

        modified_imports = set(
            re.findall(
                r"""(?m)^\s*import\s+[^;\n]+;?""",
                modified_code
            )
        )

    removed_imports = original_imports - modified_imports

    if removed_imports:

        checks["existing_imports_preserved"] = False

        warnings.append(
            f"Existing imports removed: {sorted(removed_imports)}"
        )

    # Check existing class/interface/enum declarations
    declaration_pattern = (
        r"\b(?:public\s+|protected\s+|private\s+|abstract\s+|final\s+)*"
        r"(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)"
    )

    original_classes = set(
        re.findall(declaration_pattern, original_code)
    )

    modified_classes = set(
        re.findall(declaration_pattern, modified_code)
    )

    removed_classes = original_classes - modified_classes

    if removed_classes:

        checks["existing_classes_preserved"] = False

        warnings.append(
            f"Existing class declarations removed: {sorted(removed_classes)}"
        )

    passed = all(checks.values())

    return {
        "passed": passed,
        "checks": checks,
        "warnings": warnings
    }


# ==================================================
# 4. GENERATE CODE CHANGES
# ==================================================

def generate_code_changes(file_path: str, task: str):

    if not os.path.isfile(file_path):

        return {
            "status": "FAILED",
            "error": "File not found"
        }

    if not task or not task.strip():

        return {
            "status": "FAILED",
            "error": "Task description cannot be empty"
        }

    allowed_extensions = (
        ".java",
        ".py",
        ".js",
        ".ts"
    )

    extension = os.path.splitext(file_path)[1].lower()

    if extension not in allowed_extensions:

        return {
            "status": "FAILED",
            "error": "Unsupported file type"
        }

    try:

        # Read complete source file
        with open(
                file_path,
                "r",
                encoding="utf-8"
        ) as file:

            original_code = file.read()

        if not original_code.strip():

            return {
                "status": "FAILED",
                "error": "Source file is empty"
            }

        # Generate proposed code
        prompt = f"""
You are DevPilot AI, a senior software engineer.

Your task is to modify the supplied source code according to the user's request.

USER TASK:
{task}

ORIGINAL SOURCE CODE:
{original_code}

STRICT RULES:
1. Return the COMPLETE modified source file.
2. Preserve all existing classes, methods and imports.
3. Make only the changes required by the task.
4. Preserve existing method signatures and functionality.
5. Do not omit unchanged sections of the source file.
6. Do not invent unrelated functionality.
7. Do not include explanations or Markdown code fences.
8. Return source code only.

Return the complete modified source file now.
"""

        modified_code = generate_source_code(prompt)

        # Build metadata locally instead of asking the model
        # to embed the complete source code inside JSON.
        changes = {
            "file_name": os.path.basename(file_path),
            "change_summary": (
                "Generated source code for the requested task."
            ),
            "implementation_explanation": (
                "Source code generated by DevPilot AI."
            ),
            "modified_code": modified_code,
            "status": "PROPOSED"
        }

        modified_code = changes.get("modified_code")

        if not isinstance(modified_code, str):

            return {
                "status": "FAILED",
                "error": "AI did not return modified source code"
            }

        modified_code = modified_code.strip()

        # Remove Markdown fences
        if modified_code.startswith("```"):

            lines = modified_code.splitlines()

            if (
                    lines
                    and lines[-1].strip() == "```"
            ):
                lines = lines[1:-1]

            elif lines:
                lines = lines[1:]

            modified_code = "\n".join(lines).strip()

        if not modified_code:

            return {
                "status": "FAILED",
                "error": "Generated source code is empty"
            }

        # Calculate actual diff
        diff_lines = list(difflib.unified_diff(
            original_code.splitlines(),
            modified_code.splitlines(),
            fromfile="Original Code",
            tofile="Proposed Code",
            lineterm=""
        ))

        additions = sum(
            1 for line in diff_lines
            if line.startswith("+") and not line.startswith("+++")
        )

        deletions = sum(
            1 for line in diff_lines
            if line.startswith("-") and not line.startswith("---")
        )

        if original_code == modified_code:

            return {
                "status": "FAILED",
                "error": "AI did not make any actual source-code changes"
            }

        # ==================================================
        # DETERMINISTIC SAFETY CHECKS
        # ==================================================

        if extension == ".py":

            safety_result = run_python_safety_checks(
                original_code,
                modified_code
            )

        else:

            safety_result = run_generic_safety_checks(
                original_code,
                modified_code,
                extension
            )

        if not safety_result["passed"]:

            return {
                "file_name": os.path.basename(file_path),
                "status": "FAILED",
                "error": "Generated code failed deterministic safety checks",
                "original_code": original_code,
                "modified_code": modified_code,
                "diff": "\n".join(diff_lines),
                "statistics": {
                    "additions": additions,
                    "deletions": deletions,
                    "total_changes": additions + deletions
                },
                "safety_check": safety_result
            }

        # ==================================================
        # INDEPENDENT REQUIREMENT VERIFICATION
        # ==================================================

        requirement_verification = verify_requirements(
            task=task,
            original_code=original_code,
            modified_code=modified_code,
            extension=extension
        )

        # ==================================================
        # SEMANTIC REVIEW
        # ==================================================

        review_prompt = f"""
You are an independent software code reviewer.

USER TASK:
{task}

CHANGE SUMMARY:
{changes.get("change_summary", "")}

IMPLEMENTATION EXPLANATION:
{changes.get("implementation_explanation", "")}

ACTUAL CODE DIFF:
{chr(10).join(diff_lines)}

Determine whether the actual code changes implement the requested task.

Do not trust the summary alone.
Inspect the actual added and removed code.
Flag unrelated or unnecessary modifications.
Do not claim that tests passed.

Return ONLY valid JSON:

{{
    "review_status": "ALIGNED or NEEDS_REVIEW",
    "reason": "Explain your assessment",
    "warnings": []
}}
"""

        try:

            semantic_review = call_ollama(review_prompt)

            review_status = semantic_review.get(
                "review_status",
                "NEEDS_REVIEW"
            )

            if review_status not in (
                    "ALIGNED",
                    "NEEDS_REVIEW"
            ):

                review_status = "NEEDS_REVIEW"

        except Exception as review_error:

            review_status = "NEEDS_REVIEW"

            semantic_review = {
                "reason": "Semantic review could not be completed.",
                "warnings": [str(review_error)]
            }

        # ==================================================
        # FINAL RESPONSE
        # ==================================================

        return {
            "file_name": os.path.basename(file_path),

            "change_summary": changes.get(
                "change_summary",
                ""
            ),

            "implementation_explanation": changes.get(
                "implementation_explanation",
                ""
            ),

            "modified_code": modified_code,
            "original_code": original_code,

            "status": "PROPOSED",

            "safety_check": safety_result,
            "requirement_verification": requirement_verification,

            # IMPORTANT:
            # change_manager.py expects "status",
            # not "review_status".
            "semantic_review": {
                "status": review_status,
                "reason": semantic_review.get(
                    "reason",
                    ""
                ),
                "warnings": semantic_review.get(
                    "warnings",
                    []
                )
            },

            "diff": "\n".join(diff_lines),

            "statistics": {
                "additions": additions,
                "deletions": deletions,
                "total_changes": additions + deletions
            }
        }

    except httpx.RequestError as error:

        return {
            "file_name": os.path.basename(file_path),
            "status": "FAILED",
            "error": f"Could not connect to Ollama: {str(error)}"
        }

    except (json.JSONDecodeError, ValueError) as error:

        return {
            "file_name": os.path.basename(file_path),
            "status": "FAILED",
            "error": f"Invalid AI response: {str(error)}"
        }

    except Exception as error:

        return {
            "file_name": os.path.basename(file_path),
            "status": "FAILED",
            "error": str(error)
        }