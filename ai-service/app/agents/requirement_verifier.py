import re
from collections import Counter
from typing import Any


def _mask_comments_and_strings(code: str) -> str:
    """Mask Java comments and literals while preserving source offsets."""
    chars = list(code)
    i = 0
    state = "code"
    n = len(code)

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if state == "code":
            if ch == "/" and nxt == "/":
                chars[i] = chars[i + 1] = " "
                i += 2
                state = "line_comment"
                continue
            if ch == "/" and nxt == "*":
                chars[i] = chars[i + 1] = " "
                i += 2
                state = "block_comment"
                continue
            if ch == '"':
                chars[i] = " "
                state = "string"
            elif ch == "'":
                chars[i] = " "
                state = "char"
            i += 1
            continue

        if state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                chars[i] = " "
            i += 1
            continue

        if state == "block_comment":
            if ch == "*" and nxt == "/":
                chars[i] = chars[i + 1] = " "
                i += 2
                state = "code"
            else:
                if ch != "\n":
                    chars[i] = " "
                i += 1
            continue

        quote = '"' if state == "string" else "'"
        if ch == "\\":
            chars[i] = " "
            if i + 1 < n:
                if code[i + 1] != "\n":
                    chars[i + 1] = " "
                i += 2
            else:
                i += 1
            continue
        if ch == quote:
            chars[i] = " "
            state = "code"
        elif ch != "\n":
            chars[i] = " "
        i += 1

    return "".join(chars)


def _matching_brace(masked_code: str, opening_index: int):
    depth = 0
    for index in range(opening_index, len(masked_code)):
        if masked_code[index] == "{":
            depth += 1
        elif masked_code[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return None


def extract_method_body(code: str, method_name: str):
    """Extract a Java-style method body using its name and balanced braces."""
    masked = _mask_comments_and_strings(code)
    pattern = re.compile(
        r"\b" + re.escape(method_name)
        + r"\s*\([^)]*\)\s*(?:throws\s+[\w\s,.]+)?\s*\{",
        re.MULTILINE,
        )
    match = pattern.search(masked)
    if not match:
        return None
    opening = masked.find("{", match.start(), match.end())
    closing = _matching_brace(masked, opening)
    if closing is None:
        return None
    return code[opening + 1:closing]


def extract_required_method(task: str):
    patterns = [
        r"\bmethod\s+named\s+[`'\"]?(\w+)",
        r"\bmethod\s+called\s+[`'\"]?(\w+)",
        r"\bfunction\s+named\s+[`'\"]?(\w+)",
        r"\bfunction\s+called\s+[`'\"]?(\w+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, task, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def extract_required_calls(task: str):
    patterns = [
        r"\breturns?\s+([\w.]+)\s*\(",
        r"\bcalls?\s+([\w.]+)\s*\(",
        r"\binvoke(?:s)?\s+([\w.]+)\s*\(",
    ]
    calls = []
    for pattern in patterns:
        for match in re.finditer(pattern, task, re.IGNORECASE):
            calls.append(match.group(1) + "(")
    return list(dict.fromkeys(calls))


def extract_required_return_expression(task: str):
    match = re.search(
        r"\breturns?\s+([\w.]+)\s*\(", task, re.IGNORECASE
    )
    return match.group(1) + "(" if match else None


def extract_required_return_type(task: str):
    patterns = [
        r"\breturn\s+type\s+(?:of\s+)?[`'\"]?(\w+)",
        r"\b(?:method|function)\s+(?:must\s+)?return\s+(?:a|an)?\s*[`'\"]?(\w+)\s+value\b",
        r"\breturn\s+an?\s+[`'\"]?(\w+)\s+value\b",
        r"\bwith\s+return\s+type\s+[`'\"]?(\w+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, task, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def extract_method_return_type(code: str, method_name: str):
    pattern = re.compile(
        r"\b(?:public|protected|private)\s+"
        r"([\w.$<>?,\[\] ]+?)\s+"
        + re.escape(method_name)
        + r"\s*\(",
        re.MULTILINE,
        )
    match = pattern.search(_mask_comments_and_strings(code))
    return match.group(1).strip() if match else None


def extract_java_exception_handlers(code: str):
    """Extract Java catch/finally clauses and normalized bodies."""
    masked = _mask_comments_and_strings(code)
    handlers = []

    catch_pattern = re.compile(r"\bcatch\s*\(([^)]*)\)\s*\{")
    for match in catch_pattern.finditer(masked):
        opening = masked.find("{", match.start(), match.end())
        closing = _matching_brace(masked, opening)
        if closing is None:
            handlers.append({"kind": "catch", "valid": False})
            continue
        clause = re.sub(r"\s+", " ", code[match.start(1):match.end(1)]).strip()
        body = re.sub(r"\s+", " ", code[opening + 1:closing]).strip()
        handlers.append({
            "kind": "catch", "clause": clause, "body": body, "valid": True
        })

    finally_pattern = re.compile(r"\bfinally\s*\{")
    for match in finally_pattern.finditer(masked):
        opening = masked.find("{", match.start(), match.end())
        closing = _matching_brace(masked, opening)
        if closing is None:
            handlers.append({"kind": "finally", "valid": False})
            continue
        body = re.sub(r"\s+", " ", code[opening + 1:closing]).strip()
        handlers.append({"kind": "finally", "body": body, "valid": True})

    return handlers


def verify_exception_handling_preservation(
        original_code: str, modified_code: str, extension: str
) -> dict[str, Any]:
    if extension.lower() != ".java":
        return {
            "status": "NEEDS_REVIEW",
            "evidence": "Automatic exception-handler comparison currently supports Java only.",
        }

    original = extract_java_exception_handlers(original_code)
    modified = extract_java_exception_handlers(modified_code)

    if any(not item.get("valid", False) for item in original + modified):
        return {
            "status": "NEEDS_REVIEW",
            "evidence": "Could not safely parse one or more catch/finally blocks.",
        }

    remaining = list(modified)
    missing = []
    for handler in original:
        try:
            remaining.remove(handler)
        except ValueError:
            missing.append(handler)

    if missing:
        labels = [
            f"catch ({item.get('clause', '')})"
            if item["kind"] == "catch" else "finally block"
            for item in missing
        ]
        return {
            "status": "FAILED",
            "evidence": "Existing exception-handling block(s) were removed or changed: "
                        + ", ".join(labels),
        }

    return {
        "status": "PASSED",
        "evidence": (
            f"All {len(original)} existing catch/finally block(s) are preserved."
            if original else "No existing catch/finally blocks were found to preserve."
        ),
    }


def extract_java_control_structures(code: str):
    """Extract Java control-flow headers; this is not a full Java parser."""
    masked = _mask_comments_and_strings(code)
    structures = []

    # if/for/while/switch headers, including their complete parenthesized expression.
    keyword_pattern = re.compile(r"\b(if|for|while|switch)\s*\(")
    for match in keyword_pattern.finditer(masked):
        keyword = match.group(1)
        paren_start = masked.find("(", match.start(), match.end())
        depth = 0
        paren_end = None

        for index in range(paren_start, len(masked)):
            if masked[index] == "(":
                depth += 1
            elif masked[index] == ")":
                depth -= 1
                if depth == 0:
                    paren_end = index
                    break

        if paren_end is None:
            structures.append({"valid": False, "kind": keyword})
            continue

        header = re.sub(
            r"\s+", " ", masked[paren_start + 1:paren_end]
        ).strip()
        structures.append({
            "valid": True,
            "kind": keyword,
            "header": header,
        })

    # Track standalone else blocks. "else if" is represented by both
    # the else marker and the following if condition.
    else_pattern = re.compile(r"\belse\b")
    for match in else_pattern.finditer(masked):
        following = masked[match.end():].lstrip()
        if not following.startswith("if"):
            structures.append({
                "valid": True,
                "kind": "else",
                "header": "",
            })

    return structures


def verify_control_flow_preservation(
        original_code: str, modified_code: str, extension: str
) -> dict[str, Any]:
    """Check that original Java control-flow types and headers remain present."""
    if extension.lower() != ".java":
        return {
            "status": "NEEDS_REVIEW",
            "evidence": "Automatic control-flow comparison currently supports Java only.",
        }

    original = extract_java_control_structures(original_code)
    modified = extract_java_control_structures(modified_code)

    if any(not item.get("valid", False) for item in original + modified):
        return {
            "status": "NEEDS_REVIEW",
            "evidence": "Could not safely inspect one or more control-flow structures.",
        }

    original_signatures = Counter(
        (item["kind"], item["header"]) for item in original
    )
    modified_signatures = Counter(
        (item["kind"], item["header"]) for item in modified
    )

    missing = original_signatures - modified_signatures
    if missing:
        descriptions = [
            f"{kind} ({header})" if header else kind
            for (kind, header), count in missing.items()
            for _ in range(count)
        ]
        return {
            "status": "FAILED",
            "evidence": "Existing control-flow structure(s) were removed or changed: "
                        + ", ".join(descriptions),
        }

    return {
        "status": "PASSED",
        "evidence": (
            f"All {sum(original_signatures.values())} existing control-flow "
            "header(s) are preserved."
            if original else "No existing if/else, for, while or switch structures were found."
        ),
    }


def verify_requirements(
        task: str,
        original_code: str,
        modified_code: str,
        extension: str = ".java",
) -> dict[str, Any]:
    """Verify supported explicit requirements against the modified source.

    PASSED: all recognized checks passed.
    FAILED: at least one recognized check failed.
    NEEDS_REVIEW: a check could not be confidently performed.
    """
    requirements = []
    warnings = []
    missing_requirements = []

    method_name = extract_required_method(task)
    required_calls = extract_required_calls(task)
    method_body = None

    if method_name:
        method_body = extract_method_body(modified_code, method_name)
        passed = method_body is not None
        requirements.append({
            "requirement": f"Method {method_name} exists",
            "status": "PASSED" if passed else "FAILED",
            "evidence": f"Found method {method_name}." if passed
            else f"Method {method_name} was not found.",
        })
        if not passed:
            missing_requirements.append(f"Method {method_name} is missing.")

    search_code = method_body if method_body is not None else modified_code

    for required_call in required_calls:
        passed = required_call in search_code
        requirements.append({
            "requirement": f"Required call {required_call}",
            "status": "PASSED" if passed else "FAILED",
            "evidence": f"Found {required_call}." if passed
            else f"Could not find {required_call}.",
        })
        if not passed:
            missing_requirements.append(f"Required call {required_call} is missing.")

    expected_return = extract_required_return_expression(task)
    if expected_return:
        passed = bool(re.search(
            r"\breturn\s+" + re.escape(expected_return), search_code, re.IGNORECASE
        ))
        requirements.append({
            "requirement": f"Method returns {expected_return}",
            "status": "PASSED" if passed else "FAILED",
            "evidence": f"Found return expression {expected_return}." if passed
            else f"Expected return expression {expected_return} was not found.",
        })
        if not passed:
            missing_requirements.append(
                f"Expected return expression {expected_return} is missing."
            )

    expected_type = extract_required_return_type(task)
    if expected_type and method_name:
        actual_type = extract_method_return_type(modified_code, method_name)
        passed = actual_type == expected_type
        requirements.append({
            "requirement": f"Return type is {expected_type}",
            "status": "PASSED" if passed else "FAILED",
            "evidence": f"Found return type {actual_type}." if passed
            else f"Expected {expected_type}, found {actual_type}.",
        })
        if not passed:
            missing_requirements.append(
                f"Expected return type {expected_type} is missing."
            )

    if re.search(r"\blog(?:ger)?\.info\s*\(", task, re.IGNORECASE):
        passed = bool(re.search(
            r"\blog(?:ger)?\.info\s*\(", search_code
        ))
        requirements.append({
            "requirement": "Required informational logging exists",
            "status": "PASSED" if passed else "FAILED",
            "evidence": "Found an informational logging call." if passed
            else "Required log.info() call was not found.",
        })
        if not passed:
            missing_requirements.append("Required informational logging is missing.")

    if re.search(r"\bpreserve\b.*\bimports\b", task, re.IGNORECASE):
        original_imports = set(re.findall(
            r"^\s*import\s+[^;]+;", original_code, re.MULTILINE
        ))
        modified_imports = set(re.findall(
            r"^\s*import\s+[^;]+;", modified_code, re.MULTILINE
        ))
        missing_imports = original_imports - modified_imports
        passed = not missing_imports
        requirements.append({
            "requirement": "Existing imports are preserved",
            "status": "PASSED" if passed else "FAILED",
            "evidence": "All original imports are present." if passed
            else f"Missing imports: {sorted(missing_imports)}",
        })
        if not passed:
            missing_requirements.append("One or more existing imports were removed.")

    if re.search(r"\bpreserve\b.*\bmethods\b", task, re.IGNORECASE):
        method_pattern = re.compile(
            r"\b(?:public|protected|private)\s+"
            r"[\w<>\[\], ?]+\s+(\w+)\s*\(",
            re.MULTILINE,
        )
        original_methods = set(method_pattern.findall(original_code))
        modified_methods = set(method_pattern.findall(modified_code))
        missing_methods = original_methods - modified_methods
        passed = not missing_methods
        requirements.append({
            "requirement": "Existing methods are preserved",
            "status": "PASSED" if passed else "FAILED",
            "evidence": "All original method names are present." if passed
            else f"Missing methods: {sorted(missing_methods)}",
        })
        if not passed:
            missing_requirements.append("One or more existing methods were removed.")

    if re.search(r"\bpreserve\b.*\bexception handling\b", task, re.IGNORECASE):
        result = verify_exception_handling_preservation(
            original_code, modified_code, extension
        )
        requirements.append({
            "requirement": "Existing exception handling is preserved",
            "status": result["status"],
            "evidence": result["evidence"],
        })
        if result["status"] == "FAILED":
            missing_requirements.append(
                "One or more existing exception-handling blocks were removed or changed."
            )
        elif result["status"] == "NEEDS_REVIEW":
            warnings.append(result["evidence"])

    # Only run this comparison when the task explicitly requests preservation.
    asks_to_preserve_control_flow = (
            re.search(r"\bpreserve\b", task, re.IGNORECASE)
            and re.search(
        r"\b(control\s*flow|conditions?|loops?|if|else|for|while|switch)\b",
        task,
        re.IGNORECASE,
    )
    )
    if asks_to_preserve_control_flow:
        result = verify_control_flow_preservation(
            original_code, modified_code, extension
        )
        requirements.append({
            "requirement": "Existing conditions and loops are preserved",
            "status": result["status"],
            "evidence": result["evidence"],
        })
        if result["status"] == "FAILED":
            missing_requirements.append(
                "One or more existing conditions or loops were removed or changed."
            )
        elif result["status"] == "NEEDS_REVIEW":
            warnings.append(result["evidence"])

    if any(item["status"] == "FAILED" for item in requirements):
        status = "FAILED"
    elif warnings or any(item["status"] == "NEEDS_REVIEW" for item in requirements):
        status = "NEEDS_REVIEW"
    elif not requirements:
        status = "NEEDS_REVIEW"
        warnings.append("No supported explicit requirements could be extracted.")
    else:
        status = "PASSED"

    return {
        "status": status,
        "requirements": requirements,
        "missing_requirements": missing_requirements,
        "warnings": warnings,
    }
